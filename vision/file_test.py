"""Replay local constant-rate video at source time, without writing any frames."""

import argparse
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from .detectors import Detectors
from .metrics import ROOT, Metrics
from .packet import Packets
from .state import Limits, Monitor

PRESETS = {
    "A": ((345, 150, 1205, 795), (212, 374, 418, 479), 12),
    "B": ((151, 152, 920, 730), (228, 375, 432, 479), 14),
}


def choose(frame, title):
    name = title + " - drag then ENTER, C to cancel"
    try:
        x, y, w, h = cv2.selectROI(name, frame, False, False)
        if min(w, h) < 4:
            raise ValueError("선택 취소 또는 영역이 너무 작습니다.")
        return x, y, x + w, y + h
    finally:
        cv2.destroyAllWindows()


def replay(
    path, box=None, rim=None, start=0, end=None, stride=1, preset=None, root=ROOT
):
    if (
        not Path(path).is_file()
        or start < 0
        or stride < 1
        or (end is not None and end <= start)
    ):
        raise ValueError("파일과 분석 범위를 확인하세요.")
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not np.isfinite(fps) or fps <= 0:
            raise ValueError("영상을 읽을 수 없습니다.")
        ref = start
        if preset:
            (x, y, r, b), box, ref = PRESETS[preset]
            rim = (*box[:3], 399)

        def prepare(im):
            if preset:
                if im.shape[0] < b or im.shape[1] < r:
                    raise ValueError("2차 녹화 화면 크기를 확인하세요.")
                return cv2.resize(im[y:b, x:r], (640, 480))
            scale = min(1, 960 / im.shape[1], 720 / im.shape[0])
            return cv2.resize(im, None, fx=scale, fy=scale) if scale < 1 else im

        cap.set(cv2.CAP_PROP_POS_FRAMES, round(ref * fps))
        ok, image = cap.read()
        if not ok:
            raise ValueError("시작 프레임을 읽을 수 없습니다.")
        frame = prepare(image)
        if box is None:
            box = choose(frame, "1. CUP")
            rim = choose(frame, "2. RIM")
        for l, u, a, d in (box, rim or box):
            if not (0 <= l < a <= frame.shape[1] and 0 <= u < d <= frame.shape[0]):
                raise ValueError("영역이 화면 밖입니다.")
        m = Monitor()
        limits = Limits()
        m.fix(tuple(box), rim)
        if not m.arm(frame, m.step(frame.shape, [], [], ref, limits)[0]):
            raise ValueError("컵 고정 실패")
        model = Detectors()
        try:
            log = Metrics("REPLAY_" + (preset or "FILE"), 512, root)
            packets = Packets(log.folder, log.source)
            i = round(start * fps)
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            try:
                while (end is None or i / fps < end) and cap.grab():
                    j = i
                    i += 1
                    if (j - round(start * fps)) % stride:
                        continue
                    ok, raw = cap.retrieve()
                    if not ok:
                        raise ValueError("프레임 해독 실패")
                    im = prepare(raw)
                    if im.shape != frame.shape:
                        raise ValueError("영상 크기가 바뀌었습니다.")
                    t = j / fps
                    tick = perf_counter()
                    cups, hands = model.infer(im, t, 512, True)
                    item, _ = m.step(
                        im.shape,
                        cups,
                        hands,
                        t,
                        limits,
                        im,
                        model.containers,
                        model.scanned,
                    )
                    item.yolo_ms, item.hand_ms = model.timings
                    packets.update(t, im, item, bool(hands))
                    log.update(
                        item,
                        bool(hands),
                        bool(cups),
                        1000 * (perf_counter() - tick),
                        im.shape,
                        limits,
                        t,
                    )
                    if item.actions:
                        print(round(t, 3), *item.actions, flush=True)
                if not log.frames:
                    raise ValueError("처리한 프레임이 없습니다.")
                log.write(
                    "replay",
                    {
                        "source": log.source,
                        "start": start,
                        "end": end,
                        "stride": stride,
                        "source_fps": fps,
                        "box": box,
                        "rim": rim,
                        "reference_s": ref,
                        "frames": log.frames,
                    },
                )
            finally:
                packets.close()
                log.close()
            print(log.folder, "READY", packets.ready, "INCOMPLETE", packets.incomplete)
            return log.folder
        finally:
            model.close()
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?")
    parser.add_argument("--box", type=int, nargs=4)
    parser.add_argument("--rim", type=int, nargs=4)
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--end", type=float)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--preset", choices=PRESETS)
    opts = parser.parse_args()
    if not opts.path:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        opts.path = filedialog.askopenfilename(title="고정 카메라 영상 선택")
        root.destroy()
    if opts.path:
        replay(**vars(opts))


if __name__ == "__main__":
    main()
