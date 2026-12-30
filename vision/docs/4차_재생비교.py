"""Paired local replay. Uses no camera and stores numeric results only."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import cv2
import numpy as np

out = Path(__file__).resolve().parent
repo = out.parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--v3", type=Path, help="Unpacked original V3 folder")
parser.add_argument("--size", type=int)
args = parser.parse_args()
size = args.size or (416 if args.v3 else 512)
version = "v3" if args.v3 else "v4"
sys.path.insert(0, str((args.v3 or repo).resolve()))
os.environ["DRINKGUARD_MODELS"] = str(repo / "models")
from vision.detectors import Detectors
from vision.packet import Packets
from vision.state import Limits, Monitor, Reading


def run():
    v = cv2.VideoCapture(str(repo.parent / "3차.mp4"))
    assert v.get(7) == 6202 and v.get(5) == 30
    model = Detectors()
    rows = []
    try:
        with TemporaryDirectory() as tmp:
            pk = Packets(Path(tmp), "REPLAY_V3")
            for begin, end, phase in [
                (0, 260, "front"),
                (430, 560, "mug"),
                (750, 850, "logo"),
                (1270, 1350, "stable"),
                (1355, 2065, "away"),
            ]:
                m = Monitor()
                v.set(1, begin * 3)
                for j in range(begin, end):
                    ok, raw = v.read()
                    assert ok
                    v.grab()
                    v.grab()
                    frame = cv2.resize(raw[150:794, 345:1204], (640, 480))
                    t = j / 10
                    if phase == "away" and j == begin:
                        assert m.arm(
                            frame,
                            Reading(
                                "CLEAR",
                                "MANUAL",
                                (190, 378, 358, 480),
                                (190, 378, 358, 400),
                            ),
                        )
                    cups, hands = model.infer(frame, t, size, bool(m.locked))
                    z, _ = m.step(
                        frame.shape,
                        cups,
                        hands,
                        t,
                        Limits(),
                        frame,
                        model.containers,
                        model.scanned,
                    )
                    if m.locked:
                        pk.update(t, frame, z, bool(hands))
                    gap = min(
                        (
                            np.linalg.norm(h[4] - h[8])
                            / max(
                                12,
                                np.linalg.norm(h[5] - h[17]),
                                0.7 * np.linalg.norm(h[0] - h[9]),
                            )
                            for h in hands
                        ),
                        default=-1,
                    )
                    rows.append(
                        [
                            t,
                            "extended" if t >= 185.7 else phase,
                            len(cups) if model.scanned else "",
                            z.mode,
                            z.state,
                            z.stage,
                            z.vessel,
                            "+".join(z.actions),
                            round(float(gap), 3),
                            *model.timings,
                            round(z.area, 1),
                            z.score,
                        ]
                    )
            pk.close()
            events = [json.loads(l) for l in pk.path.read_text().splitlines()]
            for p in events:
                print(
                    round(p["t_s"] + 135.5, 2),
                    p["actions"],
                    p["status"],
                    p.get("quality", {}).get("near_duplicates", ""),
                )
            with (out / f"4차_{version}_{size}_packets.csv").open(
                "w", encoding="utf-8-sig", newline=""
            ) as f:
                w = csv.writer(f)
                w.writerow(["video_s", "actions", "status", "offset_ms", "quality"])
                for p in events:
                    w.writerow(
                        [
                            round(p["t_s"] + 135.5, 3),
                            "+".join(p["actions"]),
                            p["status"],
                            str(p["offset_ms"]),
                            json.dumps(p.get("quality", {})),
                        ]
                    )
    finally:
        v.release()
        model.close()
    with (out / f"4차_{version}_{size}.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        w = csv.writer(f)
        w.writerow(
            [
                "video_s",
                "phase",
                "cup_count",
                "mode",
                "state",
                "stage",
                "vessel",
                "actions",
                "gap",
                "yolo_ms",
                "hand_ms",
                "covered_pct",
                "confidence",
            ]
        )
        w.writerows(rows)
    for phase in dict.fromkeys(r[1] for r in rows):
        a = [r for r in rows if r[1] == phase]
        print(
            phase,
            len(a),
            "single",
            sum(r[2] == 1 for r in a),
            "unknown",
            sum(r[4] == "UNKNOWN" for r in a),
            "hold",
            sum(r[3] == "HOLD" for r in a),
            "median_yolo",
            median(r[9] for r in a if r[9] is not None),
        )


if __name__ == "__main__":
    run()
