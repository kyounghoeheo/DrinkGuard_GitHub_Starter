"""112에 신고할 때 쓸 문장. 카메라가 본 것을 NPU가 처음 듣는 사람도 알 수 있는 한 문장으로 쓴다.

시각, 가게 이름, 마셨는지는 휴대폰(web/guest.js)이 앞뒤에 붙인다. 손님이 적은 가게 이름은 서버로 오지 않는다.
"""

import re

from ai.client import MODEL, Failure, chat

from .store import npu_call

PROMPT = """손님이 112에 신고하면서 그대로 읽을 문장 하나를 쓴다. 잔을 보던 카메라의 관찰만 보고 쓴다.

관찰: {title}
자세한 내용: {detail}

- “누군가”로 시작하고 “듯한 모습이 카메라에 보였습니다.”로 끝나는 한 문장이다. 예: 누군가 제 잔 위에서 병을 기울이는 듯한 모습이 카메라에 보였습니다.
- 손님의 잔은 “제 잔”이라고 쓴다.
- 처음 듣는 사람도 장면을 떠올릴 수 있게, 손이나 용기를 어떻게 움직였는지 쉬운 말로 쓴다. 50자 안팎으로 짧게 쓴다.
- 관찰에 있는 동작만 쓴다. 보이지 않았다거나 확인되지 않았다는 내용, 사진 번호, DROP_LIKE 같은 영어 이름은 쓰지 않는다.
- 자세한 내용이 관찰과 다르면 관찰을 따른다.
- 무엇을 넣었는지, 왜 그랬는지, 누가 그랬는지는 알 수 없으므로 쓰지 않는다. 약, 독, 범인 같은 말도 쓰지 않는다.

문장만 답한다."""

SENTENCE = re.compile(r"누군가 [^.\n]{0,60}제 잔[^.\n]{0,60} 듯한 (모습|동작|손동작)이 카메라에 보였습니다\.")
ASSERTS = re.compile(r"약(?!간)|독|범인|범죄|확실|분명|명확|틀림|[0-9A-Za-z]")  # 카메라로는 알 수 없는 말과 사진 번호


def write(title: str, detail: str) -> str:
    """title은 손님에게 보인 알림, detail은 NPU가 사진에서 본 것. 쓸 수 없는 문장이면 예외를 낸다."""
    with npu_call("신고 문장", MODEL):
        sentence = chat(PROMPT.format(title=title, detail=detail), tokens=150)
        if not SENTENCE.fullmatch(sentence) or ASSERTS.search(sentence):
            raise Failure(f"신고 문장으로 쓸 수 없는 답: {sentence}")
    return sentence
