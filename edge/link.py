"""비전 창과 서버 사이의 통신. 서버의 답이 늦어도 카메라 화면이 멈추지 않도록 뒤에서 따로 돈다."""

import json
import threading
import time
from queue import Queue
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .config import EDGE_KEY, PORT

# 윈도우에서 localhost는 응답이 2초쯤 늦을 수 있어서 127.0.0.1을 쓴다.
SERVER = f"http://127.0.0.1:{PORT}"
MAX_WAITING = 20  # 서버가 꺼져 있을 때 쌓아 두는 사진 묶음 수


def call(server: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body else None
    headers = {"Content-Type": "application/json", "X-Edge-Key": EDGE_KEY}
    with urlopen(Request(f"{server}/api/tables/T1/{path}", data, headers), timeout=3) as response:
        return json.load(response)


class Link:
    """묻기와 보내기를 따로 돌린다. 사진을 보내다 밀려도 ‘켜져 있다’는 소식은 끊기면 안 되기 때문이다."""

    def __init__(self, call, every: float = 1):
        self.call = call  # call(path, body=None)
        self.every = every
        self.ready = False  # 카메라 영상이 나오고 있는지. guard.py가 알려 준다
        self.cups = 0  # 지금 보이는 컵의 수. guard.py가 알려 준다
        self.session: int | None = None  # 서버가 알려 준 감시 번호. 감시 중이 아니면 None
        self.picked = (0, 0)  # 휴대폰에 물어본 질문의 번호와, 손님이 고른 컵의 번호(1부터. 아직이면 0)
        self.problem = "카메라와 서버를 준비하는 중"  # 창 제목에 보여 줄 말. 잘 되고 있으면 빈칸
        self._waiting = Queue()
        self._stopped = threading.Event()
        self._threads = [threading.Thread(target=work, daemon=True) for work in (self._ask, self._deliver)]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stopped.set()
        self._waiting.put((None, None, ""))  # 신호를 기다리고 있으면 깨운다
        for thread in self._threads:
            thread.join()

    def send(self, session: int, event: dict, path: str = "events") -> None:
        # 잔 상태는 버리지 않는다. ‘다시 보인다’를 잃으면 안 보인다는 알림이 끝나지 않는다.
        if event.get("frames") and self._waiting.qsize() >= MAX_WAITING:
            return
        self._waiting.put((session, event, path))

    def _ask(self) -> None:
        while not self._stopped.wait(self.every):
            # 카메라가 준비되기 전에는 묻지 않는다. 그래야 휴대폰에 ‘카메라가 연결되지 않아 시작할 수 없어요’가 나온다.
            if self.ready or self.session is not None:
                try:
                    state = self.call(f"state?cups={self.cups}")
                    self.picked = state["asked"], state["picked"]
                    self.session = state["session"]
                    self.problem = ""
                except Exception as e:  # 서버가 꺼져도 비전은 하던 일을 계속하고, 켜지면 이어서 한다
                    self.problem = f"서버에 연결하지 못했어요 ({e})"

    def _deliver(self) -> None:
        while not self._stopped.is_set():
            session, event, path = self._waiting.get()
            while event and session == self.session:  # 감시가 끝났으면 남은 사진은 보내지 않고 버린다
                name = event.get("kind", "내 잔 묻기")
                try:
                    self.call(path, event)
                    print(time.strftime("%H:%M:%S"), "보냄", name, *event.get("signals", ()))
                    break
                except HTTPError as e:  # 서버가 받지 않은 신호는 다시 보내도 같다
                    print(time.strftime("%H:%M:%S"), "서버가 받지 않음", name, e)
                    break
                except Exception:
                    if self._stopped.wait(self.every):
                        return
