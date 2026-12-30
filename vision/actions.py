"""Tabletop motion cues. No identity, object contents or depth are inferred."""

from dataclasses import dataclass, field
from math import dist, hypot

import cv2
import numpy as np

from .geometry import ellipse

NAMES = {
    "MOVE": "컵 이동 후보",
    "BLIND": "컵 위치 확인 불가",
    "TIP": "손끝 진입 후보",
    "DROP": "집어 놓기 후보",
    "POUR": "붓기 후보",
}
TIPS = (4, 8, 12, 16, 20)


@dataclass
class Track:
    palm: tuple
    width: float
    last: float
    outside: dict = field(default_factory=dict)
    inside: dict = field(default_factory=dict)
    pinch: tuple | None = None
    touched: float = -10
    closed: int = 0
    minimum: float = 1.0


class Actions:
    """Short-lived per-hand tracks. Match palm centers one-to-one, not list index."""

    def __init__(self):
        self.tracks = []
        self.stage = "IDLE"
        self.hits = {}
        self.vessel_since = None
        self.vessel_last = -10

    def update(self, hands, rim, now, vessel=False):
        (cx, cy), (rx, ry) = ellipse(rim)

        # Low-angle views compress the opening vertically. Allow a narrow lower band.
        def radius(point):
            return hypot((point[0] - cx) / rx, (point[1] - cy) / max(ry, 0.14 * rx))

        self.tracks = [
            tr
            for tr in self.tracks
            if 0
            <= now - tr.last
            <= (
                0.43
                if len(self.tracks) == len(hands) == 1 and now - tr.touched <= 0.45
                else 0.23
            )
            or (not hands and len(self.tracks) == 1 and 0 <= now - tr.touched <= 0.45)
        ]
        palms = [tuple(h[[0, 5, 9, 13, 17]].mean(axis=0)) for h in hands]
        widths = [max(12.0, dist(h[5], h[17]), 0.7 * dist(h[0], h[9])) for h in hands]
        pairs = sorted(
            (dist(p, tr.palm) / max(tr.width, widths[j]), i, j)
            for i, tr in enumerate(self.tracks)
            for j, p in enumerate(palms)
            if 0.45 < widths[j] / tr.width < 2.2
        )
        assigned, used = {}, set()
        for cost, i, j in pairs:
            if cost < 1.25 and i not in used and j not in assigned:
                assigned[j] = self.tracks[i]
                used.add(i)
        signals = set()
        stages = []
        for j, h in enumerate(hands):
            tr = assigned.get(j)
            if tr is None:
                tr = Track(palms[j], widths[j], now)
                self.tracks.append(tr)
            tr.palm, tr.width, tr.last = palms[j], widths[j], now
            for k in TIPS:
                p = tuple(map(float, h[k]))
                d = radius(p)
                if d > 1.08:
                    tr.outside[k] = (now, p)
                    tr.inside.pop(k, None)
                elif d <= 0.98 and k in tr.outside:
                    t0, origin = tr.outside[k]
                    if now - t0 <= 0.65 and dist(origin, p) >= max(2, 0.14 * ry):
                        tr.inside.setdefault(k, now)
                    if k in tr.inside and (now - tr.inside[k] >= 0.045 or d < 0.64):
                        signals.add("TIP")
                        tr.outside.pop(k, None)
            gap = dist(h[4], h[8]) / tr.width
            mid = tuple((h[4] + h[8]) / 2)

            # A release may happen above the lip, before any fingertip crosses it.
            def overhead(point):
                return (
                    abs(point[0] - cx) <= rx
                    and cy - max(ry, 0.60 * rx) <= point[1] <= cy + 1.3 * ry
                )

            if (
                tr.pinch
                and now - tr.pinch[0] > 2.8
                or (tr.pinch and now - tr.pinch[0] > 2 and now - tr.touched > 0.45)
            ):
                tr.pinch = None
                stages.append("TIMEOUT")
            if gap <= 0.36:
                if not tr.pinch:
                    tr.pinch = (now, mid)
                    tr.closed, tr.minimum, tr.touched = 0, gap, -10
                tr.closed += 1
                tr.minimum = min(gap, tr.minimum)
            if tr.pinch:
                start, origin = tr.pinch
                moved = dist(origin, mid) >= max(0.12 * rx, 0.14 * tr.width)
                if (
                    tr.closed >= 2
                    and now - start >= 0.065
                    and gap <= 0.40
                    and moved
                    and overhead(mid)
                    and radius(origin) > 1.12
                ):
                    tr.touched = now
                stages.append("AT_RIM" if now - tr.touched <= 0.45 else "PINCH")
                if gap >= max(0.43, tr.minimum + 0.19):
                    if (
                        0 < now - tr.touched <= 0.45
                        and now - start >= 0.15
                        and (
                            any(overhead(pt) for pt in (mid, h[4], h[8]))
                            or (
                                now - tr.touched <= 0.22
                                and any(
                                    abs(p[0] - cx) < rx * 1.24
                                    and cy - 0.85 * rx <= p[1] <= cy + 1.6 * ry
                                    for p in (mid, h[4], h[8])
                                )
                            )
                        )
                    ):
                        signals.add("DROP")
                        stages.append("RELEASE")
                    else:
                        stages.append("OPEN_OUTSIDE")
                    tr.pinch = None
        self.stage = "+".join(sorted(set(stages))) or ("OPEN" if hands else "NO_HAND")
        if vessel:
            if now - self.vessel_last > (0.24 if vessel == "SHAPE" else 0.32):
                self.vessel_since = now
            self.vessel_last = now
            if self.vessel_since is not None and now - self.vessel_since >= (
                0.55 if vessel == "SHAPE" else 0.22
            ):
                signals.add("POUR")
        # Do not count repeated observations of the same motion as new events.
        events = tuple(
            k for k in NAMES if k in signals and now - self.hits.get(k, -10) > 0.65
        )
        for k in signals:
            self.hits[k] = now
        return events


class Vessel:
    """A second container or a broad moving silhouette above the fixed rim."""

    def __init__(self, frame, rim):
        x, y, r, _ = rim
        self.width = r - x
        self.top = max(0, y - int(self.width * 1.55))
        self.left = max(0, x - int(self.width * 1.35))
        self.rect = (
            self.left,
            self.top,
            min(frame.shape[1], r + int(self.width * 1.35)),
            y,
        )
        self.rim = rim
        self.reference = self.gray(frame) if y - self.top >= 18 else None

    def gray(self, frame):
        x, y, r, b = self.rect
        return cv2.GaussianBlur(
            cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2GRAY), (7, 7), 0
        )

    def check(self, frame, objects, now, hand=None):
        x, y, r, b = self.rim
        w = self.width
        # Only the *other* vessel may count. Ignore the locked cup below the rim.
        for (l, t, right, bottom), score in objects:
            if (
                score >= 0.25
                and t < y - 0.28 * w
                and y - 0.35 * w < bottom < b + 0.22 * w
                and right > x + 0.12 * w
                and l < r - 0.12 * w
                and right - l > 0.85 * (bottom - t)
            ) and (
                hand is None
                or np.mean(hand[max(t, 0) : bottom, max(l, 0) : right] > 0) < 0.28
            ):
                return "OBJECT"
        if self.reference is None:
            return ""
        # Segment changed neutral surfaces BEFORE measuring shape. A whole arm
        # attached to a small highlight used to pass the old contour test.
        gray = self.gray(frame)
        left, top, right, bottom = self.rect
        patch = frame[top:bottom, left:right]
        mask = cv2.inRange(patch, (106, 130, 106), (255, 255, 255))
        mask[cv2.absdiff(gray, self.reference) < 42] = 0
        hi = cv2.max(cv2.max(patch[:, :, 0], patch[:, :, 1]), patch[:, :, 2])
        lo = cv2.min(cv2.min(patch[:, :, 0], patch[:, :, 1]), patch[:, :, 2])
        mask[cv2.subtract(hi, lo) >= 43] = 0
        if hand is not None:
            mask[hand[top:bottom, left:right] > 0] = 0
        k = max(3, int(0.034 * w) | 1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
        for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            u, v, a, h = cv2.boundingRect(c)
            l, t = u + left, v + top
            if (
                0.72 * w < a < 2.1 * w
                and 0.42 * w < h < 1.65 * w
                and a > 0.73 * h
                and t + h > y - 0.50 * w
                and l + a > x + 0.16 * w
                and l < r - 0.16 * w
                and cv2.contourArea(c) > max(0.36 * w * w, 0.34 * a * h)
            ):
                return "SHAPE"
        return ""
