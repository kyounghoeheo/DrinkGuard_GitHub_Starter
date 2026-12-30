"""컵이 여러 개일 때 내 잔 고르기. 노트북이 고르는 쪽(edge/guard.py)은 test_guard.py에서 확인한다."""

import base64

import cv2
import numpy as np
import pytest
from conftest import wait_for

from edge.cups import HIDDEN, Cups, picture, same
from server import live, store

LEFT, MINE, RIGHT = (60, 200, 160, 340), (260, 210, 370, 350), (480, 190, 580, 330)


def look(cups, seconds, *boxes, every=0.05, start=0.0):
    """같은 장면을 seconds초 동안 본다. 끝난 시각을 돌려준다."""
    t = start
    while t < start + seconds - 1e-9:
        cups.see(t, [(box, 0.8) for box in boxes])
        t += every
    return t


# ── 카메라 노트북이 컵을 세는 법 ──────────────────


def test_가만히_놓인_컵만_왼쪽부터_센다():
    cups = Cups()
    t = look(cups, 1.5, RIGHT, MINE)
    assert cups.steady == [MINE, RIGHT]
    cups.see(t, [(LEFT, 0.9), (MINE, 0.8), (RIGHT, 0.8)])  # 한 화면에만 스쳐 지나간 컵
    assert cups.steady == [MINE, RIGHT]
    cups.see(t + 0.05, [(MINE, 0.8), (RIGHT, 0.1)])  # 컵 하나를 잠깐 놓쳐도 둘이다
    assert cups.steady == [MINE, RIGHT]
    look(cups, 0.6, MINE, start=t + 0.1)
    assert cups.steady == [MINE]  # 치운 컵은 뺀다


@pytest.mark.parametrize("every", [0.04, 0.2, 0.35], ids=lambda s: f"{s}초마다")
def test_옮긴_컵을_두_개로_세지_않는다(every):
    cups = Cups()
    t = look(cups, 2, MINE, every=every)
    while t < 5:
        cups.see(t, [(RIGHT, 0.8)])
        assert len(cups.steady) <= 1
        t += every
    assert cups.steady == [RIGHT]


def test_유리잔_하나를_컵과_와인잔으로_두_번_잡아도_하나다():
    cups = Cups()
    for i in range(10):
        cups.see(i / 10, [(MINE, 0.6), ((262, 208, 371, 352), 0.4)])
    assert cups.steady == [MINE] and cups.doubled


def test_앞뒤로_겹쳐_보이는_컵은_둘이다():
    behind = (265, 150, 365, 280)
    assert not same(MINE, behind)
    cups = Cups()
    look(cups, 1, MINE, behind)
    assert len(cups.steady) == 2 and not cups.doubled


def test_그냥_놓여_있던_컵은_따르는_그릇에서_뺀다():
    behind = (265, 150, 365, 280)  # 화면에서 내 잔 입구 위에 겹쳐 보인다
    cups, seen = Cups(), [(behind, 0.6)]
    t = look(cups, 3, MINE, behind)
    assert cups.moving(seen) == seen  # 방금 온 컵은 따르려는 것일 수 있다
    t = look(cups, 3, MINE, behind, start=t)
    assert cups.moving(seen) == []
    look(cups, 2, MINE, start=t)  # 지나가는 손에 잠깐 가려져도 기억한다
    assert cups.moving(seen) == []
    lifted = [((300, 60, 400, 190), 0.6)]  # 그 컵을 들어 내 잔 위로 가져오면 뺀 것이 아니다
    assert cups.moving(lifted) == lifted


def test_사진에는_컵만_남고_나머지는_덮인다():
    table = np.random.default_rng(0).integers(0, 255, (480, 640, 3), np.uint8)  # 옆 사람과 물건
    cup = (90, 160, 230)
    for left, top, right, bottom in (MINE, RIGHT):
        table[top:bottom, left:right] = cup
    sent = picture(table, [MINE, RIGHT])
    shown = cv2.imdecode(np.frombuffer(base64.b64decode(sent["picture"]), np.uint8), cv2.IMREAD_COLOR).astype(int)
    outside = np.ones(shown.shape[:2], bool)
    height, width = outside.shape
    for left, top, right, bottom in sent["boxes"]:
        x, y, r, b = round(left * width), round(top * height), round(right * width), round(bottom * height)
        assert np.abs(shown[y + 9 : b - 9, x + 9 : r - 9] - cup).max() < 12
        outside[max(0, y - 16) : b + 16, max(0, x - 16) : r + 16] = False  # 가장자리는 JPEG가 조금 번진다
    assert outside.any() and np.abs(shown[outside] - HIDDEN).max() < 12


# ── 휴대폰에서 고르기 ─────────────────────────────

QUESTION = {"asked": 7, "again": False, "picture": base64.b64encode(b"jpeg").decode(),
            "boxes": [[0.1, 0.1, 0.4, 0.9], [0.6, 0.1, 0.9, 0.9]]}
GUARD, CUPS = "/api/tables/T1/guard", "/api/tables/T1/cups"


@pytest.fixture
def laptop(server):
    """노트북이 1초마다 묻는 것. 보이는 컵의 수를 함께 알린다."""
    return lambda cups=2: server.get(f"/api/tables/T1/state?cups={cups}").json()


def test_컵이_하나면_바로_시작한다(laptop, other_phone):
    laptop(1)
    assert other_phone.leave().json()["cups"] is None


def test_컵이_여러_개면_고른_잔을_노트북이_알게_된다(server, laptop, send, other_phone, monkeypatch):
    laptop(2)
    waiting = other_phone.leave().json()
    assert waiting["status"] == "watching" and waiting["cups"]["asked"] == 0  # 사진이 오기 전에도 고르는 화면이 뜬다
    monkeypatch.setattr("server.config.CAMERA", "real")
    server.post(CUPS, json=QUESTION)
    cups = other_phone.state()["cups"]
    assert cups == {"asked": 7, "again": False, "boxes": QUESTION["boxes"], "picked": 0}  # 사진은 여기 들어 있지 않다
    shown = other_phone.call("GET", f"{CUPS}/7")
    assert (shown.content, shown.headers["cache-control"]) == (b"jpeg", "no-store")

    store._run("UPDATE sessions SET started_at = started_at - 20")  # 고르는 데 20초 걸렸다
    assert other_phone.call("POST", f"{CUPS}/7/2").json()["cups"]["picked"] == 2
    assert laptop() == {"watching": True, "session": 1, "asked": 7, "picked": 2}
    send("cup_back")
    state = other_phone.state()
    assert state["cups"] is None and state["alerts"] == []
    assert state["now"] - state["started_at"] < 5  # 고른 때부터 센다
    assert other_phone.call("GET", f"{CUPS}/7").status_code == 404  # 사진은 고르고 나면 지운다
    assert laptop()["asked"] == 0


def test_시작한_휴대폰만_고를_수_있다(server, phone, other_phone):
    server.post(CUPS, json=QUESTION)
    assert other_phone.call("GET", f"{CUPS}/7").status_code == 404
    assert other_phone.call("POST", f"{CUPS}/7/1").status_code == 404
    assert other_phone.state()["cups"] is None


def test_바뀐_사진의_번호로는_고를_수_없다(server, phone):
    server.post(CUPS, json=QUESTION)
    server.post(CUPS, json={**QUESTION, "asked": 8})
    answer = phone.call("POST", f"{CUPS}/7/1")
    assert answer.status_code == 404 and "다시 골라" in answer.json()["detail"]
    assert phone.call("POST", f"{CUPS}/8/3").status_code == 404  # 없는 번호
    assert phone.state()["cups"]["picked"] == 0


def test_고르지_않고_그만두면_지켜보지_못했다고_남는다(laptop, other_phone):
    laptop(2)
    other_phone.leave()
    ended = other_phone.come_back().json()
    [alert] = ended["alerts"]
    assert alert["title"] == "내 잔을 고르기 전에는 지켜보지 못했어요" and alert["level"] == "UNKNOWN"
    assert alert["at"] == ended["started_at"] and alert["until"] and ended["cups"] is None
    laptop(1)
    assert other_phone.leave().json()["cups"] is None  # 다음 감시로 넘어가지 않는다


def test_옮겨진_잔을_다시_고를_때까지는_안_본_시간이다(server, phone, send):
    send("cup_moved")
    server.post(CUPS, json={**QUESTION, "again": True})
    moved, waiting = phone.alerts()
    assert moved["level"] == "L1" and not moved["closed"]
    assert waiting["gap"] and waiting["until"] is None and waiting["closed"]  # 알림을 또 띄우지 않고 시간만 센다
    started = phone.state()["started_at"]
    send("cup_back")
    assert phone.alerts()[1]["until"] and phone.state()["started_at"] == started


def test_안_보인다고_이미_알렸으면_그_알림을_그대로_둔다(server, phone, send):
    send("cup_missing")
    server.post(CUPS, json={**QUESTION, "again": True})
    [alert] = phone.alerts()
    assert alert["level"] == "L1" and not alert["closed"] and alert["until"] is None


def test_감시_중이_아니면_묻지_않는다(server, other_phone):
    assert server.post(CUPS, json=QUESTION).json()["recorded"] is False
    assert live.cameras["T1"].question is None


def test_조작판으로_고르는_화면을_해_볼_수_있다(phone, scene):
    assert scene("cups")["recorded"]
    cups = wait_for(lambda: phone.state()["cups"])
    assert len(cups["boxes"]) == 3
    assert phone.call("GET", f"{CUPS}/{cups['asked']}").content.startswith(b"\xff\xd8")
    assert phone.call("POST", f"{CUPS}/{cups['asked']}/1").json()["cups"] is None  # 노트북이 없으니 바로 끝난다
