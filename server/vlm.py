"""사진 6장을 NPU로 읽는다. 지시문, 모델, 답 검사는 구본준의 ai/ 코드를 그대로 부른다."""

import base64

from ai.api import MODEL, Failure, inspect_frames

from .models import Observation
from .store import npu_call


def read_frames(frames: list[str], offsets_ms: list[int], simulated: bool = False) -> Observation:
    """frames는 시간순 JPEG 6장(base64), offsets_ms는 사진마다 동작이 잡힌 때부터 몇 밀리초 뒤에 찍혔는지다.

    실패하면 예외를 낸다. 서버가 한 번 더 부르고, 또 실패하면 손님에게 ‘관찰 불가’로 알린다.
    """
    if len(frames) != 6 or len(offsets_ms) != 6 or offsets_ms != sorted(offsets_ms):
        raise Failure("사진 6장이 시간순으로 와야 해요")
    if not simulated and _shows_a_face(frames):
        return Observation(action="UNOBSERVABLE", reason="얼굴이 잡혀서 사진을 NPU에 보내지 않았어요.")
    with npu_call("사진 판독", MODEL):
        return inspect_frames(frames, offsets_ms)


def _shows_a_face(frames: list[str]) -> bool:
    """얼굴이 찍힌 사진은 컴퓨터 밖으로 보내지 않는다. ai/worker.py와 같은 검사다."""
    # 카메라를 쓰지 않는 서버에는 cv2가 없을 수 있어서 여기서 부른다.
    import cv2
    import numpy as np

    if not hasattr(cv2, "CascadeClassifier"):  # opencv-python이 opencv-contrib-python을 덮어쓴 컴퓨터
        raise Failure("얼굴 검사를 할 수 없어요. uv sync --reinstall-package opencv-contrib-python 을 실행하세요")
    faces = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    for frame in frames:
        grey = cv2.imdecode(np.frombuffer(base64.b64decode(frame), np.uint8), cv2.IMREAD_GRAYSCALE)
        if len(faces.detectMultiScale(grey, 1.1, 5)):
            return True
    return False
