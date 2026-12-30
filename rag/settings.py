"""RAG 설정. 프로젝트 폴더의 .env와 환경 변수를 읽는다."""

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_env(path=ROOT / ".env"):
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return {**values, **{k: v for k, v in os.environ.items() if v}}


@dataclass
class RagSettings:
    api_key: str = field(default="", repr=False)
    base_url: str = "https://endpoint.access.furiosa.dev/v1"
    # RNGD 서버에 직접 띄운 답변 모델 주소. SSH 터널을 열면 http://127.0.0.1:8001/v1
    llm_url: str = ""
    llm: str = "furiosa-ai/gemma-4-31B-it-FP8-block"
    embed: str = "furiosa-ai/Qwen3-Embedding-8B"
    rerank: str = "furiosa-ai/Qwen3-Reranker-8B"
    deadline: float = 25  # 답변 하나에 쓰는 전체 시간(초)
    docs: Path = ROOT / "rag" / "docs"
    index: Path = ROOT / "rag" / ".index"
    logs: Path = ROOT / "logs"


def load():
    env, base = read_env(), RagSettings()
    return RagSettings(
        api_key=env.get("FURIOSA_API_KEY", ""),
        base_url=(env.get("FURIOSA_BASE_URL") or base.base_url).rstrip("/"),
        llm_url=env.get("RAG_LLM_URL", "").rstrip("/"),
        llm=env.get("RAG_LLM") or base.llm,
        embed=env.get("RAG_EMBED") or base.embed,
        rerank=env.get("RAG_RERANK") or base.rerank,
        deadline=float(env.get("RAG_DEADLINE") or base.deadline),
    )
