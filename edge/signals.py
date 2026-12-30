"""비전이 모은 사진 묶음을 서버가 받는 신호로 바꾼다."""

import json

# 잔이 옮겨지거나 안 보이는 것은 손동작이 아니다. 묶음을 기다리지 않고 guard.py가 바로 알린다.
CUP = ("MOVE", "BLIND")


def hand_event(wire: str, now: float) -> dict | None:
    """wire는 vision/packet.py가 사진 6장을 다 모으면 넘겨주는 JSON. 손동작이 없는 묶음이면 None."""
    packet = json.loads(wire)
    signals = [name for name in packet["actions"] if name not in CUP]
    if not signals:
        return None
    return {
        "kind": "hand",
        # offset_ms는 동작이 시작된 때부터 잰 시간이다. 마지막 사진은 방금 찍혔으니 거꾸로 세면 시작한 시각이 된다.
        "started_at": now - packet["offset_ms"][-1] / 1000,
        "frames": packet["images"],
        "offsets_ms": packet["offset_ms"],
        "simulated": packet["source"] == "SIMULATED",
        "signals": signals,
    }
