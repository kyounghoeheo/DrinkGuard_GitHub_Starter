"""휴대폰의 감시 상태에 비전을 맞추고, 잔에 생긴 일을 서버에 알린다. 창은 app.py에 있다."""

import time

from .cups import picture, same
from .signals import hand_event

LOST_S = 3  # 컵을 이만큼 찾지 못하면 안 보인다고 알린다
SETTLE_S = 1  # 옮겨진 잔이 이만큼 가만히 있으면 새 자리로 본다. 들고 가는 중에 고정하면 알림이 거듭 온다
RETRY_S = 10  # 끊긴 카메라는 이만큼마다 다시 연결해 본다
ASK_S = 2  # 어느 컵인지 묻는 사진은 이보다 자주 바꾸지 않는다. 손님이 누르려는 순간에 바뀌면 안 된다


class Guard:
    def __init__(self, window, link):
        self.window, self.link = window, link
        self.session = None  # 지금 지켜보는 감시 번호
        self.watched = 0.0  # 마지막으로 잔을 보고 있던 시각
        self.tried = 0.0  # 마지막으로 고정해 본 화면의 시각
        self.lost = ""  # 잔을 보지 못한다고 알린 까닭(신호 이름). 다시 보이면 빈칸
        self.found = False  # 이번 감시에서 잔을 한 번이라도 고정했다
        self.moved = False  # 잔이 옮겨졌고 아직 새 자리에 고정하지 못했다
        self.spot, self.spot_at = None, 0.0  # 옮겨진 잔이 지금 있는 자리와 거기 놓인 시각
        self.several = False  # 다른 컵도 있어서, 보이는 컵이 손님의 잔이라고 할 수 없다
        self.mine = None  # 손님이 고른 잔이나 보고 있던 잔의 자리. 모르면 None
        self.choices = []  # 고르라고 휴대폰에 보낸 컵들의 자리. 묻고 있지 않으면 비어 있다
        self.asked, self.asked_at = 0, 0.0  # 그 질문의 번호와 보낸 시각
        self.retry_at = 0.0  # 카메라를 다시 연결해 볼 시각

    def step(self, now: float) -> None:
        """창이 화면을 그릴 때마다 부른다. now는 time.monotonic()."""
        window = self.window
        cups = window.cups.steady
        self.link.ready = window.active and window.received
        self.link.cups = 1 if window.monitor.manual else len(cups)
        if self.link.session != self.session:  # 시작했거나, 끝났거나, 새 감시로 바뀌었다
            if self.session is not None and (window.monitor.locked or window.monitor.manual):
                window.unlock()
            self.session = self.link.session
            self.lost, self.found, self.moved = "", False, False
            self.several, self.mine, self.choices, self.asked_at = False, None, [], 0.0
            self.watched = now
        if self.session is None:
            return
        if not window.active:
            self._reconnect(now)
        elif window.monitor.locked:
            self._watch(now, cups)
        else:
            self._find(now, cups)

    def packet(self, wire: str) -> None:
        """비전이 의심 동작의 사진 6장을 다 모으면 부른다."""
        event = hand_event(wire, time.time())
        if event:
            self.link.send(self.session, event)

    def _watch(self, now: float, cups: list) -> None:
        self.watched = now
        # 옆에 다른 컵이 있는지 미리 봐 둔다. 내 잔이 없어진 뒤에는 남은 컵이 누구 것인지 가릴 수 없다.
        if not self.moved and (len(cups) > 1 or (cups and same(cups[0], self.mine))):
            self.several = len(cups) > 1
        position = self.window.monitor.position
        if position.status == "MOVE" and not self.moved:
            self.moved, self.lost = True, ""  # 서버는 이 신호를 받으면 안 보이던 시간도 끝낸다
            self.spot = self.mine = None
            self._send("cup_moved", position.start)
        if self.moved:
            # 비전은 새로 고정할 때까지 손을 보지 않는다. 모으던 사진이 있으면 마저 보내고 푼다.
            if self.window.packets.pending is None:
                self.window.unlock()
        elif position.status == "BLIND":
            self._lose("cup_missing", position.start)
        elif self.lost:
            self._found(now)

    def _find(self, now: float, cups: list) -> None:
        window = self.window
        self.several |= len(cups) > 1
        # 새 화면이 나왔을 때만 해 본다. 사람이 창에서 컵을 직접 지정하는 중이면 기다린다.
        if window.last != self.tried and not window.tool:
            self.tried = window.last
            if self.several and not window.monitor.manual:
                self._choose(now, cups)
            else:
                # 컵 하나를 두 번 잡으면 비전은 여러 개인 줄 알고 고정하지 않는다. 그때는 대신 정해 준다.
                doubled = cups[0] if window.cups.doubled and len(cups) == 1 else None
                if self._settled(now, doubled or window.item.box):
                    if window.lock():
                        self.mine, self.moved, self.choices = window.monitor.locked[0], False, []
                        self._found(now)
                        return
                    if doubled:
                        window.choose(doubled)
        if now - self.watched > LOST_S and not self.choices:
            picked = self.mine and (self.moved or not self.found)
            if not picked:  # 손님이 고른 잔이 그사이 없어진 것이면 알리지 않고 다시 묻는다
                self._lose("cup_missing" if self.found else "cup_not_found", self.watched)
            self.mine = None

    def _choose(self, now: float, cups: list) -> None:
        """컵이 여러 개일 때 지켜볼 컵을 정한다. 어느 것이 손님의 잔인지 모르면 휴대폰에 묻는다.

        보던 잔이 옮겨진 뒤에는 컵이 하나만 보여도 묻는다. 내 잔은 없어지고 옆 사람의 잔만 남았을 수 있다.
        """
        asked, number = self.link.picked
        if self.choices and number and asked == self.asked:
            self.mine, self.choices, self.watched = self.choices[number - 1], [], now
        if self.mine:
            for cup in self.window.cups.now:  # 지금 화면에 있어야 한다. 방금 치운 컵을 고르면 빈자리를 지켜보게 된다
                if same(cup, self.mine):
                    self.moved = False
                    self.window.choose(cup)
            return
        new = any(not any(same(cup, choice) for choice in self.choices) for cup in cups)
        forgotten = self.choices and asked != self.asked  # 서버를 껐다 켜면 물어본 것을 잊는다
        if cups and (new or forgotten) and now - self.asked_at >= ASK_S and not self.link.problem:
            self.choices, self.asked, self.asked_at = cups, time.time_ns() // 1_000_000, now
            question = {"asked": self.asked, "again": self.found}
            self.link.send(self.session, question | picture(self.window.frame, cups), "cups")

    def _settled(self, now: float, box) -> bool:
        if not self.moved:
            return True
        if box is None:
            return False
        if self.spot is None or max(abs(a - b) for a, b in zip(box, self.spot)) > 0.1 * (box[2] - box[0]):
            self.spot, self.spot_at = box, now
        return now - self.spot_at >= SETTLE_S

    def _reconnect(self, now: float) -> None:
        self._lose("camera_lost", self.window.last)
        self.watched = now  # 영상이 돌아오면 그때부터 다시 LOST_S 동안 잔을 찾는다
        if now >= self.retry_at:
            self.retry_at = now + RETRY_S
            self.window.start()

    def _lose(self, kind: str, since: float) -> None:
        if self.lost != kind:
            self.lost = kind
            self._send(kind, since)

    def _found(self, now: float) -> None:
        # 고정할 때마다 보낸다. 이 프로그램을 껐다 켰어도 앞서 안 보인다고 알린 것이 끝나게 하려는 것이다.
        self.lost, self.found = "", True
        self._send("cup_back", now)

    def _send(self, kind: str, since: float) -> None:
        self.link.send(self.session, {"kind": kind, "started_at": time.time() - (time.monotonic() - since)})
