"""지금 상태. 남겨야 하는 것은 store.py(DB)에 있고, 여기에는 서버를 끄면 없어져도 되는 것만 둔다."""

import asyncio
import time
from collections import defaultdict
from contextlib import contextmanager

from . import config, photos, rules, store
from .models import Alert, Cups, GuestState


class Camera:
    def __init__(self):
        self.called_at = 0.0  # 노트북이 마지막으로 신호를 보낸 시각
        self.fake_on = True  # CAMERA=fake일 때 조작판이 끄고 켠다
        self.cups = 0  # 노트북에 지금 보이는 컵의 수
        self.question: Cups | None = None  # 어느 것이 내 잔인지 손님에게 물어 둔 것

    def on(self) -> bool:
        if config.CAMERA == "fake":
            return self.fake_on
        return time.time() - self.called_at < config.CAMERA_TIMEOUT_S

    def watched_until(self) -> float:
        """카메라가 보고 있었다고 확인된 마지막 시각. on()일 때만 쓴다."""
        return time.time() if config.CAMERA == "fake" else self.called_at


cameras = {table_id: Camera() for table_id in config.TABLES}

_screens: dict[str, set[asyncio.Event]] = defaultdict(set)  # 열려 있는 휴대폰 화면


@contextmanager
def screen(table_id: str):
    changed = asyncio.Event()
    _screens[table_id].add(changed)
    try:
        yield changed
    finally:
        _screens[table_id].discard(changed)


def refresh(table_id: str) -> None:
    """기록이 바뀌었으니 열려 있는 휴대폰 화면에 새 상태를 보내게 한다."""
    for changed in _screens[table_id]:
        changed.set()


def guest_state(table_id: str, phone: str) -> GuestState:
    """이 휴대폰에 보여 줄 것. 감시를 시작한 휴대폰이 아니면 알림을 넣지 않는다."""
    state = GuestState(
        status="idle", now=time.time(), camera=cameras[table_id].on(), real_calls=config.REAL_CALLS,
        photo_minutes=config.PHOTO_MINUTES,
    )
    active = store.active_session(table_id)
    if active and active["owner"] != phone:
        state.status = "busy"
        return state

    session = active or store.last_session(table_id, phone)
    if session:
        rows = store.events(session["id"])
        state.status = "watching" if active else "ended"
        state.started_at, state.ended_at = session["started_at"], session["ended_at"]
        state.passes = sum(row["level"] == "L0" for row in rows)
        state.alerts = [_alert(row) for row in rows if row["level"] != "L0"]
        state.cups = cameras[table_id].question if active else None
    return state


def _alert(row) -> Alert:
    notice = rules.NOTICES[row["result"]]
    over = row["until"] is not None
    shots = photos.of(row["id"])
    return Alert(
        id=row["id"],
        level=row["level"],
        label=notice.label,
        title=notice.ended if over and notice.ended else row["title"],
        note=notice.note,
        advice=notice.advice,
        at=row["at"],
        gap=row["result"] in rules.GAPS,
        until=row["until"],
        photos=shots and shots.offsets_ms,
        report=notice.report,
        closed=row["closed_at"] is not None,
        seen=row["seen_at"] is not None,
    )
