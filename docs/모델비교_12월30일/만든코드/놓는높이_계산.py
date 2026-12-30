"""입구 타원을 비전이 저절로 잡은 대로(컵 상자의 위 23%) 둘 때와, R로 실제 입구에 맞췄을 때를 견준다."""
from math import cos, radians, sin

import numpy as np

import paths  # noqa: F401  저장소의 코드를 찾는다
from vision.actions import Actions
from vision.geometry import rim_box
import 놓는높이_손모형 as H
PX = H.PX
def run(h, angle, auto, mouth=8.0, tall=10.0, base=6.0, side=1, fps=20, spread=True, slow=1.0):
    s, c = sin(radians(angle)), cos(radians(angle)); cx, cy, rx = 60.0, 60.0, mouth / 2     # (cx, cy)는 실제 입구의 가운데
    box = tuple(int(round(v * PX)) for v in (cx - rx, cy - rx * s, cx + rx, cy + tall * c + base / 2 * s))
    true = tuple(int(round(v * PX)) for v in (cx - rx, cy - max(.4, rx * s), cx + rx, cy + max(.4, rx * s)))
    a, found, t = Actions(), set(), 0.0; lift = h * c
    n = lambda sec: max(2, int(sec * slow * fps))
    path = [(cx + side * 22 * (1 - k), lift + 3 * (1 - k), 1.2) for k in np.linspace(0, 1, n(.8))] + [(cx, lift, 1.2)] * n(.2)
    path += [(cx, lift, 1.2 + (4 * k if spread else 0)) for k in np.linspace(0, 1, n(.25))]
    path += [(cx + side * 22 * k, lift + 3 * k, 5.2 if spread else 1.2) for k in np.linspace(0, 1, n(.8))]
    for x, y, g in path: found |= set(a.update([H.hand(x, cy - y, g)], rim_box(box) if auto else true, t)); t += 1 / fps
    return found
def highest(angle, auto, **kw):
    """0cm부터 0.5cm씩 올리며, 끊기지 않고 신호가 나온 가장 높은 곳"""
    top = {}
    for name in ("DROP", "TIP", "ANY"):
        best = None
        for h in np.arange(0, 30.1, .5):
            f = run(h, angle, auto, **kw)
            if (name in f) if name != "ANY" else bool(f): best = h
            else: break
        top[name] = best
    return top
if __name__ == "__main__":
    print("신호가 끊기지 않고 나온 가장 높은 곳(입구 위 cm). 입구 지름 7, 8, 9cm, 손이 들어오는 방향 둘, 빠르기 둘로 계산한 값의 범위다.")
    print("손과 잔은 숫자로 만든 모형이고, 실제 카메라로 잰 것이 아니다. '없음'이 범위에 있으면 조건에 따라 신호가 아예 없었다는 뜻이다.")
    for spread in (True, False):
        for auto in (True, False):
            print("\n", "손끝을 벌려 놓음" if spread else "손끝을 벌리지 않음", "| 입구 타원:", "저절로 잡은 것" if auto else "R로 실제 입구에 맞춤")
            for a in (10, 20, 30, 40, 45, 50, 60, 70, 80, 90):
                got = [highest(a, auto, spread=spread, mouth=m, base=m * .75, side=sd, slow=sl) for m in (7.0, 8.0, 9.0) for sd in (1, -1) for sl in (1.0, .6)]
                show = lambda k: (lambda v: "없음" if all(x is None for x in v) else ("없음" if None in v else f"{min(v):g}") + f"~{max(x for x in v if x is not None):g}")([g[k] for g in got])
                print(f"{a}도", "DROP", show("DROP"), "| TIP", show("TIP"), "| 아무 신호", show("ANY"), sep="  ")
