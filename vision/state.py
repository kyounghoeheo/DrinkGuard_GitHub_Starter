from dataclasses import dataclass

import cv2
import numpy as np

from .actions import Actions, Vessel
from .geometry import hand_mask, measure, relative, rim_box
from .position import Position

LABELS = {
    "CLEAR": "가림 없음",
    "NEAR": "접근",
    "BRIEF": "순간 가림",
    "COVER": "지속 가림",
    "UNKNOWN": "관찰 불가",
}
COLORS = dict(zip(LABELS, ("#46e6bd", "#f9d571", "#ffa154", "#ff696e", "#aab8cc")))


@dataclass(frozen=True)
class Limits:
    approach: float = 0.5
    area: int = 12
    seconds: float = 0.4


@dataclass
class Reading:
    state: str = "UNKNOWN"
    mode: str = "AUTO"
    box: tuple | None = None
    rim: tuple | None = None
    score: float | None = None
    gap: float | None = None
    area: float = 0.0
    elapsed: float = 0.0
    reason: str = ""
    actions: tuple = ()
    vessel: str = ""
    stage: str = ""
    exposure: str = ""
    body_change: float | None = None
    capture_fps: float = 0.0
    yolo_ms: float | None = None
    hand_ms: float | None = None
    ui_ms: float = 0.0


class Monitor:
    def __init__(self):
        self.manual = self.custom = self.last_box = self.started = None
        self.seen = self.last_t = None
        self.overlap = False
        self.limits = None
        self.locked = None
        self.vessel = None
        self.preview_ref = None
        self.restart()

    def restart(self):
        self.started = self.above = None
        self.actions = Actions()

    def arm(self, frame, item):
        if (
            not item.rim
            or not item.box
            or item.state == "UNKNOWN"
            or item.mode == "HOLD"
            or (item.score is not None and item.score < 0.30)
        ):
            return False
        self.position = Position(frame, item.box)
        self.vessel = Vessel(frame, item.rim)
        self.locked = (item.box, item.rim, "LOCK_" + item.mode)
        self.restart()
        return True

    def fix(self, cup, rim=None):
        self.__init__()
        self.manual = cup
        self.custom = relative(cup, rim) if rim else None

    def correct(self, cup, rim):
        self.custom = relative(cup, rim)
        self.restart()

    def step(self, shape, cups, hands, t, limits, frame=None, objects=(), scanned=True):
        if self.limits != limits or (self.last_t is not None and t - self.last_t > 0.5):
            self.restart()
        self.limits, self.last_t = limits, t
        item = Reading()
        mask = hand_mask(shape, hands) if hands else None
        if self.locked:
            item.box, item.rim, item.mode = self.locked
        elif self.manual:
            item.mode, item.box = "MANUAL", self.manual
        elif len(cups) == 1:
            item.box, item.score = cups[0]
            if self.last_box and self.seen is not None and 0 <= t - self.seen <= 0.45:
                x, y, r, b = self.last_box
                if all(
                    abs(a - c) <= 0.13 * d
                    for a, c, d in zip(item.box, self.last_box, (r - x, b - y) * 2)
                ):
                    item.box = tuple(
                        round(0.45 * a + 0.55 * c)
                        for a, c in zip(item.box, self.last_box)
                    )
            if item.score is not None and item.score < 0.30:
                item.reason = "낮은 신뢰도 · 재확인 중"
            elif item.score is None or item.score >= 0.30:
                self.seen = t
            self.last_box = item.box
            self.preview_ref = Position(frame, item.box) if frame is not None else None
            if self.custom:
                item.mode = "ADJUST"
        elif (
            not cups
            and self.last_box
            and self.seen is not None
            and t - self.seen <= 0.5
            and t >= self.seen
            and (
                (
                    hands
                    and (
                        self.overlap
                        or measure(rim_box(self.last_box, self.custom), mask)[1] > 0
                    )
                )
                or (
                    self.preview_ref is not None
                    and frame is not None
                    and np.mean(
                        cv2.absdiff(self.preview_ref.ref, self.preview_ref.patch(frame))
                        > 40
                    )
                    < 0.20
                )
            )
        ):
            item.box, item.mode = self.last_box, "HOLD"
        else:
            self.started = self.last_box = None
            self.overlap = False
            item.reason = (
                "컵이 여러 개입니다. 직접 지정하세요."
                if cups
                else "컵을 찾지 못했습니다."
            )
            return item, None
        item.rim = item.rim or rim_box(item.box, self.custom)
        x, y, r, b = item.rim
        h, w = shape[:2]
        if x < 0 or y < 0 or r > w or b > h or r <= x or b <= y:
            self.started = None
            item.reason = "입구 위치를 다시 지정하세요."
            return item, None
        common = None
        if hands:
            item.gap, item.area, common = measure(item.rim, mask)
        self.overlap = item.area > 0
        if item.mode == "HOLD" and not self.overlap:
            self.started = None
            item.reason = "이전 위치 · 재확인 중"
            return item, common
        if self.locked:
            if frame is not None:
                signal = (
                    self.position.check(frame, cups, mask, t, self.overlap)
                    if scanned
                    else ""
                )
                if scanned and self.position.changed is not None:
                    item.body_change = round(self.position.changed, 3)
                if self.position.status:
                    item.reason = "컵 위치 재확인 필요"
                    item.actions = (signal,) if signal else ()
                    self.restart()
                    return item, common
                if not self.position.displaced:
                    item.vessel = self.vessel.check(frame, objects, t, mask)
            if item.vessel == "SHAPE" and (
                item.area > 0
                or any(
                    abs((hand[4, 0] + hand[8, 0]) / 2 - (x + r) / 2) < 0.6 * (r - x)
                    and min(hand[4, 1], hand[8, 1]) > y - 0.25 * (r - x)
                    for hand in hands
                )
            ):
                item.vessel = ""
            item.actions = self.actions.update(hands, item.rim, t, item.vessel)
            item.stage = self.actions.stage
        if item.area >= limits.area:
            self.above = t
            if self.started is None:
                self.started = t
            item.elapsed = t - self.started
        elif (
            self.locked
            and self.started is not None
            and self.above is not None
            and t - self.above <= 0.16
            and (not hands or item.area >= limits.area * 0.45)
        ):
            item.elapsed = self.above - self.started
        else:
            self.started = None
        if (
            self.started is not None
            and item.elapsed + 1e-8 >= limits.seconds
            and self.overlap
        ):
            item.state = "COVER"
        elif self.overlap:
            item.state = "BRIEF"
        elif item.gap is not None and item.gap <= limits.approach:
            item.state = "NEAR"
        else:
            item.state = "CLEAR"
        return item, common
