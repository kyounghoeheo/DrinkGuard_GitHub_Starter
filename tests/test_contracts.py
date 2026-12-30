"""PR에서 세 파트가 합의한 형식과 독립 실행 경로를 확인한다. 외부 API는 호출하지 않는다."""

import json
from pathlib import Path
import subprocess
import sys
import time
from typing import get_args

import pytest

from ai import client
from ai.schema import LABELS
from contracts import http, rag
from edge.signals import hand_event
from rag import schemas
from rag.service import Rag
from rag.settings import RagSettings
from server import answers, config, models, rules, vlm
from vision.demo import sample
from vision.packet import Packets
from vision.state import Reading


def test_기존_import와_공통_형식이_같다():
    for module, old, names in [
        (http, models, ("ChatIn", "ChatOut", "Observation", "EventIn", "EventOut", "GuestState", "Cups", "CupsIn", "ReportOut")),
        (rag, schemas, ("HelpRequest", "Answer", "Source")),
    ]:
        for name in names:
            assert getattr(module, name) is getattr(old, name)
    assert set(get_args(http.HelpType)) - {"free"} == set(get_args(rag.Topic)) - {"question"}
    assert set(get_args(http.Observation.model_fields["action"].annotation)) == set(LABELS) == set(rules.SEEN)


def test_공통_모델과_카메라_통신은_서버_초기화_없이_동작한다():
    # pytest가 이미 가져온 모듈이 결과를 가리지 않도록 새 프로세스에서 확인한다.
    subprocess.run(
        [sys.executable, "-c", """
import sys
import contracts.http, contracts.rag, edge.link, edge.signals
assert not {'server', 'ai', 'rag', 'vision', 'chromadb', 'torch'} & set(sys.modules)
"""],
        cwd=Path(__file__).resolve().parents[1], check=True, timeout=15,
    )


def test_사진과_시각_개수_불일치는_판독_전에_차단한다(monkeypatch):
    monkeypatch.setattr(vlm, "inspect_frames", lambda *args: pytest.fail("판독을 호출하면 안 됨"))
    with pytest.raises(client.Failure, match="6장"):
        vlm.read_frames(["synthetic"] * 6, [0], simulated=True)


def test_6장_수집부터_알림과_도움_버튼까지_연결(server, phone, other_phone, tmp_path, monkeypatch):
    """비전 합성 장면과 모의 NPU 응답만 주입하고 나머지는 실제 경로를 지난다."""
    wires = []
    camera = Packets(tmp_path, "SIMULATED", sink=wires.append)
    for i in range(14):
        image, cups, _ = sample(i / 10, True)
        item = Reading("CLEAR", "LOCK_MANUAL", cups[0][0], (380, 219, 580, 280))
        if i == 5:
            item.actions = ("DROP",)
        camera.update(i / 10, image, item)
    camera.close()
    [wire] = wires
    event = hand_event(wire, time.time())
    assert event["signals"] == ["DROP"] and event["simulated"]
    assert len(event["frames"]) == len(event["offsets_ms"]) == 6
    seen = []

    def mock_npu(path, body=None):
        seen.append(path)
        result = dict(action="DROP_LIKE", level="L2", reason="손가락이 벌어짐",
                      evidence_frames=[3, 4], limitation="물질은 식별할 수 없음")
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}]}

    monkeypatch.setattr(client, "request", mock_npu)
    receipt = server.post("/api/tables/T1/events", json=event)
    assert receipt.status_code == 200 and http.EventOut.model_validate(receipt.json()).recorded
    until = time.monotonic() + 4
    while not (alerts := phone.alerts()) and time.monotonic() < until:
        time.sleep(0.02)
    [alert] = alerts
    assert seen == ["/chat/completions"] and alert["level"] == "L2"
    assert other_phone.alerts() == []
    assert other_phone.ask(alert["id"], "report").status_code == 404

    engine = Rag(RagSettings(api_key="", index=tmp_path / "index", logs=tmp_path / "logs"))
    monkeypatch.setattr(answers, "_rag", lambda: engine)
    monkeypatch.setattr(config, "RAG", "real")
    try:
        for button in ("report", "nearby", "check", "drank"):
            result = http.ChatOut.model_validate(phone.ask(alert["id"], button).json())
            assert result.status == "answered" and not result.fake
            assert result.sources and all(s.url and s.quote for s in result.sources)
        unknown = phone.ask(alert["id"], "free", "무슨 약을 넣은 거예요?").json()
        assert unknown["status"] == "not_found" and not unknown["sources"]
        assert phone.come_back().json()["status"] == "ended"
    finally:
        engine.http.close()
