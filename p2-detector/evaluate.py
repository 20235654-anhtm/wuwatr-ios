"""Score detector events against a hand-labelled ground truth.

usage: python evaluate.py out/kaiwa.events.jsonl ground_truth/kaiwa.gt.jsonl [--md report.md]

Metrics (only "subtitle_changed" events count):
  recall      matched GT lines / GT lines
  precision   matched events / emitted events (1 - false/duplicate event rate)
  char_acc    1 - CER over matched lines (case-sensitive, whitespace-normalised)
  ts_error    |event.timestamp - gt.timestamp| over matched lines
  name_acc    exact speaker-name matches over matched lines
A GT line matches the unused event with the most similar text whose timestamp is within --window s.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein


def load(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]


def ws(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def evaluate(events, gt, window=2.0, min_sim=50):
    events = [e for e in events if e.get("event_type", "subtitle_changed") == "subtitle_changed"]
    used, rows = set(), []
    for g in gt:
        best, best_sim = None, min_sim
        for i, e in enumerate(events):
            if i in used or abs(e["timestamp"] - g["timestamp"]) > window:
                continue
            sim = fuzz.ratio(ws(e["original_text"]), ws(g["original_text"]))
            if sim >= best_sim:
                best, best_sim = i, sim
        if best is None:
            rows.append({"gt": g, "ev": None})
            continue
        used.add(best)
        e = events[best]
        ref, hyp = ws(g["original_text"]), ws(e["original_text"])
        rows.append({"gt": g, "ev": e, "cer": Levenshtein.distance(ref, hyp) / max(len(ref), 1),
                     "dt": e["timestamp"] - g["timestamp"], "name_ok": e.get("character") == g.get("character")})
    matched = [r for r in rows if r["ev"]]
    extra = [e for i, e in enumerate(events) if i not in used]
    n = max(len(matched), 1)
    m = {
        "gt_lines": len(gt), "events": len(events), "matched": len(matched), "missed": len(gt) - len(matched),
        "false_events": len(extra),
        "recall": len(matched) / max(len(gt), 1),
        "precision": len(matched) / max(len(events), 1),
        "char_acc": 1 - sum(r["cer"] for r in matched) / n,
        "exact_lines": sum(r["cer"] == 0 for r in matched),
        "ts_mae": sum(abs(r["dt"]) for r in matched) / n,
        "ts_max": max((abs(r["dt"]) for r in matched), default=0),
        "name_acc": sum(r["name_ok"] for r in matched) / n,
    }
    return m, rows, extra


def markdown(m, rows, extra):
    out = ["| Metric | Value |", "|---|---|",
           f"| GT lines / events | {m['gt_lines']} / {m['events']} |",
           f"| Recall (new-line detection) | {m['recall']:.1%} ({m['matched']}/{m['gt_lines']}) |",
           f"| Precision (1 − false/duplicate events) | {m['precision']:.1%} ({m['false_events']} false) |",
           f"| OCR character accuracy (1 − CER) | {m['char_acc']:.1%} ({m['exact_lines']} lines exact) |",
           f"| Timestamp error mean / max | {m['ts_mae']:.2f} s / {m['ts_max']:.2f} s |",
           f"| Speaker name accuracy | {m['name_acc']:.1%} |",
           "", "| GT t | Δt | name | CER | GT text → detected text (if different) |", "|---|---|---|---|---|"]
    for r in rows:
        g, e = r["gt"], r["ev"]
        if not e:
            out.append(f"| {g['timestamp']:.1f} | – | – | – | **MISSED**: {g['original_text']} |")
            continue
        diff = "" if r["cer"] == 0 else f" → `{e['original_text']}`"
        name = "✓" if r["name_ok"] else f"✗ `{e.get('character')}`"
        out.append(f"| {g['timestamp']:.1f} | {r['dt']:+.1f} | {name} | {r['cer']:.1%} | {g['original_text']}{diff} |")
    for e in extra:
        out.append(f"| {e['timestamp']:.1f} | – | – | – | **FALSE EVENT**: `{e['original_text']}` |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("events")
    ap.add_argument("gt")
    ap.add_argument("--window", type=float, default=2.0)
    ap.add_argument("--md", type=Path, help="write a markdown table here")
    a = ap.parse_args()
    m, rows, extra = evaluate(load(a.events), load(a.gt), a.window)
    md = markdown(m, rows, extra)
    print(md)
    if a.md:
        a.md.write_text(md + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
