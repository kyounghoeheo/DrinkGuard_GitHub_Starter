"""Only numeric measurements and test metadata leave the live processing loop."""

import csv
import platform
from collections import Counter, deque
from datetime import datetime
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1] / "outputs"
CASES = {
    "손끝 진입": "TIP",
    "집어 놓기": "DROP",
    "붓기 시늉": "POUR",
    "컵 이동": "MOVE",
    "컵 이탈": "BLIND",
    "옆 통과": "CLEAR",
    "순간 가림": "BRIEF",
    "지속 가림": "COVER",
    "컵만": "CUP",
    "손만": "HAND",
}


class Metrics:
    def __init__(self, source, size, root=ROOT):
        self.folder = root / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        try:
            self.folder.mkdir(parents=True)
        except FileExistsError:
            from tempfile import mkdtemp
            self.folder = Path(mkdtemp(prefix=self.folder.name + "_", dir=root))
        self.source, self.size = source, size
        self.case = None
        self.events = Counter()
        self.totals = Counter()
        self.samples = Counter()
        self.phases = {}
        self.last_phase = None
        self.last_state = None
        self.preview = Counter()
        self.frames = self.delay = 0
        self.first = self.last = None
        self.recent = deque()
        self.fps = 0.0
        self.written = -1
        self.last_row = {}
        self.prev_mode = self.stage = None

    def write(self, filename, row):
        path = self.folder / (filename + ".csv")
        new = not path.exists()
        with path.open("a", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(row))
            if new:
                writer.writeheader()
            writer.writerow(row)

    def begin(self, scene, cup, light, mode, limits):
        self.case = {
            "scene": scene,
            "cup": cup,
            "light": light,
            "start_mode": mode,
            "approach": limits.approach,
            "area_pct": limits.area,
            "seconds": limits.seconds,
        }
        self.counts = Counter()
        self.stages = set()
        self.n = self.cups = self.hands = self.visible_hands = 0
        self.modes = set()
        self.trial_start = monotonic()
        self.trial_delay = 0.0

    def update(self, item, hand, cup, latency, shape, limits, now=None):
        now = monotonic() if now is None else now
        if self.first is None:
            self.first = now
        self.last = now
        self.frames += 1
        self.delay += latency
        self.recent.append(now)
        while len(self.recent) > 1 and now - self.recent[0] > 2:
            self.recent.popleft()
        self.fps = (len(self.recent) - 1) / max(0.001, now - self.recent[0])
        timing = {
            "camera_fps": item.capture_fps or None,
            "yolo_ms": item.yolo_ms,
            "hands_ms": item.hand_ms,
            "ui_ms": round(item.ui_ms, 2),
        }
        for name, val in timing.items():
            if val is not None:
                self.samples[name] += 1
                self.totals[name] += val
        phase = "AWAY" if item.mode.startswith("LOCK_") else "PREVIEW"
        if phase == "PREVIEW" and item.mode != "MANUAL":
            self.preview["frames"] += 1
            if item.mode == "HOLD":
                self.preview["held"] += 1
            elif item.score is not None:
                self.preview["strong" if item.score >= 0.30 else "weak"] += 1
            else:
                self.preview["other"] += 1
        sums = self.phases.setdefault(phase, Counter())
        sums["frames"] += 1
        if self.last_phase == phase:
            sums["seconds"] += now - self.phase_tick
            sums["intervals"] += 1
        self.last_phase, self.phase_tick = phase, now
        for name, val in timing.items():
            if val is not None:
                sums[name] += val
                sums[name + "_n"] += 1
        self.events.update(item.actions)
        changed = (
            bool(item.actions)
            or self.stage != item.stage
            or self.last_state != item.state
            or self.prev_mode != item.mode
        )
        if self.last_state != item.state:
            self.events[item.state] += 1
        self.stage = item.stage
        self.last_state, self.prev_mode = item.state, item.mode
        if self.case:
            self.last_cup, self.last_hand = cup, hand
            self.n += 1
            self.counts[item.state] += 1
            self.counts.update(item.actions)
            self.stages.update(item.stage.split("+"))
            self.cups += int(cup)
            self.hands += int(hand)
            self.visible_hands += int(hand and item.state != "UNKNOWN")
            self.modes.add(item.mode)
            self.trial_delay += latency
        if changed or now - self.written >= 1:
            self.written = now
            self.write(
                "events",
                {
                    "t_s": round(now - self.first, 3),
                    "source": self.source,
                    "resolution": f"{shape[1]}x{shape[0]}",
                    "imgsz": self.size,
                    "mode": item.mode,
                    "state": item.state,
                    "actions": "+".join(item.actions),
                    "vessel": item.vessel,
                    "pinch_stage": item.stage,
                    "exposure": item.exposure,
                    "body_change": item.body_change,
                    "confidence": item.score,
                    **timing,
                    "fps": round(self.fps, 2),
                    "delay_ms": round(latency, 1),
                    "cup_detected": int(cup) if item.yolo_ms is not None else "",
                    "hand_detected": int(hand),
                    "gap": item.gap,
                    "covered_pct": round(item.area, 2),
                    "held_s": round(item.elapsed, 3),
                    "approach": limits.approach,
                    "area_pct": limits.area,
                    "seconds": limits.seconds,
                },
            )

    def finish(self, valid=True, position=None):
        if not self.case:
            return
        if not self.n:
            self.last_cup = self.last_hand = False
        target = CASES[self.case["scene"]]
        hit = self.counts["COVER"] > 0
        observed = self.n > self.counts["UNKNOWN"]
        valid = bool(valid and self.n)
        warning = hit or any(
            self.counts[k] for k in ("TIP", "DROP", "POUR", "MOVE", "BLIND")
        )
        if target in ("TIP", "DROP", "POUR", "MOVE", "BLIND"):
            result = "PASS" if self.counts[target] else "MISS"
        elif target == "CLEAR":
            result = (
                "FALSE_ALARM"
                if warning
                else ("PASS" if observed and self.visible_hands else "UNVERIFIED")
            )
        elif target == "COVER":
            result = "PASS" if hit else "MISS"
        elif target == "BRIEF":
            result = "PASS" if self.counts["BRIEF"] and not hit else "MISS"
        else:
            detected = self.last_cup if target == "CUP" else self.last_hand
            result = (
                "CHECK_POSITION"
                if position is None
                else "PASS"
                if detected and position
                else "MISS"
            )
        duration = max(0.0, self.last - self.trial_start) if self.n else 0.0
        self.last_row = dict(
            trial_time=datetime.now().isoformat(timespec="seconds"),
            source=self.source,
            imgsz=self.size,
            **self.case,
            modes="+".join(sorted(self.modes)),
            frames=self.n,
            cup_frames=self.cups,
            hand_frames=self.hands,
            unknown_frames=self.counts["UNKNOWN"],
            warning=int(warning),
            pinch_progress=next(
                (
                    k
                    for k in ("RELEASE", "AT_RIM", "PINCH", "OPEN", "NO_HAND")
                    if k in self.stages
                ),
                "",
            ),
            tip_events=self.counts["TIP"],
            drop_events=self.counts["DROP"],
            move_events=self.counts["MOVE"],
            blind_events=self.counts["BLIND"],
            pour_events=self.counts["POUR"],
            fps=round(self.n / duration, 2) if duration >= 0.1 else 0.0,
            avg_delay_ms=round(self.trial_delay / max(1, self.n), 1),
            result=result if valid else "INVALID",
        )
        self.write("trials", self.last_row)
        self.case = None
        return self.last_row["result"]

    def close(self):
        self.finish(False)
        if self.frames:
            dt = self.last - self.first
            self.write(
                "summary",
                {
                    "source": self.source,
                    "imgsz": self.size,
                    "platform": platform.system(),
                    "python": platform.python_version(),
                    "seconds": round(dt, 2),
                    "frames": self.frames,
                    **{
                        "preview_" + k: self.preview[k]
                        for k in ("frames", "strong", "weak", "held", "other")
                    },
                    "avg_fps": round((self.frames - 1) / max(0.001, dt), 2),
                    "avg_delay_ms": round(self.delay / self.frames, 1),
                    "cover_events": self.events["COVER"],
                    "tip_events": self.events["TIP"],
                    "drop_events": self.events["DROP"],
                    "move_events": self.events["MOVE"],
                    "blind_events": self.events["BLIND"],
                    "pour_events": self.events["POUR"],
                    "yolo_calls_shown": self.samples["yolo_ms"],
                    **{
                        "mean_" + k: round(v / self.samples[k], 2)
                        for k, v in self.totals.items()
                    },
                    "unknown_events": self.events["UNKNOWN"],
                },
            )
            for phase, sums in self.phases.items():
                self.write(
                    "performance",
                    {
                        "source": self.source,
                        "imgsz": self.size,
                        "phase": phase,
                        "frames": sums["frames"],
                        "seconds": round(sums["seconds"], 3),
                        "processed_fps": round(sums["intervals"] / sums["seconds"], 2)
                        if sums["seconds"]
                        else "",
                        "yolo_calls_shown": sums["yolo_ms_n"],
                        **{
                            k: round(sums[k] / sums[k + "_n"], 2)
                            if sums[k + "_n"]
                            else ""
                            for k in ("camera_fps", "yolo_ms", "hands_ms", "ui_ms")
                        },
                    },
                )
            self.frames = 0
