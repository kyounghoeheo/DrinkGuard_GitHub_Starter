"""Furiosa Endpoint API 호출. 답변 모델은 RAG_LLM_URL로 RNGD 직접 서빙을 쓸 수 있다."""

import json
import re
import time
from datetime import datetime

import httpx


class ModelError(Exception):
    pass


class Furiosa:
    """답변 하나를 만드는 동안 쓰는 연결. 전체 제한 시간을 넘기면 멈춘다."""

    def __init__(self, settings, http):
        self.s = settings
        self.http = http
        self.until = time.monotonic() + settings.deadline
        self.calls = []

    def left(self):
        return self.until - time.monotonic()

    def _post(self, path, model, body, base=""):
        left = self.left()
        if left <= 0:
            raise ModelError("제한 시간 초과")
        start, error, usage = time.perf_counter(), "", {}
        try:
            reply = self.http.post(
                (base or self.s.base_url) + path,
                json={"model": model, **body},
                # Endpoint 키는 Endpoint에만 보낸다. 직접 띄운 서버는 SSH로 지킨다.
                headers={}
                if base
                else {"Authorization": f"Bearer {self.s.api_key}"},
                timeout=left,
            )
            reply.raise_for_status()
            data = reply.json()
            usage = data.get("usage") or {}
            return data
        except httpx.HTTPStatusError as exc:
            error = f"HTTP {exc.response.status_code}"
        except (httpx.HTTPError, ValueError) as exc:
            error = type(exc).__name__
        finally:
            self._record(path, model, error, start, usage, base)
        raise ModelError(error)

    def _record(self, path, model, error, start, usage, base):
        """기획서의 RNGD 호출 기록. 질문과 답변 본문은 남기지 않는다."""
        row = {
            "at": datetime.now().isoformat(timespec="seconds"),
            "path": path,
            "where": "rngd" if base else "endpoint",
            "model": model,
            "ok": not error,
            "error": error,
            "ms": round((time.perf_counter() - start) * 1000),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        }
        self.calls.append(row)
        try:
            self.s.logs.mkdir(exist_ok=True)
            with (self.s.logs / "npu_calls.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def embed(self, texts):
        data = self._post("/embeddings", self.s.embed, {"input": texts})
        try:
            rows = sorted(data["data"], key=lambda r: r["index"])
            return [r["embedding"] for r in rows]
        except (KeyError, TypeError) as exc:
            raise ModelError("임베딩 응답 형식이 다릅니다") from exc

    def rerank(self, query, texts, top):
        data = self._post(
            "/rerank", self.s.rerank, {"query": query, "documents": texts, "top_n": top}
        )
        try:
            rows = sorted(data["results"], key=lambda r: -r["relevance_score"])
            return [r["index"] for r in rows if 0 <= r["index"] < len(texts)][:top]
        except (KeyError, TypeError) as exc:
            raise ModelError("재정렬 응답 형식이 다릅니다") from exc

    def chat(self, system, user):
        data = self._post(
            "/chat/completions",
            self.s.llm,
            {
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "max_tokens": 2048,
                "temperature": 0,
            },
            base=self.s.llm_url,
        )
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError("답변 응답 형식이 다릅니다") from exc

    def chat_json(self, system, user):
        """JSON으로 답하지 않으면 한 번만 다시 묻는다."""
        for ask in (user, user + "\n\n설명 없이 JSON 하나만 출력한다."):
            text = re.sub(r"<think>.*?</think>", "", self.chat(system, ask), flags=re.S)
            found = re.search(r"\{.*\}", text, re.S)
            try:
                data = json.loads(found.group()) if found else None
            except ValueError:
                data = None
            if isinstance(data, dict):
                return data
        raise ModelError("모델이 JSON으로 답하지 않았습니다")
