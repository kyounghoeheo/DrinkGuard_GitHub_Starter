"""Optional online test. Only two public fixtures are fetched, in memory."""

import hashlib
from time import monotonic
from urllib.request import urlopen

import cv2
import numpy as np

from .detectors import Detectors

FILES = [
    (
        "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.22.0/skimage/data/coffee.png",
        "cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7",
        (1, 0),
    ),
    (
        "https://storage.googleapis.com/mediapipe-assets/pointing_up.jpg",
        "ecf8ca2611d08fa25948a4fc10710af9120e88243a54da6356bacea17ff3e36e",
        (0, 1),
    ),
]


def check():
    detector = Detectors()
    try:
        for url, digest, expected in FILES:
            with urlopen(url, timeout=20) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise RuntimeError("Fixture changed")
            frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            cups, hands = detector.infer(frame, monotonic())
            print(url.rsplit("/", 1)[-1], cups, [len(h) for h in hands])
            if (len(cups), len(hands)) != expected or any(len(h) != 21 for h in hands):
                raise RuntimeError("Unexpected detections")
    finally:
        detector.close()


if __name__ == "__main__":
    check()
