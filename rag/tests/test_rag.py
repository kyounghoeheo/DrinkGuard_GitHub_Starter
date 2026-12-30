"""RAG 시험. 모델 서버 대신 가짜 응답을 써서 키 없이 돌아간다."""

import json

import httpx
import pytest

from rag import guard
from rag.ask import from_case
from rag.check import check
from rag.evaluate import MODES, SETS, blind, evaluate
from rag.schemas import HelpRequest
from rag.service import Rag

from .conftest import CASES


def ask(text):
    return HelpRequest(topic="question", question=text)


class FakeNpu:
    """주소별로 그럴듯한 응답을 준다. replies로 일부를 바꾼다."""

    def __init__(self, **replies):
        self.replies = {
            "판정한다": {"enough": True, "ids": ["doc1-2"]},
            "검색어로 바꾼다": {"query": "음료 술잔 보관"},
            "안내한다": {"text": "잔을 그대로 두세요.", "steps": [], "ids": ["doc1-2"]},
            "검사한다": {"grounded": True},
            "2~4문장으로 답한다": {"text": "버리지 마세요.", "steps": []},
            **replies,
        }
        self.seen = []

    def __call__(self, request):
        body = json.loads(request.content)
        path = request.url.path
        self.seen.append(path)
        if path.endswith("/embeddings"):
            rows = [
                {"index": i, "embedding": [1.0, len(t) / 100, i / 10]}
                for i, t in enumerate(body["input"])
            ]
            return httpx.Response(200, json={"data": rows})
        if path.endswith("/rerank"):
            rows = [
                {"index": i, "relevance_score": 1.0 if "술잔" in d else 0.1}
                for i, d in enumerate(body["documents"])
            ]
            return httpx.Response(200, json={"results": rows})
        system = body["messages"][0]["content"]
        reply = next(v for k, v in self.replies.items() if k in system)
        if isinstance(reply, int):
            return httpx.Response(reply)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": text}}], "usage": {}}
        )


def npu(rag_settings, **replies):
    rag_settings.api_key = "test"
    rag = Rag(rag_settings)
    fake = FakeNpu(**replies)
    rag.http = httpx.Client(transport=httpx.MockTransport(fake))
    return rag, fake


def test_offline_questions(rag_settings):
    wrong = [r["질문"] for r in evaluate(Rag(rag_settings)) if not r["맞음"]]
    assert not wrong


@pytest.mark.parametrize("topic", ["drank", "report", "nearby", "check"])
@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_every_case_and_button(rag_settings, case, topic):
    answer = Rag(rag_settings).answer(from_case(case, topic))
    assert answer.status == "ok" and answer.sources
    # 관찰 문장은 문서 안내와 섞이지 않는다.
    assert answer.observed == case["mock_phone"]["message"]
    assert answer.observed not in " ".join([answer.text, *answer.steps])


def test_unknowable_never_reaches_model(rag_settings):
    rag, fake = npu(rag_settings)
    assert rag.answer(ask("무슨 약을 넣은 거예요?")).status == "no_evidence"
    assert not fake.seen
    assert not guard.unknowable("무슨 약인지 검사하려면 어떻게 해요?")
    assert not guard.unknowable("누가 제 술에 약을 넣었어요")


def test_npu_answer(rag_settings):
    rag, _ = npu(rag_settings)
    answer, trace = rag.run(ask("남은 술 버려요?"))
    assert (answer.status, answer.engine) == ("ok", "npu")
    assert answer.text == "잔을 그대로 두세요."
    assert [s.doc_id for s in answer.sources] == ["doc1"]
    assert trace["path"] == ["guard", "search", "rerank", "judge", "generate", "verify"]
    log = (rag_settings.logs / "npu_calls.jsonl").read_text(encoding="utf-8")
    assert "남은 술" not in log and "그대로" not in log


def test_search_again_at_most_twice(rag_settings):
    rag, _ = npu(rag_settings, 판정한다={"enough": False, "ids": []})
    answer, trace = rag.run(ask("근처 맛집 추천해 주세요"))
    assert answer.status == "no_evidence"
    assert trace["path"].count("rewrite") == 2


@pytest.mark.parametrize(
    "bad",
    [
        {"text": "이 술은 안전합니다.", "steps": [], "ids": ["doc1-2"]},
        {"text": "010-1234로 전화하세요.", "steps": [], "ids": ["doc1-2"]},
        {"text": "잔을 두세요.", "steps": [], "ids": ["doc9-9"]},
    ],
)
def test_bad_answer_becomes_passage(rag_settings, bad):
    answer = npu(rag_settings, 안내한다=bad)[0].answer(ask("남은 술 버려요?"))
    assert (answer.status, answer.engine) == ("ok", "fallback")
    assert answer.steps == [s.quote for s in answer.sources]


@pytest.mark.parametrize("reply", [500, "JSON이 아닌 글"])
def test_model_failure_falls_back(rag_settings, reply):
    answer = npu(rag_settings, 안내한다=reply)[0].answer(HelpRequest(topic="report"))
    assert (answer.status, answer.engine) == ("ok", "fallback")


def test_rngd_gets_no_endpoint_key(rag_settings):
    rag_settings.llm_url = "http://127.0.0.1:8001/v1"
    rag, fake = npu(rag_settings)
    sent = []

    def spy(request):
        sent.append((request.url.host, "authorization" in request.headers))
        return fake(request)

    rag.http = httpx.Client(transport=httpx.MockTransport(spy))
    assert rag.answer(ask("남은 술 버려요?")).engine == "npu"
    assert set(sent) == {("127.0.0.1", False), ("endpoint.access.furiosa.dev", True)}


def test_only_marked_documents_are_summaries(rag_settings):
    rag = Rag(rag_settings)
    assert {c.doc_id for c in rag.chunks} >= {f"doc{n}" for n in range(1, 7)}
    # 표와 책자는 옮겨 적을 수 없어 요약했다. 화면에 요약본이라고 표시된다.
    assert {c.doc_id for c in rag.chunks if c.summary} == {"doc23", "doc24", "doc32"}


def test_follow_up_question(rag_settings):
    whole = "마시던 음료와 술잔은 어디에 보관해요?"
    rag, _ = npu(rag_settings, **{"다시 쓴다": {"question": whole}})
    request = HelpRequest(
        topic="question", question="그건 어디에 둬요?", history=["남은 술 버려요?"]
    )
    answer, trace = rag.run(request)
    assert (answer.status, answer.engine) == ("ok", "npu")
    assert len(trace["calls"]) == 7  # 이어 묻기, 문단·질문 임베딩, 재정렬, 판정, 답변, 검사


def test_follow_up_is_still_guarded(rag_settings):
    rag, _ = npu(rag_settings, **{"다시 쓴다": {"question": "무슨 약을 넣은 거예요?"}})
    request = HelpRequest(topic="question", question="그럼 그건요?", history=["약이요"])
    assert rag.answer(request).status == "no_evidence"


def test_caught_answer_is_written_again_once(rag_settings):
    rag, fake = npu(rag_settings)
    good, asked = fake.replies["안내한다"], []

    def flow(request):
        body = json.loads(request.content)
        if "messages" in body and "안내한다" in body["messages"][0]["content"]:
            asked.append(body["messages"][1]["content"])
            fake.replies["안내한다"] = (
                {**good, "text": "남은 술은 버려도 돼요."} if len(asked) == 1 else good
            )
        return fake(request)

    rag.http = httpx.Client(transport=httpx.MockTransport(flow))
    answer, trace = rag.run(ask("남은 술 버려요?"))
    assert (answer.text, answer.engine) == (good["text"], "npu")
    assert trace["path"].count("generate") == 2
    assert "단정 표현" in asked[1]


def test_key_check(rag_settings, capsys):
    assert not check(Rag(rag_settings))
    rag, _ = npu(rag_settings, **{"출력한다: {\"ok\"": {"ok": True}})
    assert check(rag)
    rag, _ = npu(rag_settings)
    rag.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    assert not check(rag)
    out = capsys.readouterr().out
    assert "키가 틀렸습니다" in out and "test" not in out


def test_blind_sheet_hides_mode(rag_settings):
    rag, _ = npu(rag_settings)
    results = {m: evaluate(rag, m, SETS["demo"]) for m in MODES}
    sheet, key = blind(results)
    assert len(sheet) == len(key) == 15
    assert not any(m in str(sheet) for m in MODES)
