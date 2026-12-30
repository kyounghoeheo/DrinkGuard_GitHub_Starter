"""비전과 서버를 잇는 프로그램. 휴대폰에서 ‘자리 비움’을 누르면 카메라가 잔을 지켜보기 시작한다.

    서버의 .env에 CAMERA=real을 적고 서버를 켠 다음
    uv run -m edge.app             노트북 카메라로
    uv run -m edge.app --demo      카메라 없이 모의 입력으로
    uv run -m edge.app --server http://192.168.0.10:8000     서버가 다른 컴퓨터일 때 (양쪽 .env에 같은 EDGE_KEY)

vision/의 창을 그대로 이어받아 쓰고, 그 안의 코드는 고치지 않는다.
"""

import argparse
import tkinter as tk
from functools import partial
from time import monotonic

from vision.demo import illustrated, sample
from vision.state import Reading
from vision.ui import Dashboard

from . import config
from .cups import Cups
from .guard import Guard
from .link import SERVER, Link, call


class LinkedDashboard(Dashboard):
    def __init__(self, root, link, *args, **kwargs):
        # 창이 만들어지자마자 tick()이 불리므로 먼저 만든다
        self.guard = Guard(self, link)
        self.cups = Cups()
        self.state = ""
        super().__init__(root, *args, **kwargs)

    def tick(self):
        super().tick()
        self.guard.step(monotonic())
        self.show_state()

    def show(self, t, frame, cups, hands, objects=(), timing=(0.0, None, None)):
        if self.demo or timing[1] is not None:  # 고정한 뒤에는 비전이 컵을 0.2초에 한 번만 찾는다. 찾은 화면만 센다
            self.cups.see(t, cups)
        # 잔 뒤에 놓인 컵이 화면에서 잔 위에 겹쳐 보이면 비전은 거듭 ‘붓기’로 잡는다. 그냥 놓여 있던 컵은 빼고 넘긴다.
        super().show(t, frame, cups, hands, self.cups.moving(objects), timing)

    def show_state(self):
        link = self.guard.link
        doing = "컵이 여러 개라 휴대폰에서 고르기를 기다리는 중" if self.guard.choices else "감시 중"
        state = link.problem or (doing if link.session else "휴대폰의 ‘자리 비움’을 기다리는 중")
        if state != self.state:
            self.state = state
            self.root.title(f"DrinkGuard  |  {state}")
            print(state)

    def toggle(self):
        """창의 ‘자리 비움’ 버튼. 여기서 끄고 켜면 휴대폰과 어긋나므로 안내만 한다."""
        self.note.config(text="시작과 끝은 휴대폰의 ‘자리 비움’과 ‘돌아왔어요’로 합니다.")

    def fail(self, text):
        print(text)  # 저절로 다시 연결하면 창의 안내는 금방 지워지므로 터미널에도 남긴다
        super().fail(text)

    def choose(self, box) -> None:
        """이 컵만 본다. 창에서 M을 누르고 컵 둘레를 끌어 지정한 것과 같다."""
        self.monitor.fix(box)
        self.item = Reading()

    def lock(self) -> bool:
        """컵 위치를 고정하고 보기 시작한다. 컵이 또렷하게 보이지 않으면 False."""
        super().toggle()
        if self.monitor.locked:
            self.packets.sink = self.guard.packet
            if self.demo:
                self._draw_hands(self.packets)
        return bool(self.monitor.locked)

    def _draw_hands(self, packets):
        """모의 입력의 화면에는 손이 없어 NPU가 볼 것이 없다. 비전이 NPU 시연에 쓰는 손 그림을 사진에만 얹는다."""
        update = packets.update

        def with_hands(t, frame, item, hand):
            seconds = t - self.demo_base
            update(t, illustrated(frame, sample(seconds, True)[2], seconds), item, hand)

        packets.update = with_hands


def main():
    parser = argparse.ArgumentParser(description="비전과 서버 연결")
    parser.add_argument("--demo", action="store_true", help="카메라 없이 모의 입력 사용")
    parser.add_argument("--camera", type=int, default=0, choices=range(6))
    parser.add_argument("--size", type=int, default=512, choices=(320, 416, 512, 640))
    parser.add_argument("--server", default=SERVER, help="서버가 다른 컴퓨터일 때의 주소")
    args = parser.parse_args()
    if config.CAMERA != "real":
        raise SystemExit(
            ".env에 CAMERA=real을 적고 서버를 다시 켠 다음 실행해 주세요. .env가 없으면 .env.example을 복사해 만듭니다."
        )

    link = Link(partial(call, args.server.rstrip("/")))
    root = tk.Tk()
    LinkedDashboard(root, link, args.demo, args.camera, args.size)
    link.start()
    root.mainloop()
    link.stop()


if __name__ == "__main__":
    main()
