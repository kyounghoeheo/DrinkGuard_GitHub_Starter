"""Models are initialized once on the inference thread."""

import os
from hashlib import sha256
from time import perf_counter

from .setup_models import FILES, ROOT


class Detectors:
    def __init__(self):
        from pathlib import Path

        model_dir = Path(os.environ.get("DRINKGUARD_MODELS", ROOT))
        for name, (_, digest) in FILES.items():
            path = model_dir / name
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                raise RuntimeError(f"{name} 파일을 확인하고 setup.bat을 실행하세요.")
        os.environ.update(
            YOLO_OFFLINE="true",
            YOLO_AUTOINSTALL="false",
            YOLO_CONFIG_DIR=str(ROOT.parent / "outputs" / "yolo"),
        )
        import mediapipe as mp
        import torch
        from ultralytics import YOLO

        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.mp = mp
        self.model = YOLO(str(model_dir / "yolo26n.pt"))
        self.classes = [
            i for i, n in self.model.names.items() if n in ("cup", "wine glass")
        ]
        if len(self.classes) != 2:
            raise RuntimeError("컵 클래스가 없는 가중치입니다.")
        v = mp.tasks.vision
        self.hands = v.HandLandmarker.create_from_options(
            v.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(
                    model_asset_buffer=(model_dir / "hand_landmarker.task").read_bytes()
                ),
                running_mode=v.RunningMode.VIDEO,
                num_hands=2,
            )
        )
        self.last_ms = -1
        self.last_yolo = -1e9
        self.anchor = None
        self.containers = []
        self.bottle = next(i for i, n in self.model.names.items() if n == "bottle")

    def infer(self, frame, now, size=512, locked=False):
        start = perf_counter()
        self.scanned = not locked or now - self.last_yolo >= 0.19
        self.containers = []
        cups = []
        if self.scanned:
            self.last_yolo = now
            boxes = self.model.predict(
                frame,
                imgsz=size,
                conf=0.24 if locked else (0.16 if size == 512 else 0.30),
                classes=self.classes + [self.bottle] if locked else self.classes,
                device="cpu",
                verbose=False,
                save=False,
            )[0].boxes
            for row in boxes.data.tolist():
                entry = (tuple(map(round, row[:4])), float(row[4]))
                self.containers.append(entry)
                if int(row[5]) in self.classes:
                    cups.append(entry)
            if locked:
                self.anchor = None
            elif size == 512:
                cups = self.continue_cup(cups, now)
                self.containers = cups.copy()
        split = perf_counter()
        hands = self.hand_points(frame, now)
        self.timings = (
            round((split - start) * 1000, 2) if self.scanned else None,
            round((perf_counter() - split) * 1000, 2),
        )
        return cups, hands

    def continue_cup(self, candidates, now):
        # Weak boxes cannot start or extend their own time window.
        strong = [entry for entry in candidates if entry[1] >= 0.30]
        if strong:
            self.anchor = (now, strong[0][0]) if len(strong) == 1 else None
            return strong
        if self.anchor is None or not 0 <= now - self.anchor[0] <= 0.5:
            return []
        x, y, r, b = self.anchor[1]
        w, h = r - x, b - y
        matches = [
            (box, score)
            for box, score in candidates
            if all(
                abs(a - c) < 0.18 * d
                for a, c, d in zip(box, (x, y, r, b), (w, h, w, h))
            )
        ]
        return matches if len(matches) == 1 else []

    def hand_points(self, frame, now):
        import cv2
        import numpy as np

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        im = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        self.last_ms = max(self.last_ms + 1, int(now * 1000))
        result = self.hands.detect_for_video(im, self.last_ms)
        h, w = frame.shape[:2]
        hands = [
            np.array([(round(p.x * w), round(p.y * h)) for p in hand], np.int32)
            for hand in result.hand_landmarks
        ]
        return hands

    def close(self):
        self.hands.close()
