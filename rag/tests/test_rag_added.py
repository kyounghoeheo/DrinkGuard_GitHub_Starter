"""추가한 문서(07~20)와 답하지 않기로 한 질문 시험. 키 없이 돌아간다."""

import re

import pytest

from rag import guard, prompts
from rag.evaluate import DATA, evaluate
from rag.furiosa import Furiosa
from rag.schemas import HelpRequest
from rag.service import Rag

from .test_rag import npu


def test_added_documents_are_found(rag_settings):
    rows = evaluate(Rag(rag_settings), path=DATA / "questions_added.json")
    wrong = {r["질문"] for r in rows if not r["맞음"]}
    # 문서와 겹치는 낱말이 없어 키 없는 검색으로는 못 찾는다. 키를 넣은 뒤 확인한다.
    assert wrong <= {"아직 확실하지 않은데 112에 신고해도 돼요?"}


def test_no_foreign_emergency_number(rag_settings):
    for c in Rag(rag_settings).chunks:
        numbers = set(re.findall(r"\d+", c.text))
        assert not numbers & {"999", "911", "000", "110", "191", "1155", "1669"}, c.id


@pytest.mark.parametrize(
    "question",
    [
        "외국인인데 영어로 신고할 수 있어요?",
        "외국에서 온 친구가 신고하려면 어떻게 해요?",
        "소변 검사는 언제까지 받아야 해요?",
        "직원에게 신고해 달라고 해도 돼요?",
        "검사는 얼마 안에 받아야 해요?",
        "보건소 검사 비용이 얼마예요?",
    ],
)
def test_normal_question_is_not_blocked(question):
    assert not guard.unknowable(question)


def test_mistaken_report_is_not_promised(rag_settings):
    rag = Rag(rag_settings)
    law = [c for c in rag.chunks if c.doc_id in {"doc7", "doc8"}]
    assert guard.problem("착각해서 신고해도 처벌받지 않아요.", [], law)
    assert guard.problem("잘못 신고해도 과태료는 없어요.", [], law)
    victim = [c for c in rag.chunks if c.doc_id == "doc20"]
    assert guard.problem("착각해서 신고해도 처벌받지 않아요.", [], victim)
    assert not guard.problem("속아서 투약한 경우 처벌받지 않아요.", [], victim)
    assert not guard.problem("위급한 일이 예상될 때도 신고할 수 있어요.", [], law)


@pytest.mark.parametrize("topic", ["drank", "report", "nearby", "check"])
def test_buttons_still_answer(rag_settings, topic):
    answer = Rag(rag_settings).answer(HelpRequest(topic=topic))
    assert answer.status == "ok" and answer.sources


def test_nearby_and_check_buttons_use_new_documents(rag_settings):
    rag = Rag(rag_settings)
    nearby = rag.answer(HelpRequest(topic="nearby")).sources
    check = rag.answer(HelpRequest(topic="check")).sources
    assert {s.doc_id for s in nearby} & {"doc16", "doc19"}
    assert "doc4" in {s.doc_id for s in nearby}
    assert "doc1" in {s.doc_id for s in check}


def test_buttons_keep_key_passage_with_model(rag_settings):
    """재정렬 순위가 어떻든 말없이 신고, 대피, 잔 보존 문단이 답변 모델까지 간다."""
    ids = [f"doc{d}-{n}" for d in range(1, 21) for n in range(1, 7)]
    rag, _ = npu(rag_settings, 판정한다={"enough": True, "ids": ids})
    seen = {}
    for topic in ("nearby", "check"):
        _, tags = prompts.TOPICS[topic]
        state = {"question": "가", "query": "가", "tags": tags, "history": []}
        api = Furiosa(rag.settings, rag.http)
        state |= {"observed": "", "mode": "improved", "api": api}
        seen[topic] = [rag.chunks[i] for i in rag.graph.invoke(state)["found"]]
    assert "doc4-1" in {c.id for c in seen["nearby"]}
    assert any("대피" in c.tags for c in seen["nearby"])
    assert "doc1-2" in {c.id for c in seen["check"]}
