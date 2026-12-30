"""서버가 사용하는 NPU 판독 진입점. 모델별 프롬프트와 응답 처리는 ai 안에서 끝낸다."""

from contracts.http import Observation

from .client import KEYFILE, MODEL, Failure, chat, credential
from .prompt import prompt
from .schema import parse

__all__ = ["KEYFILE", "MODEL", "Failure", "credential", "inspect_frames"]


def inspect_frames(frames: list[str], offsets_ms: list[int]) -> Observation:
    """서버가 전송 가능 여부를 검사한 장면을 받아 판독한다. 등급 결정은 서버가 담당한다."""
    return Observation.model_validate(parse(chat(prompt(offsets_ms), frames)))
