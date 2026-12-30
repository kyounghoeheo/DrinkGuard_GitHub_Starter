"""Only the latest frame crosses each thread boundary."""

import os
import threading
from collections import deque
from queue import Empty, Queue
from time import monotonic

import cv2


def open_camera(index):
    backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF] if os.name == "nt" else [cv2.CAP_ANY]
    # Prefer a 4:3 stream for the tabletop. Retry without codec negotiation.
    for fast in (True, False):
        for backend in backends:
            cap = cv2.VideoCapture(index, backend)
            if cap.isOpened():
                if fast:
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640 if fast else 960)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480 if fast else 540)
                cap.set(cv2.CAP_PROP_FPS, 30)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, frame = cap.read()
                if ok and frame is not None:
                    return cap, frame
            cap.release()
    raise RuntimeError(
        "카메라를 열 수 없습니다. 장치 번호, Windows 카메라 권한과 다른 앱의 사용 여부를 확인하세요."
    )


def latest(q, value):
    try:
        q.get_nowait()
    except Empty:
        pass
    q.put_nowait(value)


class Exposure:
    """Optional DirectShow exposure limit. Restore the device on exit."""

    def __init__(self, cap):
        self.cap = cap
        self.saved = None

    def limit(self):
        cap = self.cap
        if cap.getBackendName() != "DSHOW":
            return "미지원"
        auto = cap.get(cv2.CAP_PROP_AUTO_EXPOSURE)
        value = cap.get(cv2.CAP_PROP_EXPOSURE)
        if auto not in (0, 1) or not -13 <= value <= -1:
            return "미지원"
        self.saved = (auto, value)
        if (
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0)
            and cap.set(cv2.CAP_PROP_EXPOSURE, min(-5, value))
            and cap.get(cv2.CAP_PROP_AUTO_EXPOSURE) == 0
            and -13 <= cap.get(cv2.CAP_PROP_EXPOSURE) <= -5
        ):
            return "짧은 노출"
        self.restore()
        return "미지원"

    def restore(self):
        if self.saved:
            auto, value = self.saved
            self.cap.set(cv2.CAP_PROP_EXPOSURE, value)
            self.cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, auto)
            self.saved = None


class Stream:
    def __init__(self, index, size, fast=False):
        self.fast = fast
        self.exposure = "기본"
        self.index, self.size = index, size
        self.frames, self.results = Queue(1), Queue(1)
        self.stop = threading.Event()
        self.locked = threading.Event()
        self.error = ""
        self.status = "모델을 준비하고 있습니다"
        self.worker = threading.Thread(target=self.run, daemon=True)
        self.worker.start()

    def capture(self):
        cap = exposure = None
        try:
            cap, frame = open_camera(self.index)
            exposure = Exposure(cap)
            if self.fast:
                self.exposure = exposure.limit()
            ticks = deque(maxlen=30)
            while not self.stop.is_set():
                now = monotonic()
                ticks.append(now)
                fps = (len(ticks) - 1) / max(0.001, ticks[-1] - ticks[0])
                latest(self.frames, (now, frame, fps))
                ok, frame = cap.read()
                if not ok or frame is None:
                    raise RuntimeError(
                        "영상 입력이 끊겼습니다. 카메라를 다시 연결하세요."
                    )
        except Exception as e:  # noqa: BLE001 - forward native failures to the UI
            self.error = str(e)
            self.stop.set()
        finally:
            if cap is not None:
                try:
                    if exposure:
                        exposure.restore()
                finally:
                    cap.release()

    def run(self):
        model = reader = None
        try:
            from .detectors import Detectors

            model = Detectors()
            if self.stop.is_set():
                return
            self.status = "카메라 연결 중"
            reader = threading.Thread(target=self.capture, daemon=True)
            reader.start()
            while not self.stop.is_set():
                try:
                    t, frame, fps = self.frames.get(timeout=0.25)
                except Empty:
                    continue
                cups, hands = model.infer(frame, t, self.size, self.locked.is_set())
                latest(
                    self.results,
                    (t, frame, cups, hands, model.containers, (fps, *model.timings)),
                )
        except Exception as e:  # noqa: BLE001 - forward native failures to the UI
            self.error = f"{type(e).__name__}  {e}"
            self.stop.set()
        finally:
            self.stop.set()
            if reader:
                reader.join(timeout=1)
            if model:
                model.close()

    def close(self):
        self.stop.set()
        self.worker.join(timeout=1.5)
