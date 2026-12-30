"""카메라에 보이는 컵들. 여러 개면 손님이 휴대폰에서 고를 수 있게 컵만 보이는 사진을 만든다."""

import base64
from collections import deque

import cv2
import numpy as np

SURE = 0.3  # 컵이라고 확신하는 정도. 비전(vision/detectors.py)이 쓰는 값과 같다
KEEP_S = 1.5  # 최근 이만큼의 화면을 모아서 본다. 컵 하나를 잠깐 놓쳤을 때 남은 컵에 고정하지 않으려는 것이다
OFTEN = 0.3  # 그중 이만큼의 화면에서 같은 자리에 보였으면 거기 컵이 있다고 본다
STAND_S = 5  # 이만큼 같은 자리에 있던 컵은 그냥 놓여 있는 것이다. 손에 가려져도 이만큼은 그렇게 기억한다
GONE_S = 0.4  # 이만큼 안 보인 컵은 치운 것으로 본다. 컵을 옮겼을 때 두 개로 세지 않으려면 KEEP_S * OFTEN보다 짧아야 한다
HIDDEN = (29, 36, 20)  # 컵이 없는 곳을 덮는 색(파랑, 초록, 빨강). 휴대폰 화면의 칸 색과 같다

Box = tuple[int, int, int, int]  # 왼쪽, 위, 오른쪽, 아래


class Cups:
    def __init__(self):
        self.now: list[Box] = []  # 마지막 화면에 보인 컵들의 자리
        self.doubled = False  # 비전이 그 화면에서 컵 하나를 두 번 잡았다
        self.steady: list[Box] = []  # 가만히 놓여 있는 컵들의 자리. 왼쪽부터 차례로
        self._frames: deque[tuple[float, list[Box]]] = deque()
        self._since: list[tuple[Box, float]] = []  # 가만히 놓인 컵마다 그 자리에 놓인 시각
        self._stood: list[tuple[Box, float]] = []  # 오래 놓여 있던 컵마다 마지막으로 보인 시각

    def see(self, t: float, cups) -> None:
        """비전이 한 화면에서 찾은 컵을 적어 둔다. cups는 (자리, 확신하는 정도)의 목록이다."""
        found = [tuple(box) for box, score in cups if score is None or score >= SURE]
        self.now = []
        for box in found:  # 비전은 유리잔 하나를 ‘컵’과 ‘와인잔’ 두 가지로 잡기도 한다. 하나로 센다
            if not any(same(box, other) for other in self.now):
                self.now.append(box)
        self.doubled = len(found) > len(self.now) == 1

        self._frames.append((t, self.now))
        while self._frames[0][0] < t - KEEP_S:
            self._frames.popleft()
        spots: list[dict] = []
        for seen_at, boxes in self._frames:
            for box in boxes:
                spot = next((spot for spot in spots if same(spot["box"], box)), None)
                if spot is None:
                    spots.append(spot := {"times": 0})
                spot.update(box=box, last=seen_at, times=spot["times"] + 1)
        here = [s["box"] for s in spots if s["times"] >= OFTEN * len(self._frames) and s["last"] > t - GONE_S]
        self.steady = sorted(here, key=lambda box: box[0] + box[2])

        self._since = [next((old for old in self._since if same(old[0], box)), (box, t)) for box in self.steady]
        stood = [(box, t) for box, since in self._since if t - since >= STAND_S]
        old = [(box, last) for box, last in self._stood if last > t - STAND_S and not any(same(box, new) for new, _ in stood)]
        self._stood = stood + old

    def moving(self, objects) -> list:
        """비전이 찾은 그릇 가운데 그 자리에 그냥 놓여 있던 컵은 뺀다. objects는 see()의 cups와 같은 모양이다."""
        return [(box, score) for box, score in objects if not any(same(box, stood) for stood, _ in self._stood)]


def same(a: Box, b: Box) -> bool:
    """같은 자리의 컵인지. 겹친 넓이가 둘을 합친 넓이의 절반을 넘으면 그렇다고 본다."""
    width, height = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return False
    both = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1])
    return 3 * width * height > both


def picture(frame: np.ndarray, boxes: list[Box]) -> dict:
    """컵이 있는 곳만 남기고 모두 덮은 사진(base64 JPEG)과, 그 안에서 컵마다의 자리(0~1).

    옆 사람이나 다른 물건이 휴대폰으로 가지 않게 흐리게 하지 않고 아예 덮는다.
    """
    shown = np.full_like(frame, HIDDEN)
    for left, top, right, bottom in boxes:
        shown[top:bottom, left:right] = frame[top:bottom, left:right]
    lefts, tops, rights, bottoms = zip(*boxes)
    edge = max(right - left for left, right in zip(lefts, rights)) // 5  # 컵이 크게 보이게 컵들 둘레만 남긴다
    x, y = max(0, min(lefts) - edge), max(0, min(tops) - edge)
    shown = shown[y : max(bottoms) + edge, x : max(rights) + edge]
    height, width = shown.shape[:2]
    return {
        "picture": base64.b64encode(cv2.imencode(".jpg", shown, [cv2.IMWRITE_JPEG_QUALITY, 85])[1]).decode(),
        "boxes": [((l - x) / width, (t - y) / height, (r - x) / width, (b - y) / height) for l, t, r, b in boxes],
    }
