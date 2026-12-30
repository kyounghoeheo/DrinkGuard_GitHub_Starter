"""등급 규칙. 구현계획의 등급표, 구본준의 등급(ai/schema.py)과 같은지 확인한다."""

import pytest

from ai.schema import LABELS
from server.models import Observation
from server.rules import NOTICES, judge


def seen(action):
    return Observation(action=action)


@pytest.mark.parametrize("action", LABELS)
def test_NPU가_본_동작의_등급은_구본준의_등급과_같다(action):
    assert NOTICES[judge("hand", seen(action))].level == LABELS[action][0]


@pytest.mark.parametrize(
    ("kind", "observation", "result"),
    [
        ("hand", seen("CLEAR"), "pass"),
        ("hand", seen("DROP_LIKE"), "put_in"),
        ("hand", seen("POUR_LIKE"), "put_in"),
        ("hand", None, "unseen"),  # 판독 실패
        ("cup_moved", None, "moved"),
        ("cup_missing", None, "missing"),
        ("cup_not_found", None, "unseen"),  # 시작하고 아직 찾지 못했다. 누가 옮긴 것이 아니다
        ("camera_lost", None, "unseen"),
        ("cup_not_picked", None, "not_picked"),
    ],
)
def test_무슨_일인지_정한다(kind, observation, result):
    assert judge(kind, observation) == result


@pytest.mark.parametrize(
    ("observation", "result"),
    [
        (seen("CLEAR"), "dropped"),  # 비전은 놓는 손동작을 잡았는데 사진에서는 못 찾았다
        (seen("TIP"), "dropped"),
        (seen("UNOBSERVABLE"), "dropped"),
        (seen("DROP_LIKE"), "put_in"),  # 사진에서도 보이면 L2
        (seen("COVER"), "covered"),  # 가린 것이 보이면 그 말이 먼저
        (None, "unseen"),  # 판독에 실패하면 본 것이 없다
    ],
)
def test_비전이_놓는_손동작을_잡았을_때(observation, result):
    assert judge("hand", observation, ["DROP", "TIP"]) == result


@pytest.mark.parametrize("signal", ["TIP", "COVER", "POUR"])
def test_다른_손동작은_사진에서_본_것으로만_정한다(signal):
    assert judge("hand", seen("CLEAR"), [signal]) == "pass"


def test_안전하다고_말하지_않는다():
    for notice in NOTICES.values():
        said = notice.title + notice.note + notice.advice + notice.ended
        assert "안전" not in said and "정상" not in said
