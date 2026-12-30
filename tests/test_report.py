"""112에 말할 문장. NPU가 쓰되, 쓸 수 없는 답이면 정해 둔 문장이 그대로 남는다."""

import time

import pytest

from ai import client
from server import config, report, store
from server.rules import NOTICES

GOOD = "누군가 제 잔 위에서 다른 컵을 기울여 무언가 넣는 듯한 모습이 카메라에 보였습니다."


@pytest.fixture
def npu(monkeypatch):
    """asked에는 NPU에 보낸 글이 쌓인다. says를 바꾸면 다른 답을 한다."""

    class Npu:
        says = GOOD

        def request(self, path, body=None):
            self.asked.append(body["messages"][0]["content"][-1]["text"])
            return {"choices": [{"finish_reason": "stop", "message": {"content": self.says}}]}

    npu = Npu()
    npu.asked = []
    monkeypatch.setattr(config, "RAG", "real")
    monkeypatch.setattr(client, "request", npu.request)
    return npu


def write(phone, alert_id):
    answer = phone.call("POST", f"/api/alerts/{alert_id}/report")
    assert answer.status_code == 200
    return answer.json()["sentence"]


def test_NPU가_사진에서_본_것으로_신고_문장을_쓴다(phone, scene, npu):
    assert write(phone, scene("put_in")["event_id"]) == GOOD
    [asked] = npu.asked
    assert "잔에 무언가 넣는 동작이 보였어요" in asked and "다른 컵이 잔 쪽으로 기울었습니다." in asked
    [call] = store.export("npu_calls")
    assert (call["step"], call["ok"]) == ("신고 문장", 1)


@pytest.mark.parametrize(
    "says",
    [
        "누군가 제 잔에 약을 넣는 듯한 모습이 카메라에 보였습니다.",
        "누군가 제 잔에 무언가 넣는 모습이 카메라에 보였습니다.",  # 실제로 넣었다고 말한다
        "누군가 제 잔에 확실히 무언가 넣는 듯한 모습이 카메라에 보였습니다.",
        "누군가 1번 사진에서 제 잔 위로 손을 뻗는 듯한 모습이 카메라에 보였습니다.",
        GOOD + " 범인을 잡아 주세요.",
        "손님의 잔에 무언가 넣는 듯한 모습이 카메라에 보였습니다.",
        "",
    ],
)
def test_단정하거나_형식이_다른_문장은_쓰지_않는다(phone, scene, npu, says):
    npu.says = says
    assert write(phone, scene("put_in")["event_id"]) == ""
    [call] = store.export("npu_calls")
    assert call["ok"] == 0


def test_NPU가_늦으면_기다리지_않는다(phone, scene, npu, monkeypatch):
    monkeypatch.setattr(config, "REPORT_TIMEOUT_S", 0.1)
    monkeypatch.setattr(report, "write", lambda *seen: time.sleep(0.5) or GOOD)
    assert write(phone, scene("put_in")["event_id"]) == ""


@pytest.mark.parametrize("name", ["moved", "missing"])
def test_사진에서_본_손동작이_없으면_NPU를_부르지_않는다(phone, scene, npu, name):
    assert write(phone, scene(name)["event_id"]) == ""
    assert npu.asked == []


def test_임시_답변을_쓸_때는_NPU를_부르지_않는다(phone, scene, npu, monkeypatch):
    monkeypatch.setattr(config, "RAG", "fake")
    assert write(phone, scene("put_in")["event_id"]) == ""
    assert npu.asked == []


def test_남의_알림으로는_쓸_수_없다(other_phone, phone, scene, npu):
    alert_id = scene("put_in")["event_id"]
    assert other_phone.call("POST", f"/api/alerts/{alert_id}/report").status_code == 404
    assert npu.asked == []


@pytest.mark.parametrize("name", [name for name, notice in NOTICES.items() if notice.level != "L0"])
def test_알림마다_NPU_없이도_쓸_수_있는_문장이_있다(name):
    sentence = NOTICES[name].report
    assert sentence.endswith("습니다.") and not report.ASSERTS.search(sentence)


def test_알림에는_신고_문장이_딸려_온다(phone, scene):
    scene("put_in")
    assert phone.alerts()[0]["report"] == NOTICES["put_in"].report
