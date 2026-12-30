"""Bounded, in-memory jobs. Only the worker thread calls the model."""
from functools import partial
import base64
import json
import cv2
import numpy as np
from collections import OrderedDict
from datetime import datetime, timezone
from queue import Queue, Empty, Full
from threading import RLock, Thread
from time import monotonic

from vision.packet import validate_local
from .client import chat, Failure, MODEL, EXAONE
from .prompt import prompt, VERSION
from .schema import parse
from .history import append


class Worker:
    def __init__(self, infer=None, capacity=4, *, model=MODEL):
        self.model = model
        self.infer = infer if infer is not None else partial(chat, model=model)
        self.face = None
        self.jobs = Queue(capacity)
        self.lock = RLock()
        self.rows = OrderedDict()
        self.pending = {}
        self.save_error = None
        self.session = None
        self.view = "lost"
        self.closed = False
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    def observe(self, session, view):
        with self.lock:
            self.session, self.view = session, view

    def record(self, folder, row):
        if folder is None:
            return
        try:
            append(folder, row)
        except (OSError, UnicodeError):
            self.save_error = "AI 기록 저장 오류 · 파일 잠금과 디스크 공간을 확인하세요."

    def start(self, session, event, actions, source, folder=None):
        key = (session, event)
        with self.lock:
            if key in self.rows or self.closed:
                return
            self.pending[key] = (folder, monotonic())
            self.rows[key] = dict(session_id=session, event_id=event,
                detected_at=datetime.now(timezone.utc).isoformat(), source=source,
                local_actions=sorted(set(actions)), status="pending",
                level=None, message="AI 판독 중", model=self.model, prompt_version=VERSION,
                model_setting="thinking_off" if self.model == EXAONE else "default")
            self.record(folder, self.rows[key])
            if len(self.rows) > 100:
                oldest = next(k for k, v in self.rows.items() if v["status"] != "pending")
                del self.rows[oldest]

    def snapshot(self):
        with self.lock:
            return dict(session_id=self.session, view=self.view,
                        events=list(self.rows.values()))

    def captured(self, meta):
        key = meta["session_id"], meta["event_id"]
        with self.lock:
            if key in self.pending:
                self.rows[key] = dict(self.rows[key], local_actions=meta["actions"],
                    frame_count=meta["frame_count"], offset_ms=meta["offset_ms"],
                    quality_flags=meta.get("quality", {}).get("flags", []),
                    view_at_capture=meta["view"])

    def finish(self, key, error=None, **fields):
        with self.lock:
            row = self.rows.get(key)
            if row and row["status"] == "pending":
                if error:
                    fields.update(error=error, message="AI 판독 실패 · 직접 확인 필요", level=None)
                folder, started = self.pending.pop(key)
                self.rows[key] = dict(row, status="failed" if error else "done",
                    finished_at=datetime.now(timezone.utc).isoformat(),
                    total_ms=round(1000 * (monotonic() - started)), **fields)
                self.record(folder, self.rows[key])

    def submit(self, wire):
        data = json.loads(wire)
        key = data["session_id"], data["event_id"]
        with self.lock:
            if self.closed:
                return
            try:
                self.jobs.put_nowait((key, wire, monotonic()))
            except Full:
                self.finish(key, "queue_full")

    def run(self):
        while True:
            job = self.jobs.get()
            try:
                if job is None:
                    return
                self.process(*job)
            finally:
                job = None
                self.jobs.task_done()

    def process(self, key, wire, start):
        timing = {}
        try:
            validate_local(wire)
            data = json.loads(wire)
            offsets = data["offset_ms"]
            if len(offsets) != 6 or offsets != sorted(offsets):
                raise Failure("invalid_order")
            if data["source"] != "SIMULATED":
                if self.face is None:
                    self.face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
                if self.face.empty():
                    raise Failure("privacy_filter")
                for encoded in data["images"]:
                    buf = np.frombuffer(base64.b64decode(encoded), np.uint8)
                    grey = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
                    if len(self.face.detectMultiScale(grey, 1.1, 5)):
                        raise Failure("face_detected")
            if self.closed:
                return
            api_start = monotonic()
            try:
                answer = self.infer(prompt(offsets), data["images"])
            finally:
                timing["api_ms"] = round(1000 * (monotonic() - api_start))
            result = parse(answer)
            self.finish(key, **result, **timing, latency_ms=round(1000*(monotonic()-start)))
        except Failure as exc:
            self.finish(key, str(exc), **timing)
        except Exception:
            self.finish(key, "processing_error", **timing)

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            for key in self.rows:
                self.finish(key, "stopped")
            while True:
                try:
                    self.jobs.get_nowait()
                    self.jobs.task_done()
                except Empty:
                    break
            self.jobs.put_nowait(None)

