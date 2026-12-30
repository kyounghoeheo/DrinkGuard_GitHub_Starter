"""카메라 노트북(A)이 보내는 신호를 받아 등급을 정하고, 기록하고, 손님 휴대폰에 알린다."""

import asyncio
import logging
import time
from base64 import b64decode

from fastapi import APIRouter, Depends

from . import config, live, photos, rules, store, vlm
from .access import Table, team_only
from .models import CameraState, Cups, CupsIn, EventIn, EventOut, Observation

router = APIRouter(prefix="/api/tables/{table_id}", dependencies=[Depends(team_only)])
log = logging.getLogger("uvicorn.error")
_reading: set[asyncio.Task] = set()  # 판독이 끝날 때까지 작업을 붙잡아 둔다


@router.get("/state")
async def state(table_id: Table, cups: int = 0) -> CameraState:
    """노트북이 1초마다 물어본다. 이 신호가 끊기면 카메라가 꺼진 것으로 본다. cups는 지금 보이는 컵의 수."""
    cam = live.cameras[table_id]
    cam.called_at, cam.cups = time.time(), cups
    session, question = store.active_session(table_id), cam.question or Cups()
    return CameraState(
        watching=session is not None, session=session["id"] if session else None,
        asked=question.asked, picked=question.picked,
    )


@router.post("/events")
async def receive(table_id: Table, event: EventIn) -> EventOut:
    return handle(table_id, event, source="camera")


@router.post("/cups")
async def which_cup(table_id: Table, question: CupsIn) -> EventOut:
    """컵이 여러 개라 어느 것이 손님의 잔인지 모를 때. 휴대폰에 사진을 보여 주고 고르게 한다."""
    return ask(table_id, question)


def ask(table_id: str, question: CupsIn) -> EventOut:
    session = store.active_session(table_id)
    if session is None:
        return EventOut(recorded=False)
    if question.again:
        _not_picked(session, time.time())
    live.cameras[table_id].question = question
    live.refresh(table_id)
    return EventOut(recorded=True)


def _not_picked(session, since: float) -> None:
    """잔을 고르기 전이라 지켜보지 못한 시간을 남긴다. 알림 대신 고르는 화면이 뜨므로 처음부터 닫아 둔다."""
    if store.open_gap(session["id"]) is None:
        event = EventIn(kind="cup_not_picked", started_at=since)
        store.close_event(_record(session, event, None, since, source="camera").event_id)


def end(table_id: str) -> None:
    session, cam = store.active_session(table_id), live.cameras[table_id]
    if session is None:
        return
    if cam.question and not cam.question.again:  # 고르지 않고 끝냈으니 한 번도 지켜보지 못했다
        _not_picked(session, session["started_at"])
    cam.question = None
    store.end_session(session["id"])
    live.refresh(table_id)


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
        cam = live.cameras[table_id]
        if cam.question:  # 손님이 고른 잔을 지켜보기 시작했다
            if not cam.question.again:
                store.restart(session["id"], at)
            cam.question = None
            live.refresh(table_id)
        return EventOut(recorded=True)
    if gap and event.kind != "hand":  # 안 보인다고 이미 알렸다
        return EventOut(recorded=True, event_id=gap["id"], level=gap["level"])
    return _record(session, event, event.observation, at, source, _photos_to_show(event))


def _ends(gap, kind: str) -> bool:
    """새로 온 신호가 '잔이 안 보인다'를 끝내는지."""
    if kind in ("cup_back", "cup_moved") or gap["source"] == "server":  # 다시 보이거나, 꺼졌던 노트북이 돌아왔다
        return True
    return kind == "cup_missing" and gap["result"] == "unseen"  # 카메라는 돌아왔는데 잔이 없다. 새로 알린다


async def _read_and_record(session, event: EventIn, at: float, source: str) -> None:
    # 얼굴이 있는지는 여기서 한 번만 본다. 0.5초쯤 걸려서 판독과 사진 준비가 따로 보면 알림이 그만큼 늦어진다.
    jpegs = await asyncio.to_thread(_photos_to_show, event)
    seen = await _read(event, None if jpegs is None else not jpegs)
    _record(session, event, seen, at, source, jpegs)


async def _read(event: EventIn, face: bool | None) -> Observation | None:
    for turn in (1, 2):
        try:
            reading = asyncio.to_thread(vlm.read_frames, event.frames, event.offsets_ms, event.simulated, face)
            return await asyncio.wait_for(reading, config.VLM_TIMEOUT_S)
        except Exception as e:
            log.warning("사진 판독 실패 %d/2: %s %.300s", turn, type(e).__name__, e)
    return None


def _photos_to_show(event: EventIn) -> list[bytes] | None:
    """손님에게 보여 줄 사진. 얼굴이 잡혔으면 빈 목록, 사진이 없거나 얼굴이 있는지 볼 수 없으면 None."""
    if not event.frames:
        return None
    try:
        if vlm.shows_a_face(event.frames, event.simulated):
            return []
        return [b64decode(frame) for frame in event.frames]
    except Exception as e:  # 사진을 못 보여 줘도 알림은 가야 한다
        log.warning("사진을 보여 줄 수 없어요: %s %.300s", type(e).__name__, e)
        return None


def _record(session, event: EventIn, seen: Observation | None, at: float, source: str, jpegs=None) -> EventOut:
    kind = event.kind
    result = rules.judge(kind, seen, event.signals)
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
    if jpegs is not None and notice.level != "L0":
        photos.keep(event_id, photos.Photos(session["id"], event.offsets_ms if jpegs else [], jpegs))
    live.refresh(session["table_id"])
    return EventOut(recorded=True, event_id=event_id, level=notice.level)


def _evidence(seen: Observation) -> str:
    numbers = ", ".join(map(str, seen.evidence_frames))
    return f"{seen.reason} (사진 {numbers})" if numbers else seen.reason


# ── 카메라가 꺼졌을 때 ────────────────────────────────────────────


async def watch_connection() -> None:
    while True:
        try:
            photos.delete_old()
            for table_id in config.TABLES:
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
        since = session["watched_until"]
        _record(session, EventIn(kind="camera_lost", started_at=since), None, since, source="server")
    elif gap and gap["source"] == "server" and on:
        store.close_gap(session["id"], time.time())
        live.refresh(table_id)
    if on:
        store.mark_watched(session["id"], cam.watched_until())
