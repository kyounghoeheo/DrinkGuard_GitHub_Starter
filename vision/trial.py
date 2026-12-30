"""One local camera trial. Signals request review and never establish safety."""
from collections import deque
from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def moved_from(self, start):
        x, y = self.center
        a, b = start.center
        return hypot(x - a, y - b) >= 0.4 * start.w

    def rim(self):
        # Rough top band for a front-facing camera. Calibrate by eye before arming.
        return Box(self.x, self.y, self.w, max(1, self.h // 4))

    def region(self, width, height):
        x, y = max(0, self.x - self.w), max(0, self.y - self.h)
        right = min(width, self.x + 2 * self.w)
        bottom = min(height, self.y + self.h + self.h // 3)
        return Box(x, y, right - x, bottom - y)

    def overlaps(self, other):
        return (self.x < other.x + other.w and other.x < self.x + self.w
                and self.y < other.y + other.h and other.y < self.y + self.h)


class Trial:
    """Keep two samples before a signal, the trigger, and three later samples."""
    def __init__(self, start):
        self.start = start
        self.before = deque(maxlen=2)
        self.samples = []
        self.signals = set()
        self.missing = self.moving = 0
        self.last_ms = -1000

    @property
    def complete(self):
        return len(self.samples) == 6

    def observe(self, ms, crop, cup, hand=False, bottle=False):
        if self.complete:
            return
        self.missing = self.missing + 1 if cup is None else 0
        self.moving = self.moving + 1 if cup and cup.moved_from(self.start) else 0
        signals = set()
        if hand:
            signals.add("HAND")
        if bottle:
            signals.add("OBJECT")
        if self.moving >= 3:
            signals.add("MOVE")
        if self.missing >= 3:
            signals.add("BLIND")

        if not self.samples and len(self.before) == 2 and signals:
            self.samples.extend(self.before)
            self.before.clear()
            self.samples.append((ms, crop))
            self.last_ms = ms
        elif ms - self.last_ms >= 120:
            target = self.samples if self.samples else self.before
            target.append((ms, crop))
            self.last_ms = ms
        if self.samples:
            self.signals.update(signals)

    def summary(self):
        if not self.complete:
            raise ValueError("six frames required")
        return {
            "triggers": sorted(self.signals),
            "frame_offsets_ms": [ms - self.samples[2][0] for ms, _ in self.samples],
            "status": "UNKNOWN" if "BLIND" in self.signals else "REVIEW",
        }
