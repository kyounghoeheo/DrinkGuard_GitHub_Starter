"""RAG 입구. 서버는 Rag().answer(HelpRequest(...))만 부르면 된다."""

import logging
from pathlib import Path

import httpx

from . import prompts, settings as config
from .corpus import load_chunks
from .furiosa import Furiosa, ModelError
from .graph import build
from .schemas import Answer, HelpRequest, Source
from .search import Search

log = logging.getLogger("drinkguard")


class Rag:
    def __init__(self, settings=None):
        self.settings = settings or config.load()
        self.chunks = load_chunks(Path(self.settings.docs))
        self.graph = build(Search(self.chunks, self.settings))
        self.http = httpx.Client()

    def answer(self, request: HelpRequest) -> Answer:
        return self.run(request)[0]

    def run(self, request, mode="improved"):
        """(답변, 과정). 과정에는 지나온 단계와 모델 호출 기록이 들어 있다."""
        question = request.question.strip()
        query, tags = prompts.TOPICS[request.topic]
        if request.topic == "question" and not question:
            return Answer(status="error"), {"path": [], "calls": []}
        state = {
            "question": question or query,
            "query": question or query,
            "tags": tags,
            "history": [q.strip() for q in request.history if q.strip()],
            "observed": request.message,
            "mode": mode,
            "api": None,
        }
        if not self.settings.api_key:
            if mode != "improved":
                raise ValueError("이 비교 모드에는 FURIOSA_API_KEY가 필요합니다")
            return self._finish(request, self.graph.invoke(state), "offline", [])
        api, error = Furiosa(self.settings, self.http), ""
        try:
            result = self.graph.invoke({**state, "api": api})
            engine = "fallback" if "quote" in result["path"] else "npu"
        except ModelError as exc:
            if mode != "improved":
                raise
            # 급한 상황에서 빈 화면 대신, 키 없는 방식으로 찾은 문단이라도 보여 준다.
            log.warning("모델 호출 실패, 문단 검색으로 대신합니다: %s", exc)
            result, engine, error = self.graph.invoke(state), "fallback", str(exc)
        answer, trace = self._finish(request, result, engine, api.calls)
        return answer, {**trace, "error": error}

    def _finish(self, request, state, engine, calls):
        used = [self.chunks[i] for i in state["used"]]
        body = state["text"] or state["steps"]
        ok = bool(body and (used or state["mode"] == "llm"))
        answer = Answer(
            status="ok" if ok else "no_evidence",
            observed=request.message,
            engine=engine,
        )
        if ok:
            answer.text, answer.steps = state["text"], state["steps"]
            answer.sources = [
                Source(
                    doc_id=c.doc_id,
                    org=c.org,
                    title=c.title,
                    url=c.url,
                    page=c.page,
                    quote=c.text,
                    summary=c.summary,
                )
                for c in used
            ]
        return answer, {
            "path": state["path"],
            "calls": calls,
            "problem": state.get("problem", ""),
        }
