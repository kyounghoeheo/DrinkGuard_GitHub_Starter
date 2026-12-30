"""사진 판독. NPU가 할 답만 정해 주고, 구본준의 지시문과 답 검사는 실제 코드(ai/)를 지난다."""

import base64
import json

import cv2
import numpy as np
import pytest

from ai import client
from server import store, vlm

OFFSETS = [-400, -170, 0, 140, 320, 560]
SAID = {
    "action": "DROP_LIKE",
    "level": "L2",
    "reason": "모은 손끝이 컵 위에서 벌어짐",
    "evidence_frames": [3, 5],
    "limitation": "물체는 보이지 않음",
}


def photo(value=120):
    return base64.b64encode(cv2.imencode(".jpg", np.full((200, 200, 3), value, np.uint8))[1]).decode()


@pytest.fixture
def npu(monkeypatch):
    """asked에는 NPU에 보낸 것이 쌓인다. says를 바꾸면 다른 답을 한다."""

    class Npu:
        says, asked = json.dumps(SAID, ensure_ascii=False), []

        def request(self, path, body=None):
            self.asked.append(body)
            return {"choices": [{"finish_reason": "stop", "message": {"content": self.says}}]}

    npu = Npu()
    npu.asked = []
    monkeypatch.setattr(client, "request", npu.request)
    return npu


def test_사진_6장과_찍힌_때를_보내고_본_것을_받는다(server, npu):
    photos = [photo(value) for value in range(100, 160, 10)]
    seen = vlm.read_frames(photos, OFFSETS, simulated=True)
    assert (seen.action, seen.reason, seen.evidence_frames) == ("DROP_LIKE", SAID["reason"], [3, 5])

    [body] = npu.asked
    *images, text = body["messages"][0]["content"]
    assert [image["image_url"]["url"] for image in images] == ["data:image/jpeg;base64," + p for p in photos]
    assert str(OFFSETS) in text["text"]
    [call] = store.export("npu_calls")
    assert (call["step"], call["model"], call["ok"]) == ("사진 판독", client.MODEL, 1)


def test_정해진_형식이_아닌_답은_쓰지_않고_실패로_남긴다(server, npu):
    npu.says = "컵이 안전해 보입니다."
    with pytest.raises(client.Failure):
        vlm.read_frames([photo()] * 6, OFFSETS, simulated=True)
    [call] = store.export("npu_calls")
    assert call["ok"] == 0 and "invalid_result" in call["error"]


def test_사진이_모자라거나_순서가_뒤바뀌면_보내지_않는다(npu):
    for photos, offsets in [([photo()] * 5, OFFSETS[:5]), ([photo()] * 6, OFFSETS[::-1])]:
        with pytest.raises(client.Failure):
            vlm.read_frames(photos, offsets, simulated=True)
    assert npu.asked == []


def test_얼굴이_잡힌_카메라_사진은_보내지_않는다(npu, monkeypatch):
    monkeypatch.setattr(vlm, "shows_a_face", lambda frames, simulated: True)
    seen = vlm.read_frames([photo()] * 6, OFFSETS)
    assert seen.action == "UNOBSERVABLE" and "얼굴" in seen.reason
    assert npu.asked == []


def test_먼저_찾은_얼굴도_보내지_않는다(npu):
    assert vlm.read_frames([photo()] * 6, OFFSETS, face=True).action == "UNOBSERVABLE"
    assert npu.asked == []


def test_얼굴_찾기에_쓰는_cv2는_서버가_켜질_때_불러_둔다():
    assert vlm.cv2 is cv2  # 첫 알림에서 부르면 사진이 빠질 때가 있었다


def test_얼굴이_없는_카메라_사진은_보낸다(server, npu):
    if not hasattr(cv2, "CascadeClassifier"):
        pytest.skip("얼굴 검사가 빠진 OpenCV. uv sync --reinstall-package opencv-contrib-python 으로 고친다")
    assert vlm.read_frames([photo()] * 6, OFFSETS).action == "DROP_LIKE"
    assert len(npu.asked) == 1


def test_얼굴_검사를_할_수_없으면_카메라_사진을_보내지_않는다(npu, monkeypatch):
    monkeypatch.delattr(cv2, "CascadeClassifier", raising=False)
    with pytest.raises(client.Failure, match="opencv-contrib-python"):
        vlm.read_frames([photo()] * 6, OFFSETS)
    assert npu.asked == []
