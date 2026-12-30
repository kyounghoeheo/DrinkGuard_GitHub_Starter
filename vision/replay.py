"""Offline diagnostic for the specific V1 screen recording. Never saves frames."""

import argparse
from time import perf_counter

import cv2

from .detectors import Detectors
from .state import Limits, Monitor


def run(path):
    v = cv2.VideoCapture(path)
    if (v.get(3), v.get(4), v.get(5)) != (1918, 1018, 30):
        raise ValueError("1차녹화.mp4 전용 화면 좌표입니다.")
    model = Detectors()
    try:
        v.set(1, 1098)
        mon = Monitor()
        mon.fix((267, 242, 452, 445), (267, 242, 429, 282))
        steps = scans = 0
        costs = []
        for i in range(1098, 3356):
            if not v.grab():
                break
            if i % 2:
                continue
            frame = cv2.resize(v.retrieve()[1][150:831, 321:1228], (640, 480))
            t = i / 30
            if not mon.locked:
                item, _ = mon.step(frame.shape, [], [], t, Limits(area=12))
                mon.arm(frame, item)
            start = perf_counter()
            cups, hands = model.infer(frame, t, 416, True)
            item, _ = mon.step(
                frame.shape, cups, hands, t, Limits(area=12), frame, model.containers
            )
            if steps:
                costs.append(perf_counter() - start)
            scans += model.scanned
            steps += 1
            if item.actions:
                print(
                    round(t, 2),
                    item.actions,
                    item.vessel,
                    round(item.area, 1),
                    flush=True,
                )
        print(
            "frames", steps, "scans", scans, "ms/frame", 1000 * sum(costs) / len(costs)
        )
    finally:
        model.close()
        v.release()


def benchmark(path):
    from statistics import mean

    model = Detectors()
    try:
        for j, locked in enumerate((False, True, True, False)):
            v = cv2.VideoCapture(path)
            if not v.isOpened():
                raise ValueError(path)
            try:
                v.set(1, 63 * 30)
                values = []
                scans = 0
                for i in range(90):
                    v.grab()
                    ok, source = v.read()
                    if not ok:
                        raise ValueError("녹화가 너무 짧습니다")
                    frame = cv2.resize(source[150:831, 321:1228], (640, 480))
                    start = perf_counter()
                    model.infer(frame, j * 10 + i / 15, 416, locked)
                    if i >= 6:
                        values.append((perf_counter() - start) * 1000)
                        scans += model.scanned
                print(
                    "locked",
                    locked,
                    "n",
                    len(values),
                    "YOLO",
                    scans,
                    "model ms",
                    round(mean(values), 2),
                )
            finally:
                v.release()
    finally:
        model.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("recording")
    p.add_argument("--benchmark", action="store_true")
    args = p.parse_args()
    (benchmark if args.benchmark else run)(args.recording)
