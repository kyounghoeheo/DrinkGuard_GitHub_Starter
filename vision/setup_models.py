"""Fetch the two official model files and verify them before loading."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "models"
FILES = {
    "hand_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
        "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    ),
    "yolo26n.pt": (
        "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt",
        "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef",
    ),
}


def prepare():
    ROOT.mkdir(exist_ok=True)
    for name, (url, expected) in FILES.items():
        path = ROOT / name
        if path.is_file():
            data = path.read_bytes()
        else:
            with urlopen(url, timeout=60) as response:
                data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f"Checksum mismatch: {path}")
        if not path.exists():
            path.write_bytes(data)
        print(f"OK: {name}")


if __name__ == "__main__":
    prepare()
