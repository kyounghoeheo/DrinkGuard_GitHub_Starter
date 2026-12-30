"""비전(vision/actions.py)을 그대로 불러, 몇 cm 위에서 놓는 동작까지 신호가 나오는지 본다. 손과 잔은 숫자로 만든 모형이다."""
from math import cos, radians, sin

import numpy as np

import paths  # noqa: F401  저장소의 코드를 찾는다
from vision.actions import Actions
PX = 10.0                                   # 1cm = 10픽셀
def hand(x, y, gap, palm=8.0):
    """손가락이 아래를 향한 손. (x, y)는 엄지와 검지 끝의 가운데(cm, 화면 좌표), gap은 두 끝 사이(cm)."""
    p = np.zeros((21, 2)); up = lambda dx, dy: (x + dx, y - dy)
    p[0] = up(0, 17)
    for i, (k, dx) in enumerate(zip((5, 9, 13, 17), (-palm/2, -palm/6, palm/6, palm/2))):
        p[k] = up(dx, 9); p[k+1] = up(dx * .9, 6); p[k+2] = up(dx * .85, 4.5); p[k+3] = up(dx * .8, 3.2)   # 나머지 손가락은 조금 접힌다
    p[1], p[2], p[3], p[4] = up(-3, 14), up(-4, 9), up(-2.5, 4), up(-gap/2, 0)
    p[6], p[7], p[8] = up(-1.5, 6), up(1, 3), up(gap/2, 0)
    return p * PX
def run(height, angle, mouth=8.0, spread=True, fps=20, dip=0.0):
    """height: 입구보다 몇 cm 위에서 놓나. angle: 카메라가 내려다보는 각도(0 옆, 90 위). spread: 손가락을 벌리나."""
    rx, ry = mouth/2, max(.4, mouth/2 * sin(radians(angle))); cx, cy = 60.0, 60.0
    rim = tuple(int(v * PX) for v in (cx - rx, cy - ry, cx + rx, cy + ry)); a, found, t = Actions(), set(), 0.0
    lift = height * cos(radians(angle))
    path = [(cx + 22 * (1 - s), lift + 3 * (1 - s), 1.2) for s in np.linspace(0, 1, int(.8 * fps))]            # 옆에서 들어온다
    path += [(cx, lift, 1.2)] * int(.2 * fps)
    path += [(cx, lift, 1.2 + (4.0 * s if spread else 0)) for s in np.linspace(0, 1, int(.25 * fps))]           # 손끝을 벌려 놓는다
    path += [(cx + 22 * s, lift + 3 * s, 5.2 if spread else 1.2) for s in np.linspace(0, 1, int(.8 * fps))]    # 빠져나간다
    for x, h, g in path:
        found |= set(a.update([hand(x, cy - h, g)], rim, t)); t += 1 / fps
    return "+".join(sorted(found)) or "없음"
if __name__ == "__main__":
    print("입구 지름 8cm, 손바닥 폭 8cm")
    for spread in (True, False):
        print("\n손끝을 벌려 놓는다" if spread else "\n손끝을 벌리지 않는다")
        print("높이(cm)", *[f"{a:>3}도" for a in (10, 20, 30, 45, 60, 75, 90)], sep="\t")
        for h in (-2, -1, 0, 1, 2, 3, 4, 5, 7, 10, 15, 20):
            print(h, *[run(h, a, spread=spread) for a in (10, 20, 30, 45, 60, 75, 90)], sep="\t")
