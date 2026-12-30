"""비전과 서버 사이의 통신. 서버가 잠깐 꺼져도 비전은 멈추지 않아야 한다."""

import io
import time
from urllib.error import HTTPError

import pytest

from edge.link import MAX_WAITING, Link


class Server:
    """켜고 끌 수 있는 서버 흉내."""

    def __init__(self):
        self.on, self.session, self.received, self.asked, self.refuse = True, None, [], 0, ""
        self.cups, self.picked = "", (0, 0)

    def __call__(self, path, body=None):
        if not self.on:
            raise ConnectionRefusedError("서버가 꺼져 있음")
        if path.startswith("state"):
            self.asked, self.cups = self.asked + 1, path
            asked, picked = self.picked
            return {"watching": self.session is not None, "session": self.session, "asked": asked, "picked": picked}
        if path == "cups":
            self.received.append(body)
            return {"recorded": True}
        if body["kind"] == self.refuse:
            raise HTTPError("", 422, "형식이 틀림", None, io.BytesIO())
        self.received.append(body)
        return {"recorded": True}


@pytest.fixture
def server():
    return Server()


@pytest.fixture
def link(server):
    link = Link(server, every=0.02)
    link.ready = True
    link.start()
    yield link
    link.stop()


def wait_for(check):
    until = time.time() + 3
    while not (result := check()):
        assert time.time() < until, "기다려도 끝나지 않았어요"
        time.sleep(0.01)
    return result


def hand(i):
    return {"kind": "hand", "started_at": i, "frames": ["사진"] * 6}


def test_휴대폰이_누른_것을_알게_된다(server, link):
    wait_for(lambda: server.asked)
    assert link.session is None and link.problem == ""
    server.session = 7
    wait_for(lambda: link.session == 7)
    server.session = None
    wait_for(lambda: link.session is None)


def test_컵의_수를_알리고_손님이_고른_컵을_알게_된다(server, link):
    link.cups, server.session = 3, 1
    wait_for(lambda: server.cups == "state?cups=3" and link.session)
    link.send(1, {"asked": 5, "picture": "사진"}, "cups")
    wait_for(lambda: server.received == [{"asked": 5, "picture": "사진"}])
    server.picked = (5, 2)
    wait_for(lambda: link.picked == (5, 2))


def test_카메라가_준비되기_전에는_서버에_묻지_않는다(server):
    link = Link(server, every=0.01)
    link.start()
    time.sleep(0.1)
    link.stop()
    assert server.asked == 0  # 서버는 묻지 않는 노트북을 꺼진 것으로 보고 ‘자리 비움’을 막는다


def test_서버가_꺼졌다_켜지면_밀린_신호를_차례로_보낸다(server, link):
    server.session = 1
    wait_for(lambda: link.session)
    server.on = False
    wait_for(lambda: link.problem)
    for i in range(3):
        started = time.perf_counter()
        link.send(1, hand(i))
        assert time.perf_counter() - started < 0.1  # 화면은 기다리지 않는다
    time.sleep(0.1)
    assert link.session == 1 and server.received == []  # 꺼져 있는 동안에도 감시는 이어 간다
    server.on = True
    wait_for(lambda: len(server.received) == 3)
    assert [event["started_at"] for event in server.received] == [0, 1, 2]
    wait_for(lambda: not link.problem)


def test_감시가_끝나면_밀린_사진을_버린다(server, link):
    server.session = 1
    wait_for(lambda: link.session)
    server.on = False
    link.send(1, hand(0))
    link.send(1, hand(1))
    server.session, server.on = 2, True  # 끝내고 바로 새로 시작했다
    wait_for(lambda: link.session == 2)
    link.send(2, hand(2))
    wait_for(lambda: server.received)
    time.sleep(0.05)
    assert server.received[-1]["started_at"] == 2


def test_서버가_거절한_신호는_건너뛴다(server, link):
    server.session, server.refuse = 1, "이상한_신호"
    wait_for(lambda: link.session)
    link.send(1, {"kind": "이상한_신호"})
    link.send(1, {"kind": "cup_back"})
    wait_for(lambda: server.received)
    assert server.received == [{"kind": "cup_back"}]


def test_서버가_꺼져_있어도_창을_닫으면_바로_끝난다(server):
    link = Link(server, every=60)
    link.session, server.on = 1, False
    link.start()
    link.send(1, hand(0))
    time.sleep(0.05)
    link.stop()
    assert not any(thread.is_alive() for thread in link._threads)


def test_서버가_오래_꺼져_있어도_사진은_정한_만큼만_담는다(server):
    link = Link(server)
    link.session = 1
    for i in range(MAX_WAITING + 30):
        link.send(1, hand(i))
    link.send(1, {"kind": "cup_back"})  # 잔 상태는 늘 담는다
    assert link._waiting.qsize() == MAX_WAITING + 1
