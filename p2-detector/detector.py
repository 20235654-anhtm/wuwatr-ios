"""P2 – WuWa subtitle detector.

Reads a gameplay video, finds the dialogue box, OCRs speaker name + line and emits
one event per new line (JSON Lines):

  {"timestamp": 12.5, "character": "Elderly Veteran", "original_text": "...", "event_type": "subtitle_changed"}

Pipeline per sampled frame (default 5 fps):
  ROI crop -> white-text mask / gold-name mask -> "dialogue present?" -> mask diff vs previous
  sample -> state machine (CHANGING while the typewriter effect runs, STABLE when the mask stops
  changing) -> OCR only on STABLE -> fuzzy dedup against the previous line -> event.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from rapidfuzz import fuzz

HERE = Path(__file__).resolve().parent

# ROIs as fractions of the frame (x0, y0, x1, y1). Tuned on a 1918x816 recording; override with --roi.
DEFAULT_ROI = {
    "name": [0.36, 0.715, 0.64, 0.775],
    "text": [0.17, 0.785, 0.83, 0.925],
}


def find_tesseract() -> str:
    for p in (os.environ.get("TESSERACT"), shutil.which("tesseract"),
              r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        if p and Path(p).exists():
            return p
    sys.exit("Tesseract not found: install it or set TESSERACT=path")


def crop(frame, box):
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = box
    return frame[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]


def white_mask(bgr):
    """Near-white, low-saturation pixels = dialogue glyphs."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return ((hsv[..., 2] >= 185) & (hsv[..., 1] <= 60)).astype(np.uint8)


def gold_mask(bgr):
    """Pale-gold speaker name."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return ((hsv[..., 0] >= 15) & (hsv[..., 0] <= 40) & (hsv[..., 1] >= 50) & (hsv[..., 2] >= 170)).astype(np.uint8)


def bright_mask(bgr, v=165):
    """Any bright glyph (used to OCR the name, whose colour ranges from gold to near-white)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return ((hsv[..., 2] >= v) & (hsv[..., 1] <= 150)).astype(np.uint8)


def name_mask(bgr):
    """Glyphs of the speaker name: bright pixels limited to the gold cluster nearest the centre."""
    h, w = bgr.shape[:2]
    gold = text_like(gold_mask(bgr), 1)
    cols = np.where(gold.any(axis=0))[0]
    m = text_like(bright_mask(bgr), 1)
    if len(cols) == 0:
        return m
    # split gold columns into clusters; a gap wider than ~0.9 x text height separates unrelated blobs
    gap = max(6, int(h * 0.9))
    clusters, start, prev = [], cols[0], cols[0]
    for c in cols[1:]:
        if c - prev > gap:
            clusters.append((start, prev))
            start = c
        prev = c
    clusters.append((start, prev))
    x0, x1 = min(clusters, key=lambda c: 0 if c[0] <= w / 2 <= c[1] else min(abs(c[0] - w / 2), abs(c[1] - w / 2)))
    m[:, :max(0, x0 - 6)] = 0
    m[:, x1 + 7:] = 0
    return m


def text_like(mask, min_px):
    """Keep only components shaped like glyphs (removes big bright blobs from the scene)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    h = mask.shape[0]
    keep = np.zeros(n, bool)
    for i in range(1, n):
        x, y, w, hh, a = stats[i]
        if 2 <= a <= 600 and hh <= h * 0.45 and w <= h * 1.2:
            keep[i] = True
    out = keep[lab].astype(np.uint8)
    return out if int(out.sum()) >= min_px else np.zeros_like(out)


def ocr_image(mask, dilate=True, scale=2.5):
    """Glyph mask -> black-on-white, upscaled image for Tesseract."""
    m = mask * 255
    if dilate:
        m = cv2.dilate(m, np.ones((2, 2), np.uint8))
    img = 255 - m
    img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    img = cv2.copyMakeBorder(img, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    return img


def run_ocr(img, psm):
    data = pytesseract.image_to_data(img, lang="eng", config=f"--psm {psm} --oem 1",
                                     output_type=pytesseract.Output.DICT)
    words, confs = [], []
    for w, c in zip(data["text"], data["conf"]):
        c = float(c)
        if w.strip() and c >= 0:
            words.append(w.strip())
            confs.append(c)
    return " ".join(words), (sum(confs) / len(confs) if confs else 0.0)


def clean(text: str) -> str:
    text = text.replace("|", "I").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\.{2,}", "...", text)
    text = re.sub(r"^\.\.\. (?=[A-Z])", "...", text)        # game writes "...That", OCR adds a space
    text = re.sub(r"\bl\b", "I", text)                     # lone lowercase L is almost always "I"
    text = re.sub(r"^[^\w\"'.(]+", "", text)                # leading OCR debris
    return text


def is_ellipsis(mask) -> bool:
    """2-4 tiny blobs on one row = a "..." line (too small for OCR)."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    blobs = stats[1:]
    if not 2 <= len(blobs) <= 4 or blobs[:, 4].max() > 40:
        return False
    ys = blobs[:, 1] + blobs[:, 3] / 2
    return float(ys.max() - ys.min()) <= 4


def clean_name(text: str) -> str | None:
    """Drop OCR debris around a speaker name; keep only alphabetic-looking tokens."""
    toks = [w for w in clean(text).split() if re.fullmatch(r"[A-Za-z][A-Za-z.'\-]+", w)]
    name = " ".join(toks)
    return name if len(name) >= 2 else None


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower())


@dataclass
class Event:
    timestamp: float
    character: str | None
    original_text: str
    event_type: str = "subtitle_changed"
    confidence: float = 0.0
    revisions: int = 0

    def to_json(self):
        d = {"timestamp": round(self.timestamp, 2), "character": self.character,
             "original_text": self.original_text, "event_type": self.event_type}
        if self.event_type == "subtitle_changed":
            d["confidence"] = round(self.confidence, 1)
        return d


@dataclass
class Detector:
    roi: dict = field(default_factory=lambda: dict(DEFAULT_ROI))
    change_thr: float = 0.06     # fraction of glyph pixels that changed => text is changing
    stable_frames: int = 2       # samples without change before OCR
    absent_frames: int = 2       # samples without dialogue before "cleared"
    same_ratio: int = 85         # fuzzy ratio => same line (OCR noise)
    min_text_px: int = 8
    min_name_px: int = 40

    def __post_init__(self):
        self.state = "NONE"
        self.prev_mask = None
        self.ocr_mask = None
        self.change_start = None
        self.stable = 0
        self.absent = 0
        self.events: list[Event] = []
        self.current: Event | None = None
        self.name_reads: list[list[str]] = []   # clusters of raw readings of the same speaker
        self.name_votes: dict[int, list[str]] = {}   # id(event) -> raw name readings
        self.stats = {"samples": 0, "ocr_calls": 0, "ocr_rejected": 0, "revisions": 0}

    def snap_name(self, name):
        """Group OCR readings of the same speaker; return the most frequent reading of its group."""
        if not name:
            return None
        best, score = None, 0
        for group in self.name_reads:
            sc = max(fuzz.ratio(name.lower(), g.lower()) for g in group)
            if sc > score:
                best, score = group, sc
        if best is None or score < 75:
            best = []
            self.name_reads.append(best)
        best.append(name)
        return max(set(best), key=best.count)

    def group_of(self, name):
        for group in self.name_reads:
            if name in group:
                return group
        return None

    def finalize(self):
        """Per event: majority group of its name readings; label = most frequent reading of that group."""
        for ev in self.events:
            votes = [g for g in (self.group_of(n) for n in self.name_votes.get(id(ev), [])) if g is not None]
            if votes:
                best = max(votes, key=lambda g: sum(v is g for v in votes))
                ev.character = max(set(best), key=best.count)

    def read_name(self, frame):
        raw, conf = run_ocr(ocr_image(name_mask(crop(frame, self.roi["name"])), dilate=False, scale=2.0), 7)
        name = clean_name(raw) if conf >= 50 else None
        self.snap_name(name)
        return name

    def _diff(self, a, b):
        if a is None or b is None or a.shape != b.shape:
            return 1.0
        # tolerate 1px jitter: compare dilated masks
        k = np.ones((3, 3), np.uint8)
        da, db = cv2.dilate(a, k), cv2.dilate(b, k)
        changed = int(((a > 0) & (db == 0)).sum() + ((b > 0) & (da == 0)).sum())
        return changed / max(int(a.sum()), int(b.sum()), 1)

    def feed(self, t: float, frame) -> list[Event]:
        self.stats["samples"] += 1
        out = []
        name_m = text_like(gold_mask(crop(frame, self.roi["name"])), self.min_name_px)
        text_m = text_like(white_mask(crop(frame, self.roi["text"])), self.min_text_px)
        present = name_m.sum() > 0 and text_m.sum() > 0

        if not present:
            self.absent += 1
            if self.absent == self.absent_frames and self.current is not None:
                out.append(Event(t - (self.absent_frames - 1) / 5, self.current.character, "", "subtitle_cleared"))
                self.current = None
            self.state, self.prev_mask, self.ocr_mask, self.stable = "NONE", None, None, 0
            self.events += out
            return out
        self.absent = 0

        d = self._diff(text_m, self.prev_mask)
        self.prev_mask = text_m
        if d > self.change_thr:
            if self.state != "CHANGING":
                self.change_start = t
            self.state, self.stable = "CHANGING", 0
            self.events += out
            return out

        self.stable += 1
        if self.state == "STABLE" and self.current is not None and self.stable in (4, 8, 12, 16, 20):
            # extra speaker-name readings while the line is on screen -> majority vote in finalize()
            n = self.read_name(frame)
            if n:
                self.name_votes.setdefault(id(self.current), []).append(n)
        if self.state == "STABLE" or self.stable < self.stable_frames:
            self.events += out
            return out
        # Text just became stable: OCR only if it differs from what we last OCR'd.
        if self.ocr_mask is not None and self._diff(text_m, self.ocr_mask) <= self.change_thr:
            self.state = "STABLE"
            self.events += out
            return out

        self.stats["ocr_calls"] += 1
        if text_m.sum() < 120 and is_ellipsis(text_m):
            text, conf = "...", 90.0
        else:
            text, conf = run_ocr(ocr_image(text_m), 6)
            if len(text) < 15:  # short lines: single-line mode is often better
                t7, c7 = run_ocr(ocr_image(text_m, dilate=False, scale=3), 7)
                if c7 > conf:
                    text, conf = t7, c7
            text = clean(text)
        if (len(norm(text)) < 2 and text != "...") or conf < 40:
            self.stats["ocr_rejected"] += 1   # transient OCR failure: retry on next stable sample
            self.stable = 0
            self.events += out
            return out
        name = self.read_name(frame)
        self.ocr_mask = text_m
        self.state = "STABLE"
        start = self.change_start if self.change_start is not None else t

        cur = self.current
        if cur is not None:
            r = fuzz.ratio(norm(cur.original_text), norm(text))
            grew = norm(text).startswith(norm(cur.original_text)[: max(5, len(norm(cur.original_text)) - 3)])
            same_speaker = not (name and cur.character and fuzz.ratio(name.lower(), cur.character.lower()) < 60)
            if same_speaker and text != "..." and (r >= self.same_ratio or (grew and t - cur.timestamp < 4)):
                # Same line seen again (OCR noise or typewriter paused): keep better reading, no event.
                if conf > cur.confidence or len(text) > len(cur.original_text) + 3:
                    cur.original_text, cur.confidence = text, conf
                    cur.character = cur.character or name
                if name:
                    self.name_votes.setdefault(id(cur), []).append(name)
                cur.revisions += 1
                self.stats["revisions"] += 1
                self.events += out
                return out
        ev = Event(start, name, text, "subtitle_changed", conf)
        if name:
            self.name_votes[id(ev)] = [name]
        self.current = ev
        out.append(ev)
        self.events += out
        return out


def iter_frames(path: Path, fps: float):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        sys.exit(f"cannot open {path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(src_fps / fps))
    i = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, frame = cap.retrieve()
            if ok:
                yield i / src_fps, frame
        i += 1
    cap.release()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("-o", "--out", type=Path, help="events .jsonl (default: out/<video>.events.jsonl)")
    ap.add_argument("--fps", type=float, default=5)
    ap.add_argument("--roi", type=Path, help="JSON file with name/text ROI fractions")
    ap.add_argument("-q", "--quiet", action="store_true")
    a = ap.parse_args(argv)

    pytesseract.pytesseract.tesseract_cmd = find_tesseract()
    det = Detector(roi=json.loads(a.roi.read_text()) if a.roi else dict(DEFAULT_ROI))
    out = a.out or HERE / "out" / (a.video.stem + ".events.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    last_t = 0.0
    for t, frame in iter_frames(a.video, a.fps):
        last_t = t
        for ev in det.feed(t, frame):
            if not a.quiet:
                print(json.dumps(ev.to_json(), ensure_ascii=False), flush=True)
    elapsed = time.perf_counter() - t0

    det.finalize()
    # Final texts can be revised after emission, so write the file at the end.
    with out.open("w", encoding="utf-8") as f:
        for ev in det.events:
            f.write(json.dumps(ev.to_json(), ensure_ascii=False) + "\n")
    s = det.stats
    print(f"# {sum(e.event_type == 'subtitle_changed' for e in det.events)} lines, {s['samples']} samples, "
          f"{s['ocr_calls']} OCR calls ({s['ocr_rejected']} rejected), {s['revisions']} revisions, "
          f"video {last_t:.1f}s processed in {elapsed:.1f}s ({last_t / max(elapsed, 1e-6):.2f}x realtime) -> {out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
