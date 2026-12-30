"""손님 휴대폰이 부르는 주소."""

import asyncio
import logging
import time
from base64 import b64decode
from collections.abc import AsyncIterable

from fastapi import APIRouter, HTTPException, Response
from fastapi.sse import EventSourceResponse

from contracts.rag import Answer, HelpRequest

from . import answers, camera, config, fakes, live, photos, report, store
from .access import Phone, Table
from .models import ChatIn, ChatOut, Cups, CupsIn, EventIn, GuestState, ReportOut

router = APIRouter(prefix="/api")
log = logging.getLogger("uvicorn.error")

BUTTONS = {
    "report": "신고하고 싶어요",
    "nearby": "의심 가는 사람이 옆에 있어요",
    "check": "약이 들었는지 확인하고 싶어요",
    "drank": "이미 마셨어요",
}


# ── 감시 시작과 종료 ──────────────────────────────────────────────


@router.post("/tables/{table_id}/guard")
async def start(table_id: Table, phone: Phone) -> GuestState:
    cam = live.cameras[table_id]
    if not cam.on():
        raise HTTPException(503, "카메라가 연결되지 않아 시작할 수 없어요.")
    if store.start_session(table_id, phone):
        cam.question = Cups() if cam.cups > 1 else None  # 컵이 여러 개면 곧 노트북이 고를 사진을 보낸다
    elif store.active_session(table_id)["owner"] != phone:
        raise HTTPException(409, "이미 감시 중이에요.")
    live.refresh(table_id)
    return live.guest_state(table_id, phone)


@router.delete("/tables/{table_id}/guard")
async def end(table_id: Table, phone: Phone) -> GuestState:
    session = store.active_session(table_id)
    if session and session["owner"] != phone:
        raise HTTPException(403, "감시를 시작한 휴대폰에서만 끌 수 있어요.")
    camera.end(table_id)
    return live.guest_state(table_id, phone)


# ── 컵이 여러 개일 때 내 잔 고르기 ────────────────────────────────


@router.get("/tables/{table_id}/cups/{asked}")
async def cups_picture(table_id: Table, asked: int, phone: Phone) -> Response:
    picture = b64decode(_my_question(table_id, asked, phone).picture)
    return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/tables/{table_id}/cups/{asked}/{number}")
async def pick(table_id: Table, asked: int, number: int, phone: Phone) -> GuestState:
    """고른 컵을 적어 둔다. 노트북이 1초 안에 알고 그 컵을 지켜보기 시작하면 cup_back을 보낸다."""
    question = _my_question(table_id, asked, phone)
    if not 1 <= number <= len(question.boxes):
        raise HTTPException(404, "없는 컵이에요.")
    question.picked = number
    if config.CAMERA == "fake":  # 고정해 줄 노트북이 없다
        camera.handle(table_id, EventIn(kind="cup_back", started_at=time.time()), source="fake")
    live.refresh(table_id)
    return live.guest_state(table_id, phone)


def _my_question(table_id: str, asked: int, phone: str) -> CupsIn:
    session, question = store.active_session(table_id), live.cameras[table_id].question
    if not session or session["owner"] != phone or not question or question.asked != asked or not asked:
        raise HTTPException(404, "사진이 바뀌었어요. 다시 골라 주세요.")
    return question


# ── 화면에 보여 줄 상태 ───────────────────────────────────────────


@router.get("/tables/{table_id}/me")
async def me(table_id: Table, phone: Phone) -> GuestState:
    return live.guest_state(table_id, phone)


@router.get("/tables/{table_id}/stream", response_class=EventSourceResponse)
async def stream(table_id: Table, phone: Phone) -> AsyncIterable[GuestState]:
    """SSE. 연결하면 지금 상태를 보내고, 바뀔 때마다 다시 보낸다."""
    with live.screen(table_id) as changed:
        while True:
            changed.clear()
            yield live.guest_state(table_id, phone)
            await changed.wait()


# ── 알림 ──────────────────────────────────────────────────────────


@router.post("/alerts/{alert_id}/seen", status_code=204)
async def seen(alert_id: int, phone: Phone) -> None:
    store.mark_seen(_my_alert(alert_id, phone)["id"])


@router.post("/alerts/{alert_id}/close", status_code=204)
async def close(alert_id: int, phone: Phone) -> None:
    """'제가 한 거예요'. 알림만 닫고 기록과 감시는 그대로 둔다."""
    alert = _my_alert(alert_id, phone)
    store.close_event(alert["id"])
    live.refresh(alert["table_id"])


@router.get("/alerts/{alert_id}/photos/{number}")
async def photo(alert_id: int, number: int, phone: Phone) -> Response:
    """알림에 딸린 사진 한 장(1~6)."""
    shots = photos.of(_my_alert(alert_id, phone)["id"])
    if shots is None or not 1 <= number <= len(shots.jpegs):
        raise HTTPException(404, "사진이 없어요.")
    return Response(shots.jpegs[number - 1], media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/alerts/{alert_id}/photos/seen", status_code=204)
async def photos_seen(alert_id: int, phone: Phone) -> None:
    store.mark_photos_seen(_my_alert(alert_id, phone)["id"])


@router.delete("/alerts/{alert_id}/photos", status_code=204)
async def delete_photos(alert_id: int, phone: Phone) -> None:
    alert = _my_alert(alert_id, phone)
    photos.delete(alert["id"])
    live.refresh(alert["table_id"])


@router.post("/alerts/{alert_id}/report")
async def report_sentence(alert_id: int, phone: Phone) -> ReportOut:
    """112에 말할 문장을 NPU가 사진에서 본 대로 자세히 쓴다. 휴대폰은 기다리는 동안 정해 둔 문장을 보여 준다."""
    alert = _my_alert(alert_id, phone)
    sentence = ""
    # 사진에서 본 손동작이 있을 때만 쓸 말이 있다.
    if config.RAG == "real" and alert["kind"] == "hand" and alert["level"] != "UNKNOWN":
        writing = asyncio.to_thread(report.write, alert["title"], alert["detail"])
        try:
            sentence = await asyncio.wait_for(writing, config.REPORT_TIMEOUT_S)
        except Exception as e:
            log.warning("신고 문장 실패: %s %.300s", type(e).__name__, e)
    return ReportOut(sentence=sentence)


def _my_alert(alert_id: int, phone: str):
    alert = store.event_of(alert_id, phone)
    if alert is None:
        raise HTTPException(404, "알림을 찾을 수 없어요.")
    return alert


# ── 도움 버튼과 질문 ──────────────────────────────────────────────


@router.post("/chat")
async def chat(body: ChatIn, phone: Phone) -> ChatOut:
    alert = _my_alert(body.alert_id, phone)
    if body.help_type == "free":
        # 앞서 물은 말도 함께 보내야 “그건 어디서 해요?”처럼 이어서 물을 수 있다.
        asked = [c["question"] for c in store.chats(alert["session_id"]) if c["status"] == "answered"]
        request = HelpRequest(topic="question", question=body.question, history=asked[-3:], message=alert["title"])
    else:  # 버튼마다 무엇을 찾을지는 rag/prompts.py가 정한다
        request = HelpRequest(topic=body.help_type, message=alert["title"])

    answer_with = fakes.answer if config.RAG == "fake" else answers.answer
    started, calls, error = time.perf_counter(), [], ""
    try:
        reply, trace = await asyncio.wait_for(asyncio.to_thread(answer_with, request), config.RAG_TIMEOUT_S)
        if reply.status == "error" or (reply.status == "ok" and not reply.sources):
            raise ValueError("답변이나 출처가 비어 있어요")
        calls, error = trace["calls"], trace.get("error") or trace.get("problem") or ""
        status = "answered" if reply.status == "ok" else "not_found"
    except Exception as e:
        # 답변이 실패해도 휴대폰에는 112·119 버튼이 남는다.
        reply, status, error = Answer(status="error"), "failed", f"{type(e).__name__}: {e}"[:300]
        log.warning("답변 실패: %s", error)

    store.add_chat(
        alert["id"],
        help_type=body.help_type,
        question=BUTTONS.get(body.help_type, body.question),
        status=status,
        answer=reply,
        rag=config.RAG if config.RAG == "fake" or status == "failed" else reply.engine,
        calls=calls,
        total_ms=round((time.perf_counter() - started) * 1000),
        error=error,
    )
    return ChatOut(
        status=status, text=reply.text, steps=reply.steps, sources=reply.sources, fake=config.RAG == "fake"
    )
