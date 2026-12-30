"""휴대폰의 ‘자리 비움’에 맞춰 비전을 켜고 끄며 신호를 보내는 부분. 카메라 없이 확인한다."""

import base64
import gc
import time
import tkinter as tk

import cv2
import numpy as np
import pytest

from edge import guard
from edge.app import LinkedDashboard
from edge.cups import Cups
from edge.guard import Guard
from edge.link import Link
from server import config, live, vlm
from server.models import Observation
from vision.demo import sample
from vision.packet import Packets
from vision.state import Limits, Monitor, Reading
from vision.ui import Dashboard

FRAME, CUPS, _ = sample(0, True)
LEFT, RIGHT = (60, 219, 260, 486), (700, 219, 900, 486)  # 옆 사람의 잔


class Window:
    """비전 창 대신. 컵을 찾고 사진을 묶는 일은 비전의 실제 코드가 한다."""

    def __init__(self, folder):
        self.folder = folder
        self.active = self.received = True
        self.tool = self.packets = None
        self.monitor, self.item = Monitor(), Reading()
        self.cups = Cups()
        self.last = 0.0
        self.broken, self.starts = False, 0

    def show(self, t, frame, cups, hands):
        self.last = t
        self.frame = frame
        self.cups.see(t, cups)
        self.item, _ = self.monitor.step(frame.shape, cups, hands, t, Limits(), frame)
        if self.monitor.locked:
            self.packets.update(t, frame, self.item, bool(hands))

    def lock(self):
        if not self.monitor.arm(self.frame, self.item):
            return False
        self.packets = Packets(self.folder, "SIMULATED", sink=self.guard.packet)
        return True

    def choose(self, box):
        self.monitor.fix(box)
        self.item = Reading()

    def unlock(self):
        if self.packets:
            self.packets.close()
        self.packets, self.monitor, self.item = None, Monitor(), Reading()

    def start(self):
        self.active, self.received = not self.broken, False
        self.starts += 1


class Scene:
    """시간을 0.1초씩 넘기며 카메라 앞의 장면을 바꾼다. sent에는 보낸 신호가 차례로 쌓인다."""

    def __init__(self, folder, link):
        self.window = Window(folder)
        self.guard = self.window.guard = Guard(self.window, link)
        self.now = time.monotonic()
        self.shift = 0  # 컵이 옆으로 옮겨진 거리(픽셀)
        self.others = []  # 함께 보이는 다른 컵들

    def run(self, seconds, cup=True, hands=lambda t: []):
        for i in range(round(seconds * 10)):
            self.now += 0.1
            if self.window.active:
                self.window.received = True
                frame, cups, found = FRAME, CUPS, hands(i / 10)
                if not cup:
                    frame, cups = np.full_like(FRAME, 200), []
                elif self.shift:
                    frame = np.roll(FRAME, self.shift, axis=1)
                    cups = [((l + self.shift, u, r + self.shift, b), score) for (l, u, r, b), score in CUPS]
                self.window.show(self.now, frame, cups + [(box, 0.8) for box in self.others], found)
            self.guard.step(self.now)

    @property
    def watching(self):
        return bool(self.window.monitor.locked)


def fingertip(t):
    """손끝이 잔 입구로 들어왔다 나간다(비전 신호 TIP)."""
    return sample(t, True)[2]


class Sent:
    """서버 대신. 휴대폰이 누른 것은 session에 적고, 보낸 신호를 모은다."""

    session = None
    ready = False
    problem = ""
    picked = (0, 0)

    def __init__(self):
        self.events = []

    def send(self, session, event, path="events"):
        self.events.append({"kind": path, **event})
        if path == "cups":  # 서버는 물어 둔 질문의 번호를 되돌려 준다
            self.picked = event["asked"], 0

    @property
    def kinds(self):
        kinds = [event["kind"] for event in self.events]
        self.events.clear()
        return kinds


@pytest.fixture
def link():
    return Sent()


@pytest.fixture
def scene(tmp_path, link):
    return Scene(tmp_path, link)


# ── 시작과 끝 ─────────────────────────────────────


def test_자리_비움을_누르기_전에는_보지_않는다(scene, link):
    scene.run(2, hands=fingertip)
    assert not scene.watching and link.kinds == []
    assert link.ready  # 카메라가 준비됐다고는 알린다


def test_자리_비움이면_컵을_고정하고_돌아왔어요면_푼다(scene, link):
    link.session = 1
    scene.run(0.2)
    assert scene.watching
    link.session = None
    scene.run(0.1)
    assert not scene.watching


def test_모으던_사진은_감시가_끝나면_버린다(scene, link):
    link.session = 1
    scene.run(1.9, hands=fingertip)  # 1.6초에 손끝이 들어오고 사진 6장은 2.2초에 다 모인다
    assert scene.window.packets.pending is not None
    link.session = None
    scene.run(1)
    assert "hand" not in link.kinds


def test_새_감시로_바뀌면_컵을_다시_고정한다(scene, link):
    link.session = 1
    scene.run(1)
    before = scene.window.monitor.locked
    link.session, scene.shift = 2, 60
    scene.run(1)
    assert scene.watching and scene.window.monitor.locked != before


def test_손으로_지정한_컵은_시작할_때_그대로_쓴다(scene, link):
    scene.window.monitor.fix((390, 230, 570, 480))
    link.session = 1
    scene.run(0.5, cup=False)
    assert scene.window.monitor.locked[2] == "LOCK_MANUAL"


def test_컵을_직접_지정하는_중에는_기다린다(scene, link):
    scene.window.tool = "cup"
    link.session = 1
    scene.run(1)
    assert not scene.watching
    scene.window.tool = None
    scene.run(0.2)
    assert scene.watching


# ── 손동작과 잔 상태 ──────────────────────────────


def test_손동작은_사진_6장과_함께_한_번_보낸다(scene, link):
    link.session = 1
    scene.run(3, hands=fingertip)
    [event] = [event for event in link.events if event["kind"] == "hand"]
    assert "TIP" in event["signals"] and len(event["frames"]) == 6


def test_시작하고_컵을_못_찾으면_한_번_알리고_찾으면_끝낸다(scene, link):
    link.session = 1
    scene.run(2.5, cup=False)
    assert link.kinds == []  # 잠깐 못 찾은 것은 알리지 않는다
    scene.run(5, cup=False)
    assert link.kinds == ["cup_not_found"] and not scene.watching
    scene.run(0.5)
    assert link.kinds == ["cup_back"] and scene.watching


def test_잔이_안_보이다가_다시_보이면_이어서_본다(scene, link):
    link.session = 1
    scene.run(1)
    link.events.clear()
    scene.run(3, cup=False)
    assert link.kinds == ["cup_missing"]
    scene.run(1)
    assert link.kinds == ["cup_back"] and scene.watching
    scene.run(3, hands=fingertip)
    assert link.kinds == ["hand"]


def test_잔이_옮겨지면_알리고_새_자리에서_다시_본다(scene, link):
    link.session = 1
    scene.run(1)
    link.events.clear()
    scene.shift = 190
    scene.run(0.8)
    assert link.kinds == ["cup_moved"]
    scene.run(3)
    assert link.kinds == ["cup_back"]
    assert scene.window.monitor.locked[0][0] == CUPS[0][0][0] + 190
    scene.run(3, hands=lambda t: [hand + (190, 0) for hand in fingertip(t)])
    assert link.kinds == ["hand"]  # 새 자리에서도 손을 본다


def test_들고_움직이는_동안에는_옮겨졌다고_한_번만_알린다(scene, link):
    link.session = 1
    scene.run(1)
    link.events.clear()
    for shift in range(190, 340, 30):  # 0.5초마다 조금씩 더 옮긴다
        scene.shift = shift
        scene.run(0.5)
    assert link.kinds == ["cup_moved"]
    scene.run(2)
    assert link.kinds == ["cup_back"]


def test_옮겨진_잔을_다시_찾지_못하면_안_보인다고_알린다(scene, link):
    link.session = 1
    scene.run(1)
    link.events.clear()
    scene.shift = 190
    scene.run(1.5)
    scene.run(4, cup=False)
    assert link.kinds == ["cup_moved", "cup_missing"]


# ── 컵이 여러 개일 때 ─────────────────────────────


def pick(link, number):
    """휴대폰에서 number번 컵을 고른다. 묻지 않았으면 실패한다."""
    [question] = [event for event in link.events if event["kind"] == "cups"]
    link.events.clear()
    link.picked = question["asked"], number
    return question


def locked_on(scene):
    return scene.window.monitor.locked and scene.window.monitor.locked[0]


def test_컵이_여러_개면_휴대폰에_묻고_고른_컵만_본다(scene, link):
    scene.others = [LEFT, RIGHT]
    scene.run(2)
    assert link.cups == 3 and link.events == []  # 시작하기 전에는 사진을 보내지 않는다
    link.session = 1
    scene.run(10)
    assert not scene.watching
    question = pick(link, 2)  # 고를 때까지 한 번만 묻고, 못 찾았다고 알리지 않는다
    assert len(question["boxes"]) == 3 and not question["again"]
    scene.run(0.3)
    assert link.kinds == ["cup_back"] and locked_on(scene) == CUPS[0][0]
    scene.run(3, hands=fingertip)
    assert link.kinds == ["hand"]


def test_컵_하나를_잠깐_놓쳤다고_남은_컵에_고정하지_않는다(scene, link):
    scene.others = [LEFT]
    scene.run(2)
    link.session = 1
    scene.run(0.2, cup=False)  # 이 화면에는 옆 사람의 잔만 보인다
    assert link.kinds == ["cups"] and not scene.watching


def test_컵_하나를_두_번_잡으면_묻지_않고_바로_본다(scene, link):
    left, top, right, bottom = CUPS[0][0]
    scene.others = [(left + 2, top - 3, right + 1, bottom)]
    scene.run(2)
    link.session = 1
    scene.run(0.3)
    assert link.kinds == ["cup_back"] and locked_on(scene) == CUPS[0][0]


def test_옆에_놓인_컵을_비전이_붓기로_잡지_않는다(monkeypatch):
    passed = []
    monkeypatch.setattr(Dashboard, "show", lambda self, t, frame, cups, hands, objects, timing: passed.append(objects))
    window = LinkedDashboard.__new__(LinkedDashboard)
    window.demo, window.cups = True, Cups()
    for i in range(80):
        window.show(i / 10, FRAME, [*CUPS, (RIGHT, 0.8)], [], [(RIGHT, 0.8)])
    assert passed[0] and not passed[-1]


def test_내_잔이_없어지면_남은_옆_사람의_잔에_고정하지_않는다(scene, link):
    scene.others = [LEFT]
    link.session = 1
    scene.run(1)
    pick(link, 2)
    scene.run(1)
    link.events.clear()
    scene.run(6, cup=False)
    assert not scene.watching
    question = link.events[-1]
    assert link.kinds == ["cup_moved", "cups"] and question["again"] and len(question["boxes"]) == 1


def test_여러_컵_사이에서_옮겨진_내_잔은_다시_고르면_이어서_본다(scene, link):
    scene.others = [LEFT]
    link.session = 1
    scene.run(1)
    pick(link, 2)
    scene.run(1)
    link.events.clear()
    scene.shift = 190
    scene.run(3)
    assert link.events[0]["kind"] == "cup_moved"
    assert pick(link, 2)["again"]
    scene.run(0.3)
    assert link.kinds == ["cup_back"] and locked_on(scene)[0] == CUPS[0][0][0] + 190


def test_옆에_있던_컵을_치운_뒤에는_옮겨져도_묻지_않는다(scene, link):
    link.session = 1
    scene.run(1)
    scene.others = [LEFT]
    scene.run(2)
    scene.others = []
    scene.run(2)
    link.events.clear()
    scene.shift = 190
    scene.run(4)
    assert link.kinds == ["cup_moved", "cup_back"] and scene.watching


def test_고른_컵을_그사이_치웠으면_다시_묻는다(scene, link):
    scene.others = [LEFT, RIGHT]
    link.session = 1
    scene.run(1)
    pick(link, 3)
    scene.others = [LEFT]
    scene.run(5)
    assert not scene.watching
    assert len(pick(link, 1)["boxes"]) == 2


def test_새_컵이_놓이면_사진을_바꿔_묻는다(scene, link):
    scene.others = [LEFT]
    link.session = 1
    scene.run(5)
    assert link.kinds == ["cups"]
    scene.others = [LEFT, RIGHT]
    scene.run(5)
    assert len(pick(link, 3)["boxes"]) == 3


def test_서버가_물어본_것을_잊었으면_다시_묻는다(scene, link):
    scene.others = [LEFT]
    link.session = 1
    scene.run(1)
    scene.run(5)
    assert link.kinds == ["cups"]
    link.picked = (0, 0)  # 서버를 껐다 켰다
    scene.run(1)
    assert link.kinds == ["cups"]


def test_고르다가_감시가_끝나면_다음_감시로_넘어가지_않는다(scene, link):
    scene.others = [LEFT]
    link.session = 1
    scene.run(1)
    pick(link, 1)
    scene.run(0.1)
    link.session, scene.others = None, []
    scene.run(3)
    link.session = 2
    scene.run(0.3)
    assert locked_on(scene) == CUPS[0][0]


def test_카메라가_돌아오면_다시_묻지_않고_같은_자리의_잔을_본다(scene, link):
    scene.others = [LEFT, RIGHT]
    link.session = 1
    scene.run(1)
    pick(link, 2)
    scene.run(1)
    link.events.clear()
    scene.window.unlock()
    scene.window.active = False
    scene.run(2)
    assert link.kinds == ["camera_lost", "cup_back"] and locked_on(scene) == CUPS[0][0]


# ── 카메라가 끊겼을 때 ────────────────────────────


def test_카메라가_끊기면_알리고_다시_연결되면_이어서_본다(scene, link):
    link.session = 1
    scene.run(1)
    link.events.clear()
    scene.window.unlock()  # 비전은 카메라가 끊기면 고정을 풀고 멈춘다
    scene.window.active, scene.window.broken = False, True
    scene.run(9)
    assert link.kinds == ["camera_lost"] and not link.ready
    assert scene.window.starts == 1  # 쉬지 않고 다시 켜지는 않는다
    scene.window.broken = False
    scene.run(2)
    assert link.kinds == ["cup_back"] and scene.watching


def test_카메라가_돌아왔는데_잔이_없으면_안_보인다고_알린다(scene, link):
    link.session = 1
    scene.run(1)
    link.events.clear()
    scene.window.unlock()
    scene.window.active = False
    scene.run(2, cup=False)
    assert link.kinds == ["camera_lost"] and scene.window.active
    scene.run(5, cup=False)
    [event] = link.events
    assert event["kind"] == "cup_missing"
    scene.run(0.5)
    assert link.kinds == ["cup_missing", "cup_back"] and scene.watching


def test_감시_중이_아닐_때_끊긴_카메라는_준비되지_않았다고_한다(scene, link):
    scene.window.active = False
    scene.run(1)
    assert not link.ready and link.kinds == []


# ── 실제 창 ───────────────────────────────────────


def test_실제_창에서_모의_입력으로_시작부터_끝까지(tmp_path, link, monkeypatch):
    monkeypatch.setattr(guard, "RETRY_S", 0.3)
    use_window(tmp_path, link)
    gc.collect()  # 닫은 창은 여기서 치운다. 나중에 다른 스레드가 치우면 Tcl이 프로그램째 멈춘다


def shows_a_hand(image) -> bool:
    """vision/demo.py가 그리는 손의 색이 넓게 보이는지."""
    return (np.abs(image.astype(int) - (142, 190, 236)).max(axis=2) < 12).sum() > 500


def use_window(tmp_path, link):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("창을 띄울 수 없는 환경")
    root.withdraw()
    window = LinkedDashboard(root, link, True, out=tmp_path)

    def wait(check):
        until = time.time() + 10
        while not check():
            assert time.time() < until, "기다려도 끝나지 않았어요"
            root.update()
            time.sleep(0.005)

    def sent(kind):
        return lambda: any(event["kind"] == kind for event in link.events)

    try:
        wait(lambda: link.ready)
        window.toggle()  # 창의 버튼으로는 시작되지 않는다
        assert not window.monitor.locked
        link.session = 1
        wait(sent("hand"))
        event = link.events[-1]
        assert len(event["frames"]) == 6 and event["simulated"]
        photo = cv2.imdecode(np.frombuffer(base64.b64decode(event["frames"][-1]), np.uint8), cv2.IMREAD_COLOR)
        assert shows_a_hand(photo) and not shows_a_hand(window.frame)  # NPU가 볼 사진에만 손을 그려 넣는다
        window.fail("영상 입력이 끊겼습니다.")
        link.events.clear()
        wait(sent("camera_lost"))
        wait(sent("cup_back"))  # 저절로 다시 연결해서 이어 본다
        assert window.monitor.locked
        link.session = None
        wait(lambda: not window.monitor.locked)
    finally:
        window.close()


# ── 휴대폰까지 ────────────────────────────────────


@pytest.fixture
def linked(server, tmp_path, monkeypatch):
    """서버의 실제 코드에 이어 붙인 비전. 휴대폰 → 서버 → 비전 → 서버 → 휴대폰을 모두 지난다."""
    monkeypatch.setattr(config, "CAMERA", "real")

    def call(path, body=None):
        response = server.request("POST" if body else "GET", f"/api/tables/T1/{path}", json=body)
        response.raise_for_status()
        return response.json()

    link = Link(call, every=0.02)
    scene = Scene(tmp_path, link)
    link.start()
    yield scene
    link.stop()


def wait_for(check):
    until = time.time() + 3
    while not (result := check()):
        assert time.time() < until, "기다려도 끝나지 않았어요"
        time.sleep(0.02)
    return result


@pytest.mark.parametrize(
    ("action", "level", "title"),
    [
        ("TIP", "L1", "손끝이 잔 입구에 다가왔어요"),
        ("POUR_LIKE", "L2", "잔에 무언가 넣는 동작이 보였어요"),
        (None, "UNKNOWN", "이 시간에는 잔을 확인하지 못했어요"),  # NPU를 부르지 못할 때
    ],
    ids=["손끝_접근", "붓기", "NPU_실패"],
)
def test_손동작이_휴대폰_알림까지_이어진다(linked, other_phone, monkeypatch, action, level, title):
    if action:
        monkeypatch.setattr(vlm, "read_frames", lambda *photos: Observation(action=action))
    linked.run(0.1)
    wait_for(live.cameras["T1"].on)
    assert other_phone.leave().status_code == 200
    wait_for(lambda: linked.guard.link.session)
    linked.run(3, hands=fingertip)
    [alert] = wait_for(other_phone.alerts)
    assert (alert["level"], alert["title"]) == (level, title)


def test_옮겨지거나_안_보이는_잔도_휴대폰까지_이어진다(linked, other_phone):
    linked.run(0.1)
    wait_for(live.cameras["T1"].on)
    other_phone.leave()
    wait_for(lambda: linked.guard.link.session)
    linked.run(1)
    linked.shift = 190
    linked.run(4)
    linked.run(1, cup=False)
    alerts = wait_for(lambda: len(other_phone.alerts()) == 2 and other_phone.alerts())
    assert [alert["title"] for alert in alerts] == ["잔이 옮겨졌어요", "잔이 제자리에 보이지 않아요"]
    assert alerts[1]["until"] is None
    linked.run(1)
    wait_for(lambda: other_phone.alerts()[1]["until"])


def test_여러_컵_중에_휴대폰에서_고른_잔의_알림만_온다(linked, other_phone, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: Observation(action="COVER"))
    linked.others = [LEFT, RIGHT]
    linked.run(1)
    wait_for(lambda: live.cameras["T1"].cups == 3)
    assert other_phone.leave().json()["cups"]["asked"] == 0
    wait_for(lambda: linked.guard.link.session)
    linked.run(0.3)
    cups = wait_for(lambda: other_phone.state()["cups"]["asked"] and other_phone.state()["cups"])
    assert len(cups["boxes"]) == 3
    assert other_phone.call("GET", f"/api/tables/T1/cups/{cups['asked']}").content.startswith(b"\xff\xd8")
    other_phone.call("POST", f"/api/tables/T1/cups/{cups['asked']}/2")
    wait_for(lambda: linked.guard.link.picked == (cups["asked"], 2))
    linked.run(0.5)
    wait_for(lambda: other_phone.state()["cups"] is None)
    linked.run(3, hands=fingertip)
    [alert] = wait_for(other_phone.alerts)
    assert alert["title"] == "손이 잔 입구를 가렸어요" and len(alert["photos"]) == 6


def test_카메라가_준비되지_않으면_휴대폰에서_시작할_수_없다(linked, other_phone):
    linked.window.active = False
    linked.run(0.1)
    time.sleep(0.1)
    assert other_phone.leave().status_code == 503
