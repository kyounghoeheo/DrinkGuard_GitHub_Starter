"""등급 규칙. 같은 관찰에는 항상 같은 등급이 나오도록 AI가 아니라 코드로 정한다."""

from collections.abc import Collection
from typing import NamedTuple

from .models import Level, Observation


class Notice(NamedTuple):
    level: Level
    label: str
    title: str  # 손님에게 보이는 말
    advice: str = ""
    note: str = ""  # 까닭을 덧붙일 때
    ended: str = ""  # 그 일이 끝난 뒤에 title 대신 보이는 말
    # 112에 신고할 때 “새벽 1시 20분쯤 자리를 비운 사이” 뒤에 이어 말할 문장. NPU가 더 자세히 쓰면(report.py) 그것으로 바뀐다.
    report: str = ""


DONT_DRINK = "확인되기 전에는 마시지 마세요"

NOTICES = {
    "put_in": Notice(
        "L2", "우선 확인", "잔에 무언가 넣는 동작이 보였어요", DONT_DRINK,
        report="누군가 제 잔에 무언가 넣는 듯한 동작이 카메라에 보였습니다.",
    ),
    # 카메라는 켜져 있는데 보던 잔이 안 보인다. 무엇이 앞을 가렸을 수도 있어서 누가 가져갔다고 말하지 않는다.
    "missing": Notice(
        "L1", "확인 필요", "잔이 제자리에 보이지 않아요", DONT_DRINK,
        note="누가 옮겼거나 무언가에 가려졌을 수 있어요", ended="잔이 제자리에 보이지 않았어요",
        report="제 잔이 제자리에 보이지 않은 시간이 있었습니다.",
    ),
    # 카메라가 끊겼거나 NPU가 사진을 읽지 못했다. 잔에 생긴 일이 아니라서 위험하다고 말하지 않는다.
    "unseen": Notice(
        "UNKNOWN", "관찰 불가", "이 시간에는 잔을 확인하지 못했어요", "그동안 있었던 일은 알 수 없어요",
        report="카메라가 제 잔을 확인하지 못한 시간이 있었습니다.",
    ),
    # 컵이 여러 개인데 어느 것이 손님의 잔인지 모른다. 휴대폰에는 알림 대신 고르는 화면이 뜬다.
    "not_picked": Notice(
        "UNKNOWN", "관찰 불가", "내 잔을 고를 때까지 지켜보지 못해요", "그동안 있었던 일은 알 수 없어요",
        ended="내 잔을 고르기 전에는 지켜보지 못했어요",
        report="카메라가 제 잔을 확인하지 못한 시간이 있었습니다.",
    ),
    "covered": Notice(
        "L1", "확인 필요", "손이 잔 입구를 가렸어요", DONT_DRINK,
        report="누군가 손으로 제 잔 입구를 가리는 듯한 모습이 카메라에 보였습니다.",
    ),
    "reached": Notice(
        "L1", "확인 필요", "손끝이 잔 입구에 다가왔어요", DONT_DRINK,
        report="누군가 제 잔 입구에 손끝을 가져다 대는 듯한 모습이 카메라에 보였습니다.",
    ),
    "dropped": Notice(
        "L1", "확인 필요", "잔 위에서 무언가 놓는 듯한 손동작이 보였어요", DONT_DRINK,
        report="누군가 제 잔 위에서 무언가 놓는 듯한 손동작이 카메라에 보였습니다.",
    ),
    "moved": Notice(
        "L1", "확인 필요", "잔이 옮겨졌어요", DONT_DRINK, report="제 잔이 다른 자리로 옮겨진 것이 카메라에 보였습니다."
    ),
    "pass": Notice("L0", "기록만", "손이 잔 근처를 지나갔어요"),
}

GAPS = ("missing", "unseen", "not_picked")  # 잔을 보지 못한 시간. 언제부터 언제까지인지 함께 알린다

# NPU가 사진에서 본 것 → 위의 이름. 등급은 구본준의 ai/schema.py와 같다.
SEEN = {
    "DROP_LIKE": "put_in",
    "POUR_LIKE": "put_in",
    "COVER": "covered",
    "TIP": "reached",
    "MOVE": "moved",
    "CLEAR": "pass",
    "UNOBSERVABLE": "unseen",
}


def judge(kind: str, seen: Observation | None, signals: Collection[str] = ()) -> str:
    """무슨 일인지 정해서 NOTICES의 이름을 돌려준다.

    seen은 NPU가 사진에서 본 것, signals는 비전이 잡은 손동작 이름이다.
    """
    if kind == "cup_moved":
        return "moved"
    if kind == "cup_missing":
        return "missing"
    if kind == "cup_not_picked":
        return "not_picked"
    if kind != "hand" or seen is None:  # 잔을 아직 찾지 못했거나, 카메라가 끊겼거나, 사진을 읽지 못했다
        return "unseen"
    result = SEEN[seen.action]
    if "DROP" in signals and result not in ("put_in", "covered"):
        return "dropped"  # 비전은 놓는 손동작을 잡았는데 NPU는 사진에서 넣는 모습을 못 찾았다
    return result
