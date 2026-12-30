"""카메라 노트북(A)이 보내는 신호를 받아 등급을 정하고, 기록하고, 손님 휴대폰에 알린다."""

import asyncio
import logging
import time

from fastapi import APIRouter, Depends

from . import config, live, rules, store, vlm
from .access import Table, team_only
from .models import CameraState, EventIn, EventOut, Observation

router = APIRouter(prefix="/api/tables/{table_id}", dependencies=[Depends(team_only)])
log = logging.getLogger("uvicorn.error")
_reading: set[asyncio.Task] = set()  # 판독이 끝날 때까지 작업을 붙잡아 둔다


@router.get("/state")
async def state(table_id: Table) -> CameraState:
    """노트북이 1초마다 물어본다. 이 신호가 끊기면 카메라가 꺼진 것으로 본다."""
    live.cameras[table_id].called_at = time.time()
    session = store.active_session(table_id)
    return CameraState(watching=session is not None, session=session["id"] if session else None)


@router.post("/events")
async def receive(table_id: Table, event: EventIn) -> EventOut:
    return handle(table_id, event, source="camera")


def handle(table_id: str, event: EventIn, source: str) -> EventOut:
    session = store.active_session(table_id)
    if session is None:
        return EventOut(recorded=False)
    at = min(max(event.started_at.timestamp(), session["started_at"]), time.time())

    if event.kind == "hand" and event.observation is None:
        # 판독은 몇 초 걸리므로 노트북에는 바로 답하고 뒤에서 읽는다.
        task = asyncio.create_task(_read_and_record(session, event, at, source))
        _reading.add(task)
        task.add_done_callback(_reading.discard)
        return EventOut(recorded=True)

    gap = store.open_gap(session["id"])
    if gap and _ends(gap, event.kind):
        store.close_gap(session["id"], at)
        live.refresh(table_id)
        gap = None
    if event.kind == "cup_back":
        return EventOut(recorded=True)
    if gap and event.kind != "hand":  # 안 보인다고 이미 알렸다
        return EventOut(recorded=True, event_id=gap["id"], level=gap["level"])
    return _record(session, event.kind, event.observation, at, source, event.signals)


def _ends(gap, kind: str) -> bool:
    """새로 온 신호가 '잔이 안 보인다'를 끝내는지."""
    if kind in ("cup_back", "cup_moved") or gap["source"] == "server":  # 다시 보이거나, 꺼졌던 노트북이 돌아왔다
        return True
    return kind == "cup_missing" and gap["result"] == "unseen"  # 카메라는 돌아왔는데 잔이 없다. 새로 알린다


async def _read_and_record(session, event: EventIn, at: float, source: str) -> None:
    seen = await _read(event)
    _record(session, event.kind, seen, at, source, event.signals)


async def _read(event: EventIn) -> Observation | None:
    for turn in (1, 2):
        try:
            reading = asyncio.to_thread(vlm.read_frames, event.frames, event.offsets_ms, event.simulated)
            return await asyncio.wait_for(reading, config.VLM_TIMEOUT_S)
        except Exception as e:
            log.warning("사진 판독 실패 %d/2: %s %.300s", turn, type(e).__name__, e)
    return None


def _record(session, kind: str, seen: Observation | None, at: float, source: str, signals=()) -> EventOut:
    result = rules.judge(kind, seen, signals)
    notice = rules.NOTICES[result]
    # 손동작을 읽지 못한 것은 그 몇 초만의 일이다. 잔이 안 보이는 것은 다시 보일 때까지 이어진다.
    until = time.time() if kind == "hand" and result == "unseen" else None
    event_id = store.add_event(
        session["id"],
        kind=kind,
        result=result,
        notice=notice,
        detail=_evidence(seen) if seen else "",
        source=source,
        at=at,
        until=until,
    )
    live.refresh(session["table_id"])
    return EventOut(recorded=True, event_id=event_id, level=notice.level)


def _evidence(seen: Observation) -> str:
    numbers = ", ".join(map(str, seen.evidence_frames))
    return f"{seen.reason} (사진 {numbers})" if numbers else seen.reason


# ── 카메라가 꺼졌을 때 ────────────────────────────────────────────


async def watch_connection() -> None:
    while True:
        for table_id in config.TABLES:
            try:
                check_connection(table_id)
            except Exception:  # 한 번 실패해도 다음 1초에 다시 확인한다
                log.exception("카메라 연결을 확인하지 못했어요")
        await asyncio.sleep(1)


def check_connection(table_id: str) -> None:
    """노트북이나 서버가 꺼져 있던 시간을 '관찰 불가'로 남긴다. 꺼진 노트북은 스스로 알릴 수 없기 때문이다."""
    session = store.active_session(table_id)
    if session is None:
        return
    cam = live.cameras[table_id]
    on = cam.on()
    silent_for = time.time() - session["watched_until"]
    gap = store.open_gap(session["id"])

    if gap is None and (not on or silent_for > config.CAMERA_TIMEOUT_S):
        _record(session, "camera_lost", None, session["watched_until"], source="server")
    elif gap and gap["source"] == "server" and on:
        store.close_gap(session["id"], time.time())
        live.refresh(table_id)
    if on:
        store.mark_watched(session["id"], cam.watched_until())
