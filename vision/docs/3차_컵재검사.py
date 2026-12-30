"""Exploratory test on screen pixels, not original frames. No images written."""

from pathlib import Path
import csv, os
import cv2

out = Path(__file__).resolve().parent
repo = out.parents[1]
os.environ.update(
    YOLO_OFFLINE="true",
    YOLO_AUTOINSTALL="false",
    YOLO_CONFIG_DIR=str(repo / "outputs/yolo"),
)
from ultralytics import YOLO
import torch

torch.set_num_threads(4)
m = YOLO(str(repo / "models/yolo26n.pt"))
v = cv2.VideoCapture(str(repo.parent / "3차.mp4"))
with (out / "3차_화면상태.csv").open(encoding="utf-8-sig") as f:
    samples = [
        float(r["video_s"])
        for r in csv.DictReader(f)
        if r["state"] == "UNKNOWN"
        and (127 <= float(r["video_s"]) < 135 or 201 <= float(r["video_s"]) < 206)
    ]
data = []
for t in samples:
    v.set(1, round(t * 30))
    im = cv2.resize(v.read()[1][150:794, 345:1204], (640, 480))
    for size in (320, 416, 512, 640):
        boxes = m.predict(
            im,
            imgsz=size,
            conf=0.1,
            classes=[41, 40],
            device="cpu",
            verbose=False,
            save=False,
        )[0].boxes.data.tolist()
        scores = [
            s
            for l, u, r, d, s, k in boxes
            if 235 < (l + r) / 2 < 300
            and 345 < u < 410
            and d > 450
            and 115 < r - l < 235
        ]
        data.append(
            [
                t,
                size,
                round(max(scores, default=0), 4),
                round(max([b[4] for b in boxes], default=0), 4),
            ]
        )
v.release()
with (out / "3차_컵재검사.csv").open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow("video_s size target_score any_score".split())
    w.writerows(data)
for s in (320, 416, 512, 640):
    a = [r[2] for r in data if r[0] < 135 and r[1] == s]
    b = [r[3] for r in data if r[0] >= 201 and r[1] == s]
    print(
        s,
        len(a),
        len(b),
        [
            (k, sum(x >= k for x in a), sum(x >= k for x in b))
            for k in (0.1, 0.15, 0.2, 0.24, 0.3)
        ],
        max(a),
        max(b),
    )
