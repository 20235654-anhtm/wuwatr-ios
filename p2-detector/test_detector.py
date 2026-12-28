"""Synthetic tests for the detector state machine (no game footage needed).

Run: python -m unittest test_detector -v
Frames imitate the WuWa layout: gold name + white line drawn with a typewriter effect.
"""
import unittest

import cv2
import numpy as np
from rapidfuzz import fuzz

import detector as d

W, H, FPS = 1918, 816, 5
FONT = cv2.FONT_HERSHEY_DUPLEX


def frame(name=None, text="", noise_seed=None):
    img = np.full((H, W, 3), (40, 30, 25), np.uint8)
    if noise_seed is not None:  # moving background that must not trigger events
        rng = np.random.default_rng(noise_seed)
        img[:, :] = img + rng.integers(0, 25, (1, 1, 3), dtype=np.uint8)
    if name:
        (tw, _), _ = cv2.getTextSize(name, FONT, 1.0, 2)
        cv2.putText(img, name, ((W - tw) // 2, 615), FONT, 1.0, (120, 215, 235), 2, cv2.LINE_AA)  # BGR gold
    if text:
        (tw, _), _ = cv2.getTextSize(text, FONT, 0.9, 2)
        cv2.putText(img, text, ((W - tw) // 2, 690), FONT, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
    return img


def script(lines, hold=2.0, gap=1.0, type_s=1.0):
    """Yield (t, frame): each line types in, holds, then the box disappears for `gap` seconds."""
    t, seq = 0.0, 0
    for name, text in lines:
        n = int(type_s * FPS)
        for k in range(1, n + 1):
            yield t, frame(name, text[: max(1, len(text) * k // n)], seq); t += 1 / FPS; seq += 1
        for _ in range(int(hold * FPS)):
            yield t, frame(name, text, seq); t += 1 / FPS; seq += 1
        for _ in range(int(gap * FPS)):
            yield t, frame(None, "", seq); t += 1 / FPS; seq += 1


def run(lines, **kw):
    det = d.Detector()
    for t, f in script(lines, **kw):
        det.feed(t, f)
    det.finalize()
    return det


class DetectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d.pytesseract.pytesseract.tesseract_cmd = d.find_tesseract()

    def test_one_event_per_line_with_typewriter(self):
        lines = [("Rover", "Where are you going?"), ("Chixia", "We should head back now.")]
        det = run(lines)
        changed = [e for e in det.events if e.event_type == "subtitle_changed"]
        self.assertEqual(len(changed), 2)
        for e, (name, text) in zip(changed, lines):
            self.assertGreaterEqual(fuzz.ratio(e.original_text, text), 85, e.original_text)
            self.assertEqual(e.character, name)

    def test_timestamps_mark_start_of_line(self):
        det = run([("Rover", "Where are you going?"), ("Chixia", "We should head back now.")])
        changed = [e for e in det.events if e.event_type == "subtitle_changed"]
        self.assertLessEqual(abs(changed[0].timestamp - 0.0), 0.4)
        self.assertLessEqual(abs(changed[1].timestamp - 4.0), 0.4)  # 1 s typing + 2 s hold + 1 s gap

    def test_cleared_event_when_box_disappears(self):
        det = run([("Rover", "Where are you going?")])
        self.assertEqual([e.event_type for e in det.events], ["subtitle_changed", "subtitle_cleared"])

    def test_same_line_twice_in_a_row_without_gap_is_not_duplicated(self):
        det = run([("Rover", "Hold on a second.")], hold=6.0)
        self.assertEqual(sum(e.event_type == "subtitle_changed" for e in det.events), 1)

    def test_identical_text_after_box_closed_is_new_event(self):
        det = run([("Rover", "Okay."), ("Rover", "Okay.")])
        self.assertEqual(sum(e.event_type == "subtitle_changed" for e in det.events), 2)

    def test_no_events_without_dialogue(self):
        det = d.Detector()
        for i in range(25):
            det.feed(i / FPS, frame(None, "", i))
        self.assertEqual(det.events, [])

    def test_ellipsis_detector(self):
        m = np.zeros((40, 200), np.uint8)
        for x in (90, 100, 110):
            m[20:23, x:x + 3] = 1
        self.assertTrue(d.is_ellipsis(m))
        m[5:30, 10:14] = 1
        self.assertFalse(d.is_ellipsis(m))

    def test_clean(self):
        self.assertEqual(d.clean("l only brought coin"), "I only brought coin")
        self.assertEqual(d.clean("... That old vet"), "...That old vet")
        self.assertEqual(d.clean_name("Seqiri Y"), "Seqiri")


if __name__ == "__main__":
    unittest.main()
