"""조작판, 카메라 신호, 기록은 팀원만 쓸 수 있다."""

import csv
import io

import httpx2
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from server import config, store
from server.main import app

TEAM_PAGES = [
    "/dev", "/web/dev.js", "/docs", "/openapi.json",
    "/api/dev/T1/status", "/api/tables/T1/state", "/api/records/events.csv",
]
# 손님 휴대폰이 쓰는 주소. 인터넷에서 누구나 열 수 있으므로, 새 주소는 손님이 써도 되는 것만 여기에 더한다.
GUEST = {
    "/t/{table_id}", "/table/{table_id}", "/web/{name}",
    "/api/tables/{table_id}/guard", "/api/tables/{table_id}/me", "/api/tables/{table_id}/stream",
    "/api/alerts/{alert_id}/seen", "/api/alerts/{alert_id}/close", "/api/chat",
    "/api/alerts/{alert_id}/photos", "/api/alerts/{alert_id}/photos/{number}", "/api/alerts/{alert_id}/photos/seen",
    "/api/alerts/{alert_id}/report", "/api/tables/{table_id}/cups/{asked}", "/api/tables/{table_id}/cups/{asked}/{number}",
}


@pytest.mark.parametrize("path", TEAM_PAGES)
def test_같은_와이파이의_다른_기기는_못_연다(server, path):
    assert server.get(path).status_code == 200
    guest = TestClient(app, base_url="http://192.168.0.10:8000", client=("192.168.0.23", 50000))
    assert guest.get(path).status_code == 403
    tunnel = TestClient(app, base_url="https://something.trycloudflare.com", client=("127.0.0.1", 50000))
    assert tunnel.get(path).status_code == 403


def test_인터넷_주소로는_손님_화면만_열린다(server):
    visitor = TestClient(app, base_url="https://something.trycloudflare.com", client=("203.0.113.7", 50000))
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            answer = visitor.request(method, path.format(table_id="T1", alert_id=1, name="events", on="off", asked=1, number=1))
            assert (answer.status_code == 403) == (path not in GUEST), path


def test_접속한_곳을_속여도_조작판은_열리지_않는다(address):
    """cloudflared는 서버와 같은 컴퓨터에서 접속하고, 손님의 주소는 X-Forwarded-For로 알려 준다."""
    forged = {"Host": "something.trycloudflare.com", "X-Forwarded-For": "127.0.0.1", "X-Forwarded-Proto": "https"}
    for path in TEAM_PAGES:
        assert httpx2.get(address + path).status_code == 200
        assert httpx2.get(address + path, headers=forged).status_code == 403
    page = httpx2.get(address + "/t/T1", headers=forged)
    assert page.status_code == 200 and "secure" in page.headers["set-cookie"].lower()


def test_다른_컴퓨터의_카메라는_열쇠가_있어야_한다(server, monkeypatch):
    laptop = TestClient(app, base_url="http://192.168.0.10:8000", client=("192.168.0.30", 50000))
    path = "/api/tables/T1/state"
    assert laptop.get(path, headers={"X-Edge-Key": ""}).status_code == 403  # 열쇠를 정하지 않았으면 아무도 못 쓴다
    monkeypatch.setattr(config, "EDGE_KEY", "team5-secret")
    assert laptop.get(path, headers={"X-Edge-Key": "wrong"}).status_code == 403
    assert laptop.get(path, headers={"X-Edge-Key": "team5-secret"}).status_code == 200


def test_기록을_엑셀로_열_수_있다(server, phone, scene):
    alert_id = scene("cover")["event_id"]
    phone.ask(alert_id, "free", '=HYPERLINK("http://bad")')
    phone.call("POST", f"/api/alerts/{alert_id}/seen")

    def rows(name):
        content = server.get(f"/api/records/{name}.csv").content
        assert content.startswith("\ufeff".encode())  # 이 표시가 있어야 엑셀에서 한글이 깨지지 않는다
        return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))

    [event] = rows("events")
    assert event["title"] == "손이 잔 입구를 가렸어요" and event["at"].startswith("20") and event["delay_s"]
    [chat] = rows("chats")
    assert chat["question"].startswith("'=")  # 수식으로 실행되지 않는다


def test_NPU_호출이_저절로_기록된다(server):
    with store.npu_call("이미지 판독", "gemma") as call:
        call.input_tokens, call.output_tokens = 1200, 80
    with pytest.raises(TimeoutError), store.npu_call("답변 작성", "gemma"):
        raise TimeoutError("응답 없음")
    good, bad = store.export("npu_calls")
    assert (good["ok"], good["input_tokens"], good["output_tokens"]) == (1, 1200, 80)
    assert bad["ok"] == 0 and "응답 없음" in bad["error"]


def test_수업에서_쓴_ChatOpenAI로_불러도_토큰_수가_남는다(server):
    answer = AIMessage("네", usage_metadata={"input_tokens": 1200, "output_tokens": 80, "total_tokens": 1280})
    with store.npu_call("답변 작성", "gemma") as call:
        call.usage(answer)
    (row,) = store.export("npu_calls")
    assert (row["input_tokens"], row["output_tokens"]) == (1200, 80)
