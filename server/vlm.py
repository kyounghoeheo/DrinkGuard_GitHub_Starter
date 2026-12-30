"""사진 6장을 NPU로 읽는다. 지시문, 모델, 답 검사는 구본준의 ai/ 코드를 그대로 부른다."""

import base64

try:  # 서버를 켤 때 부른다. 첫 알림에서 판독과 사진 준비가 함께 부르면 cv2가 덜 불려 와서 사진이 빠질 때가 있었다
    import cv2
    import numpy as np
except ImportError:  # 카메라를 쓰지 않는 서버에는 비전 패키지가 없을 수 있다
    cv2 = None

from ai.api import MODEL, Failure, inspect_frames

from .models import Observation
from .store import npu_call


def read_frames(
    frames: list[str], offsets_ms: list[int], simulated: bool = False, face: bool | None = None
) -> Observation:
    """frames는 시간순 JPEG 6장(base64), offsets_ms는 사진마다 동작이 잡힌 때부터 몇 밀리초 뒤에 찍혔는지다.

    face는 얼굴이 있는지 먼저 보고 얻은 답이다. None이면 여기서 본다.
    실패하면 예외를 낸다. 서버가 한 번 더 부르고, 또 실패하면 손님에게 ‘관찰 불가’로 알린다.
    """
    if len(frames) != 6 or len(offsets_ms) != 6 or offsets_ms != sorted(offsets_ms):
        raise Failure("사진 6장이 시간순으로 와야 해요")
    if face is None:
        face = shows_a_face(frames, simulated)
    if face:
        return Observation(action="UNOBSERVABLE", reason="얼굴이 잡혀서 사진을 NPU에 보내지 않았어요.")
    with npu_call("사진 판독", MODEL):
        return inspect_frames(frames, offsets_ms)


def shows_a_face(frames: list[str], simulated: bool = False) -> bool:
    """얼굴이 찍힌 사진은 NPU로도 손님 휴대폰으로도 보내지 않는다. ai/worker.py와 같은 검사다."""
    if simulated:  # 비전의 그림에는 얼굴이 없다
        return False
    if not hasattr(cv2, "CascadeClassifier"):  # opencv-python이 opencv-contrib-python을 덮어쓴 컴퓨터
        raise Failure("얼굴 검사를 할 수 없어요. uv sync --reinstall-package opencv-contrib-python 을 실행하세요")
    faces = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    for frame in frames:
        grey = cv2.imdecode(np.frombuffer(base64.b64decode(frame), np.uint8), cv2.IMREAD_GRAYSCALE)
        if grey is None:
            raise Failure("사진이 깨져서 얼굴이 있는지 볼 수 없어요")
        if len(faces.detectMultiScale(grey, 1.1, 5)):
            return True
    return False
