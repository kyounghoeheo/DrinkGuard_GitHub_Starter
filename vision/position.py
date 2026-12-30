"""Confirm changes against a locked lower cup patch on fresh detector scans."""

import cv2
import numpy as np


class Position:
    def __init__(self, frame, box):
        x, y, r, b = box
        self.box = box
        self.body = np.s_[y + int(0.38 * (b - y)) : b, x:r]
        self.ref = self.patch(frame)
        self.reset()

    def reset(self):
        self.status = self.candidate = ""
        self.last = None
        self.n = 0
        self.changed = 0.0
        self.displaced = False

    def patch(self, frame):
        return cv2.resize(
            cv2.cvtColor(frame[self.body], cv2.COLOR_BGR2GRAY),
            (32, 32),
            interpolation=cv2.INTER_AREA,
        )

    def check(self, frame, cups, mask, t, overlap=False):
        if self.last is None or t - self.last > 0.65:
            self.n = 0
        self.last = t
        self.displaced = False
        self.changed = None
        changed = np.mean(cv2.absdiff(self.ref, self.patch(frame)) > 48)
        x, y, r, b = self.box
        w, h = r - x, b - y
        shifted = False
        for (l, u, a, d), score in cups:
            if (
                abs(a + l - r - x) < 0.65 * w
                and abs(d + u - b - y) < 0.65 * h
                and abs(u - y) <= 0.42 * w
            ):
                changed = 0
                self.displaced = False
                break
            if (
                0.70 * w < a - l < 1.35 * w
                and score is not None
                and score >= 0.4
                and d >= y + 0.45 * h
                and (
                    (changed > 0.28 and abs(a + l - r - x) > 0.8 * w)
                    or (abs(a + l - r - x) <= 0.8 * w and abs(u - y) > 0.42 * w)
                )
            ):
                self.displaced = True
            if (
                0.55 * w < a - l < 1.65 * w
                and 0.55 * h < d - u < 1.65 * h
                and d > y + 0.35 * h
            ):
                shifted = True
        self.changed = float(changed)
        if (
            overlap or (mask is not None and np.mean(mask[self.body] > 0) > 0.12)
        ) and not self.displaced:
            self.n = 0
            return ""
        key = ("MOVE" if shifted else "BLIND") if changed > 0.40 else ""
        if self.displaced:
            key = "MOVE"
        if key != self.candidate or not self.n:
            self.candidate, self.start, self.n = key, t, 0
        self.n += 1
        if (
            self.n >= 3
            and t - self.start >= (0.35 if key == "MOVE" else 0.45)
            and self.status != key
        ):
            self.status = key
            return key
        return ""
