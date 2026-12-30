"""비전의 사진 묶음을 서버 신호로 바꾸기. 비전이 넘겨준 예시 7건으로 확인한다."""

import json

import pytest

from edge.signals import hand_event
from server import config
from server.models import EventIn
from vision.demo import sample
from vision.packet import Packets
from vision.state import Reading

CASES = json.loads((config.ROOT / "vision" / "handoff" / "cases.json").read_text(encoding="utf-8-sig"))


def packets(folder, cues, samples):
    """비전의 묶는 코드에 그림 화면을 0.1초마다 넣고, 넘겨받은 묶음을 돌려준다."""
    received = []
    packets = Packets(folder, "SIMULATED", sink=received.append)
    for i in range(samples):
        frame, cups, _ = sample(i / 10, True)
        item = Reading("CLEAR", "LOCK_MANUAL", cups[0][0], (380, 219, 580, 280))
        if i == 5:
            item.actions = tuple(cue for cue in cues if cue != "COVER")
            item.state = "COVER" if "COVER" in cues else "CLEAR"
        packets.update(i / 10, frame, item)
    packets.close()
    return received


@pytest.mark.parametrize("case", CASES, ids=[f"{case['id']}-{case['cue']}" for case in CASES])
def test_예시_7건(tmp_path, case):
    events = [hand_event(wire, 1000.0) for wire in packets(tmp_path, [case["cue"]], case["samples"])]
    if case["header"]["status"] == "INCOMPLETE":
        assert events == []  # 사진이 모자란 묶음은 비전이 넘겨주지 않는다
    elif case["cue"] in ("MOVE", "BLIND"):
        assert events == [None]  # 잔 상태는 손동작이 아니다. guard.py가 따로 알린다
    else:
        [event] = events
        assert (event["kind"], event["signals"], len(event["frames"])) == ("hand", [case["cue"]], 6)


@pytest.mark.parametrize(
    ("cues", "signals"),
    [(["TIP", "DROP"], ["DROP", "TIP"]), (["TIP", "COVER"], ["COVER", "TIP"]), (["TIP", "MOVE"], ["TIP"])],
)
def test_섞인_묶음은_손_신호_한_번으로_보낸다(tmp_path, cues, signals):
    [wire] = packets(tmp_path, cues, 20)
    assert hand_event(wire, 1000.0)["signals"] == signals


def test_시작_시각은_동작이_처음_잡힌_때다(tmp_path):
    [wire] = packets(tmp_path, ["TIP"], 20)
    assert json.loads(wire)["offset_ms"][-1] == 600  # 마지막 사진은 0.6초 뒤에 찍혔다
    assert hand_event(wire, 1000.0)["started_at"] == pytest.approx(999.4)


def test_서버가_받는_형식과_같다(tmp_path):
    [wire] = packets(tmp_path, ["DROP"], 20)
    event = EventIn.model_validate(hand_event(wire, 1000.0))
    assert event.signals == ["DROP"] and len(event.frames) == 6
    assert event.offsets_ms == json.loads(wire)["offset_ms"] and event.simulated
