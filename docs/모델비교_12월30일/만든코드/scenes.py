"""지시문을 다듬을 때 쓰지 않은 새 그림 장면 40개. 비전의 실제 규칙으로 신호를 내고 사진 6장을 고른다."""
import base64, json
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from paths import OUT
from vision.demo import sample
from vision.packet import Packets
from vision.state import Limits, Monitor

FPS = 15
BOX = (380, 219, 580, 486)
STYLES = [  # 벽, 탁자, 컵, 컵 테두리, 음료, 살색, 소매 (BGR)
    dict(wall=(196, 205, 212), table=(92, 128, 168), cup=(228, 224, 216), rim=(250, 248, 244), drink=(60, 98, 176), skin=(150, 188, 232), sleeve=(110, 74, 52)),
    dict(wall=(70, 64, 60), table=(48, 62, 88), cup=(170, 150, 120), rim=(214, 200, 176), drink=(40, 44, 92), skin=(120, 160, 210), sleeve=(60, 60, 64)),
    dict(wall=(150, 172, 160), table=(196, 208, 216), cup=(84, 92, 188), rim=(130, 138, 220), drink=(34, 40, 60), skin=(92, 126, 176), sleeve=(190, 190, 194)),
    dict(wall=(46, 42, 52), table=(70, 74, 82), cup=(140, 190, 214), rim=(196, 226, 240), drink=(52, 130, 214), skin=(160, 196, 240), sleeve=(40, 36, 120)),
]


def natural():
    points = [(0, 0), (-41, 35), (-62, 67), (-82, 83), (-92, 95)]
    for dx, tip in [(-42, 170), (-10, 185), (23, 175), (54, 151)]:
        points.extend([(dx, 86), (dx, 115), (dx, 135), (dx, tip)])
    return np.array(points, float)


def pinch(x, y, gap):
    """엄지와 검지 끝을 (x, y)에 모은 손. gap은 두 끝 사이."""
    hand = natural() + (x, y - 195)
    hand[4], hand[8] = (x - gap / 2, y), (x + gap / 2, y)
    hand[3], hand[7] = (x - 33, y - 40), (x + 24, y - 46)
    return hand.astype(np.int32)


def paint(hands, style, rng, pill=None, bottle=None):
    s = style
    out = np.full((540, 960, 3), s["wall"], np.uint8)
    out[330:] = s["table"]
    cv2.ellipse(out, (480, 470), (150, 30), 0, 0, 360, tuple(int(v * 0.7) for v in s["table"]), -1, cv2.LINE_AA)
    body = np.int32([(381, 249), (579, 249), (562, 466), (398, 466)])
    cv2.fillPoly(out, [body], s["cup"], cv2.LINE_AA)
    cv2.ellipse(out, (480, 466), (82, 20), 0, 0, 360, s["cup"], -1, cv2.LINE_AA)
    cv2.ellipse(out, (480, 249), (99, 30), 0, 0, 360, s["rim"], -1, cv2.LINE_AA)
    cv2.ellipse(out, (480, 251), (89, 23), 0, 0, 360, s["drink"], -1, cv2.LINE_AA)
    if bottle is not None:
        outline = np.int32([[302, 116], [393, 116], [424, 147], [458, 147], [458, 176], [424, 176], [393, 207], [302, 207]])
        m = cv2.getRotationMatrix2D((458, 162), -bottle, 1)
        m[1, 2] += 51
        pts = cv2.transform(outline[None], m)[0]
        cv2.fillPoly(out, [pts], (86, 150, 70), cv2.LINE_AA)
        cv2.polylines(out, [pts], True, (190, 225, 180), 3, cv2.LINE_AA)
    if pill is not None:
        cv2.circle(out, tuple(int(v) for v in pill), 9, (240, 240, 250), -1, cv2.LINE_AA)
        cv2.circle(out, tuple(int(v) for v in pill), 9, (90, 90, 110), 1, cv2.LINE_AA)
    dark = tuple(int(v * 0.72) for v in s["skin"])
    for hand in hands:
        wrist = hand[0]
        cv2.line(out, tuple(int(v) for v in wrist + (0, 8)), (int(wrist[0]) - 30, -80), s["sleeve"], 74, cv2.LINE_AA)
        for color, width in [(dark, 27), (s["skin"], 21)]:
            cv2.fillConvexPoly(out, cv2.convexHull(hand[[0, 1, 5, 9, 13, 17]]), color, cv2.LINE_AA)
            for start in (17, 13, 9, 5, 1):
                line = hand[start:start + 4]
                cv2.polylines(out, [line], False, color, width, cv2.LINE_AA)
                cv2.circle(out, tuple(int(v) for v in line[-1]), width // 2, color, -1, cv2.LINE_AA)
            cv2.line(out, tuple(int(v) for v in hand[0]), tuple(int(v) for v in hand[1]), color, width, cv2.LINE_AA)
    noise = rng.normal(0, 4, out.shape)
    return np.clip(cv2.GaussianBlur(out, (3, 3), 0) + noise, 0, 255).astype(np.uint8)


def motion(kind, t, v):
    """시각 t의 (손 목록, 떨어지는 물건, 병 각도). v는 장면마다 다른 값."""
    go, x = v["go"], v["x"]
    if kind in ("넣기", "넣기(물건 보임)"):
        arrive, hold = 0.6 + go, 0.6 + go + 0.35
        opened = hold + v["open"]
        cx = np.interp(t, [0.6, arrive, opened + 0.25, opened + 0.25 + go], [215, x, x, 215])
        gap = np.interp(t, [hold, opened], [12, v["gap"]])
        hands = [pinch(cx, 238, gap)] if 0.3 < t < opened + 0.3 + go else []
        pill = None
        if kind != "넣기" and hands:
            fall = t - (hold + v["open"] * 0.4)
            y = 246 if fall <= 0 else 246 + 900 * fall * fall
            pill = (cx, y) if y < 262 else None
        return hands, pill, None
    if kind == "지나가기(편 손)":
        cx = np.interp(t, [0.6, 0.6 + go * 2], [190, 780])
        hand = natural() + (cx, v["low"] - 170)
        return ([hand.astype(np.int32)] if 0.3 < t < 0.7 + go * 2 else []), None, None
    if kind == "지나가기(쥔 손)":
        cx = np.interp(t, [0.6, 0.6 + go * 2], [190, 780])
        return ([pinch(cx, v["low"], 12)] if 0.3 < t < 0.7 + go * 2 else []), None, None
    if kind == "손끝만 댔다 떼기":
        hand = natural() + (x - 20, -10)
        hand[8] = (x + 5, np.interp(t, [0.8, 0.8 + go, 1.3 + go, 1.3 + 2 * go], [166, 252, 252, 166]))
        return ([hand.astype(np.int32)] if 0.3 < t < 1.8 + 2 * go else []), None, None
    if kind == "입구 가리기":
        cx = np.interp(t, [0.6, 0.6 + go, 2.0 + go, 2.0 + 2 * go], [190, x, x, 190])
        hand = natural() + (cx, 118)
        return ([hand.astype(np.int32)] if 0.3 < t < 2.1 + 2 * go else []), None, None
    if kind == "따르기":
        on = 1.0 < t < 3.0
        return [], None, (float(np.interp(t, [1.0, 1.0 + go, 2.4, 3.0], [5, v["tilt"], v["tilt"], 5])) if on else None)
    raise ValueError(kind)


PLAN = [("넣기", 6), ("넣기(물건 보임)", 6), ("따르기", 4), ("지나가기(편 손)", 8), ("지나가기(쥔 손)", 8),
        ("손끝만 댔다 떼기", 4), ("입구 가리기", 4)]


def build():
    """장면마다 (이름, 종류, 빠르기, 묶음 목록). 묶음은 비전이 신호를 냈을 때 고른 사진 6장."""
    n = 0
    for kind, count in PLAN:
        for i in range(count):
            n += 1
            rng = np.random.default_rng(1230 + n)
            fast = i % 2 == 1
            v = dict(go=0.25 if fast else 0.6, x=480 + int(rng.integers(-22, 10)), open=0.14 if fast else 0.3,
                     gap=int(rng.integers(70, 105)), low=int(rng.integers(238, 262)), tilt=int(rng.integers(40, 62)))
            style, flip = STYLES[int(rng.integers(0, len(STYLES)))], bool(rng.integers(0, 2))
            wires, monitor = [], Monitor()
            clean, cups, _ = sample(0, True)
            assert monitor.arm(clean, monitor.step(clean.shape, cups, [], 0, Limits())[0])
            with TemporaryDirectory() as tmp:
                packets = Packets(Path(tmp), "SIMULATED", sink=wires.append)
                for k in range(1, int(4.2 * FPS)):
                    t = k / FPS
                    hands, pill, bottle = motion(kind, t, v)
                    seen = clean if bottle is None else sample(10, True)[0]
                    reading, _ = monitor.step(clean.shape, cups, hands, t, Limits(), seen)
                    packets.update(t, paint(hands, style, rng, pill, bottle), reading, bool(hands))
                packets.close()
            sets = []
            for wire in wires:
                d = json.loads(wire)
                images = d["images"]
                if flip:
                    images = [encode(cv2.flip(decode(im), 1)) for im in images]
                sets.append(dict(signals=[a for a in d["actions"] if a not in ("MOVE", "BLIND")], offsets=d["offset_ms"], images=images))
            yield dict(name=f"{n:02d}", kind=kind, fast=fast, sets=[s for s in sets if s["signals"]])


def decode(im):
    return cv2.imdecode(np.frombuffer(base64.b64decode(im), np.uint8), cv2.IMREAD_COLOR)


def encode(im):
    return base64.b64encode(cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 85])[1]).decode()


if __name__ == "__main__":
    scenes = list(build())
    json.dump(scenes, open(OUT / "scenes.json", "w"))
    rows = []
    for s in scenes:
        print(s["name"], s["kind"], "빠르게" if s["fast"] else "보통", [(x["signals"], x["offsets"]) for x in s["sets"]])
        for x in s["sets"][:1]:
            rows.append(np.hstack([cv2.resize(decode(im), (230, 170)) for im in x["images"]]))
    for part in range(0, len(rows), 10):
        cv2.imwrite(str(OUT / f"sheet{part // 10}.png"), np.vstack(rows[part:part + 10]))
