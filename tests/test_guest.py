"""손님 휴대폰에서 일어나는 일."""

import time

import pytest

from rag.schemas import Answer
from server import answers, config, fakes, store


def test_자리_비움부터_돌아왔어요까지(phone):
    assert phone.state()["status"] == "watching"
    assert phone.come_back().json()["status"] == "ended"
    assert phone.leave().json()["status"] == "watching"


def test_두_번_눌러도_감시는_하나다(phone):
    started = phone.state()["started_at"]
    assert phone.leave().json()["started_at"] == started


def test_시작한_휴대폰만_알림을_보고_끌_수_있다(phone, other_phone, scene):
    alert_id = scene("put_in")["event_id"]

    assert other_phone.state()["status"] == "busy"
    assert other_phone.state()["alerts"] == []
    assert other_phone.leave().status_code == 409
    assert other_phone.come_back().status_code == 403
    assert other_phone.call("POST", f"/api/alerts/{alert_id}/close").status_code == 404
    assert other_phone.ask(alert_id, "report").status_code == 404

    assert [a["id"] for a in phone.alerts()] == [alert_id]


def test_앞_손님의_알림이_다음_손님에게_보이지_않는다(phone, other_phone, scene):
    scene("put_in")
    phone.come_back()
    assert other_phone.state()["status"] == "idle"
    assert other_phone.leave().json()["alerts"] == []


def test_QR로_들어오지_않은_휴대폰은_쓸_수_없다(server):
    assert server.get("/api/tables/T1/me").status_code == 401
    assert server.post("/api/tables/T1/guard").status_code == 401


def test_손이_지나가면_알리지_않고_기록만_한다(phone, scene):
    assert scene("pass")["level"] == "L0"
    assert phone.alerts() == []
    assert phone.state()["passes"] == 1


def test_제가_한_거예요는_알림만_닫는다(phone, scene):
    alert_id = scene("cover")["event_id"]
    phone.call("POST", f"/api/alerts/{alert_id}/close")

    assert phone.alerts()[0]["closed"]
    assert phone.state()["status"] == "watching"
    assert len(store.export("events")) == 1


def test_카메라가_꺼져_있으면_시작할_수_없다(server, other_phone):
    server.post("/api/dev/T1/camera/off")
    assert other_phone.leave().status_code == 503
    assert other_phone.state()["status"] == "idle"


# ── 도움 버튼과 질문 ──────────────────────────────


@pytest.mark.parametrize("button", ["report", "nearby", "check", "drank"])
def test_버튼_답변에는_출처가_있다(phone, scene, button):
    answer = phone.ask(scene("cover")["event_id"], button).json()
    assert answer["status"] == "answered" and answer["fake"] and answer["text"]
    assert answer["sources"] and all(s["org"] and s["url"] and s["quote"] for s in answer["sources"])


def test_근거가_없는_질문은_확인할_수_없다고_답한다(phone, scene):
    answer = phone.ask(scene("cover")["event_id"], "free", "무슨 약을 넣은 거예요?").json()
    assert answer["status"] == "not_found" and answer["text"] == "" and answer["sources"] == []


def test_빈_질문은_받지_않는다(phone, scene):
    assert phone.ask(scene("cover")["event_id"], "free", "   ").status_code == 422


def test_RAG에는_관찰한_동작과_앞서_물은_말이_함께_간다(phone, scene, monkeypatch):
    received = []

    def answer(request):
        received.append(request)
        return fakes.answer(received[0])

    monkeypatch.setattr(config, "RAG", "real")
    monkeypatch.setattr(answers, "answer", answer)
    alert_id = scene("put_in")["event_id"]
    phone.ask(alert_id, "report")
    phone.ask(alert_id, "free", "버려도 되나요?")

    button, question = received
    assert button.topic == "report" and button.message == "잔에 무언가 넣는 동작이 보였어요"
    assert button.question == "" and button.history == []  # 버튼은 rag/에 정해 둔 검색어로 찾는다
    assert question.topic == "question" and question.question == "버려도 되나요?"
    assert question.history == ["신고하고 싶어요"]


def _no_source(request):
    return Answer(status="ok", text="말"), {"calls": []}


@pytest.mark.parametrize(
    "broken",
    [lambda request: 1 / 0, lambda request: time.sleep(0.5), _no_source],
    ids=["오류", "시간_초과", "출처_없는_답변"],
)
def test_RAG가_고장_나도_화면은_남는다(phone, scene, monkeypatch, broken):
    monkeypatch.setattr(config, "RAG", "real")
    monkeypatch.setattr(config, "RAG_TIMEOUT_S", 0.1)
    monkeypatch.setattr(answers, "answer", broken)
    answer = phone.ask(scene("cover")["event_id"], "report")
    assert answer.status_code == 200 and answer.json()["status"] == "failed"
    assert store.export("chats")[0]["error"]
