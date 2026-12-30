"""공식 문서에서 찾은 답을 받아 온다. 검색과 답변 쓰기는 허경회의 rag/ 코드를 그대로 부른다."""

from datetime import datetime
from functools import cache

from contracts.rag import Answer, HelpRequest

from . import store

STEPS = {"/embeddings": "문서 찾기(임베딩)", "/rerank": "문서 순서 정하기(재정렬)", "/chat/completions": "근거 판정과 답변"}


@cache
def _rag():
    # 불러오는 데 몇 초 걸려서 RAG=real일 때만 부른다.
    import chromadb  # noqa: F401 - rag/는 첫 검색 때 부르지만, 손님이 기다리지 않게 미리 불러 둔다

    from rag.service import Rag

    return Rag()


def prepare() -> None:
    """서버를 켤 때 미리 불러 둔다. 첫 손님이 기다리는 시간이 줄어든다."""
    _rag()


def answer(request: HelpRequest) -> tuple[Answer, dict]:
    """(답변, 과정). 과정의 calls에는 이 답변을 만드느라 NPU를 부른 기록이 들어 있다."""
    reply, trace = _rag().run(request)
    for call in trace["calls"]:
        store.add_npu_call(
            at=datetime.fromisoformat(call["at"]).timestamp(),
            step=STEPS.get(call["path"], call["path"]),
            model=call["model"],
            ok=call["ok"],
            total_ms=call["ms"],
            input_tokens=call["prompt_tokens"],
            output_tokens=call["completion_tokens"],
            error=call["error"],
        )
    return reply, trace
