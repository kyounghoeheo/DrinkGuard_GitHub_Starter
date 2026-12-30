"""도움 버튼부터 답변까지. NPU가 할 답만 정해 주고, 허경회의 검색과 답변은 실제 코드(rag/)를 지난다."""

import httpx
import pytest

from rag.service import Rag
from rag.settings import RagSettings
from rag.tests.test_rag import FakeNpu
from server import answers, config, store


@pytest.fixture
def use_rag(tmp_path, monkeypatch):
    """RAG=real로 켠다. replies를 주면 NPU가 그렇게 답하고, 주지 않으면 키가 없는 상태다."""

    def use_rag(**replies):
        rag = Rag(RagSettings(index=tmp_path / "index", logs=tmp_path / "logs", api_key="test" if replies else ""))
        rag.http = httpx.Client(transport=httpx.MockTransport(FakeNpu(**replies)))
        monkeypatch.setattr(config, "RAG", "real")
        monkeypatch.setattr(answers, "_rag", lambda: rag)

    return use_rag


GOOD = {"text": "잔을 그대로 두세요.", "steps": ["마시던 음료를 버리지 마세요.", "경찰의 도움을 받으세요."], "ids": ["doc1-2"]}


def test_NPU가_쓴_답변과_출처가_휴대폰까지_온다(phone, scene, use_rag):
    use_rag(안내한다=GOOD)
    answer = phone.ask(scene("put_in")["event_id"], "report").json()
    assert (answer["status"], answer["text"], answer["steps"]) == ("answered", GOOD["text"], GOOD["steps"])
    [source] = answer["sources"]
    assert (source["org"], source["page"]) == ("경찰청·교육부", "1쪽") and source["quote"]
    assert not answer["fake"]

    [chat] = store.export("chats")
    assert (chat["rag"], chat["question"], chat["error"]) == ("npu", "신고하고 싶어요", "")
    assert chat["answer"].splitlines() == [GOOD["text"], *GOOD["steps"]]
    calls = store.export("npu_calls")
    assert [call["step"] for call in calls].count("근거 판정과 답변") == chat["llm_calls"] == 3
    assert {"문서 찾기(임베딩)", "문서 순서 정하기(재정렬)"} < {call["step"] for call in calls}
    assert all(call["ok"] and call["model"].startswith("furiosa-ai/") for call in calls)


def test_NPU가_고장_나면_문서의_문단을_그대로_보여_준다(phone, scene, use_rag):
    use_rag(안내한다=500)
    answer = phone.ask(scene("put_in")["event_id"], "report").json()
    assert answer["status"] == "answered" and answer["sources"]
    assert answer["steps"] == [source["quote"] for source in answer["sources"]]
    [chat] = store.export("chats")
    assert chat["rag"] == "fallback" and "500" in chat["error"]
    assert "HTTP 500" in {call["error"] for call in store.export("npu_calls")}


def test_키가_없어도_문단은_찾아_준다(phone, scene, use_rag):
    use_rag()
    answer = phone.ask(scene("put_in")["event_id"], "drank").json()
    assert answer["status"] == "answered" and "119" in " ".join(answer["steps"])
    assert store.export("chats")[0]["rag"] == "offline"


def test_근거가_없으면_확인할_수_없다고_한다(phone, scene, use_rag):
    use_rag(판정한다={"enough": False, "ids": []})
    answer = phone.ask(scene("put_in")["event_id"], "free", "근처 맛집 추천해 주세요").json()
    assert answer["status"] == "not_found" and answer["sources"] == []
