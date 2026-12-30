"""Same screen-capture frames, detector-only comparison. No images saved."""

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
model = YOLO(str(repo / "models/yolo26n.pt"))
classes = [i for i, c in model.names.items() if c in ("cup", "wine glass")]
records = []
for clip, path, end, y in [("A", "4차.mp4", 120, 149), ("B", "4차-2.mp4", 105, 145)]:
    v = cv2.VideoCapture(str(repo.parent / path))
    for i in range(end * 30):
        assert v.grab()
        if i % 15:
            continue
        f = cv2.resize(v.retrieve()[1][y : y + 644, 345:1204], (640, 480))
        counts = []
        for size in (416, 512):
            boxes = model.predict(
                f,
                imgsz=size,
                conf=0.30,
                classes=classes,
                device="cpu",
                verbose=False,
                save=False,
            )[0].boxes
            counts.append(len(boxes))
        records.append([clip, i / 30, *counts])
    v.release()
    print(clip, [sum(r[j] == 1 for r in records if r[0] == clip) for j in (2, 3)])
with (out / "4차실측_동일화면.csv").open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["clip", "t_s", "n416", "n512"])
    w.writerows(records)
