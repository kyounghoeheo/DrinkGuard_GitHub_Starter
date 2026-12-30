"""Bounded RAM-only image handoff. Disk log is an allowlisted event header."""

import base64
import itertools
import json
from collections import deque
from uuid import uuid4

import cv2
import numpy as np

TRIGGERS = {
    "TIP": "HAND",
    "DROP": "HAND",
    "COVER": "HAND",
    "POUR": "OBJECT",
    "MOVE": "MOVE",
    "BLIND": "BLIND",
}


def crop(frame, item):
    x, y, r, b = item.box
    l, u, a, d = item.rim
    pad = int((a - l) * 0.55)
    h, w = frame.shape[:2]
    roi = frame[
        max(0, min(y, u) - pad) : min(h, max(b, d)),
        max(0, min(x, l) - pad) : min(w, max(r, a) + pad),
    ]
    if max(roi.shape[:2]) > 384:
        scale = 384 / max(roi.shape[:2])
        return cv2.resize(roi, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return roi.copy()


def refine(shots, pool, trigger):
    # Keep the trigger and time order. Replace a redundant neighbour only
    # with a visually different sample on the same side of the trigger.
    shots = shots.copy()

    def thumb(shot):
        return cv2.resize(
            cv2.cvtColor(shot[1], cv2.COLOR_BGR2GRAY),
            (64, 48),
            interpolation=cv2.INTER_AREA,
        )

    def difference(a, b):
        return float(cv2.absdiff(thumb(a), thumb(b)).mean())

    pivot = next(i for i, s in enumerate(shots) if s[0] == trigger)
    for i in [*range(pivot - 1, -1, -1), *range(pivot + 1, len(shots))]:
        neighbour = shots[i + 1 if i < pivot else i - 1]
        if difference(shots[i], neighbour) >= 1.5:
            continue
        lo = shots[i - 1][0] if i else trigger - 0.66
        hi = shots[i + 1][0] if i + 1 < len(shots) else trigger + 1.51
        options = [
            s
            for s in pool
            if lo < s[0] < hi
            and abs(s[0] - shots[i][0]) <= 0.13
            and difference(s, neighbour) >= 1.5
        ]
        if options:
            shots[i] = min(options, key=lambda s: abs(s[0] - shots[i][0]))
    return shots


def assess(frames):
    # Fixed dimensions make the focus proxy comparable within a camera setup.
    thumbs = [
        cv2.resize(
            cv2.cvtColor(im, cv2.COLOR_BGR2GRAY),
            (128, 96),
            interpolation=cv2.INTER_AREA,
        )
        for im in frames
    ]
    focus = [round(float(cv2.Laplacian(im, cv2.CV_32F).var()), 2) for im in thumbs]
    delta = [
        round(float(cv2.absdiff(a, b).mean()), 2) for a, b in itertools.pairwise(thumbs)
    ]
    white = [round(float(np.mean(im >= 245) * 100), 1) for im in thumbs]
    dark = [round(float(np.mean(im <= 12) * 100), 1) for im in thumbs]
    flags = []
    if min(focus) < 35:
        flags.append("SOFT")
    if max(white) > 50:
        flags.append("BRIGHT")
    if max(dark) > 60:
        flags.append("DARK")
    repeats = sum(d < 1.5 for d in delta)
    if repeats:
        flags.append("SIMILAR")
    return {
        "width": frames[0].shape[1],
        "height": frames[0].shape[0],
        "focus": focus,
        "delta": delta,
        "white_pct": white,
        "dark_pct": dark,
        "near_duplicates": repeats,
        "flags": flags,
    }


def validate_local(wire):
    data = json.loads(wire)
    if len(data["images"]) != 6 or len(set(data["offset_ms"])) != 6:
        raise ValueError("six distinct samples required")
    for encoded in data["images"]:
        buf = base64.b64decode(encoded, validate=True)
        if cv2.imdecode(np.frombuffer(buf, np.uint8), cv2.IMREAD_COLOR) is None:
            raise ValueError("invalid JPEG")


class Packets:
    def __init__(self, folder, source, sink=validate_local, worker=None):
        self.path = folder / "events.jsonl"
        self.session = uuid4().hex
        self.source = source
        self.worker = worker
        if worker:
            worker.record(folder, dict(status="armed", source=source, session_id=self.session))
        self.sink = worker.submit if worker else sink
        self.history = deque(maxlen=32)
        self.ready = 0
        self.incomplete = 0
        self.review = 0
        self.origin = None
        self.pending = None
        self.cover = False
        self.last = None

    def update(self, t, frame, item, hand=False):
        if self.worker:
            self.worker.observe(self.session, "lost" if item.state == "UNKNOWN"
                                else "partial" if item.area else "clear")
        if not item.mode.startswith("LOCK_"):
            self.close()
            return
        if self.last is not None and (t <= self.last or t - self.last > 0.5):
            self.close()
        self.last = t
        if self.origin is None:
            self.origin = t
        while self.history and self.history[0][0] < t - 0.65:
            self.history.popleft()
        cues = list(item.actions)
        if item.state == "COVER" and not self.cover:
            cues.append("COVER")
        self.cover = item.state == "COVER"
        shot = (t, crop(frame, item))
        if self.pending is None and cues:
            before = []
            for target in (0.4, 0.17):
                candidates = [
                    p for p in self.history if not before or p[0] > before[-1][0]
                ]
                if candidates:
                    before.append(min(candidates, key=lambda p: abs(t - target - p[0])))
            self.pending = t
            self.event_id = uuid4().hex
            if self.worker:
                self.worker.start(self.session, self.event_id, cues, self.source, self.path.parent)
            self.pool = deque(self.history, maxlen=96)
            self.frames = before + [shot]
            self.actions = set()
            self.hand = False
            self.view = "clear"
            self.post = 0
        if self.pending is not None:
            self.pool.append(shot)
            self.actions.update(cues)
            self.hand |= hand
            if item.state == "UNKNOWN":
                self.view = "lost"
            elif item.area and self.view == "clear":
                self.view = "partial"
            elapsed = t - self.pending
            if (
                elapsed >= (0.14, 0.32, 0.56)[min(self.post, 2)]
                and len(self.frames) < 6
            ):
                self.frames.append(shot)
                self.post += 1
            if len(self.frames) == 6 or elapsed > 1.5:
                self.finish()
        self.history.append(shot)

    def finish(self):
        if len(self.frames) == 6:
            self.frames = refine(self.frames, self.pool, self.pending)
        self.pool = []
        triggers = {TRIGGERS[k] for k in self.actions}
        if self.hand:
            triggers.add("HAND")
        meta = {
            "schema": "drinkguard.vision.v4",
            "session_id": self.session,
            "event_id": self.event_id,
            "source": self.source,
            "t_s": round(self.pending - self.origin, 3),
            "actions": sorted(self.actions),
            "triggers": sorted(triggers),
            "view": self.view,
            "offset_ms": [round((t - self.pending) * 1000) for t, _ in self.frames],
            "frame_count": len(self.frames),
            "encoding": "image/jpeg",
            "status": "INCOMPLETE",
        }
        if len(self.frames) == 6:
            images = []
            for _, im in self.frames:
                ok, buf = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if not ok:
                    raise ValueError("JPEG 인코딩 실패")
                images.append(base64.b64encode(buf).decode("ascii"))
            meta["quality"] = assess([im for _, im in self.frames])
            self.review += bool(meta["quality"]["flags"])
            meta["status"] = "READY"
            if self.worker:
                self.worker.captured(meta)
            self.sink(json.dumps(dict(meta, images=images)))
            self.ready += 1
        else:
            self.incomplete += 1
            if self.worker:
                self.worker.captured(meta)
                self.worker.finish((self.session, self.event_id), "insufficient_frames")
        self.frames = []
        self.pending = None
        with self.path.open("a", encoding="utf8") as f:
            f.write(json.dumps(meta) + "\n")

    def close(self):
        self.history.clear()
        self.last = None
        self.cover = False
        if self.pending is not None:
            self.finish()
