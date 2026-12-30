"""Offline inference sanity check. No camera, API, or saved images."""

from statistics import median
from time import perf_counter

import numpy as np

from .detectors import Detectors


def check():
    model = Detectors()
    try:
        frame = np.zeros((540, 960, 3), np.uint8)
        for size in (512, 416, 320):
            times = []
            for i in range(13):
                t = perf_counter()
                cups, hands = model.infer(frame, t, size)
                if cups or hands:
                    raise RuntimeError("빈 화면에서 잘못된 검출이 발생했습니다.")
                if i:
                    times.append(1000 * (perf_counter() - t))
            print(f"Blank frame CPU, imgsz={size}, n=12, median={median(times):.1f} ms")
    finally:
        model.close()


if __name__ == "__main__":
    check()
