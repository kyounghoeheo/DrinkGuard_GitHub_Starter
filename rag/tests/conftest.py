"""허경회의 tests_server/conftest.py에서 RAG 시험에 필요한 것만 옮겼다."""

import json
from pathlib import Path

import pytest

from rag.settings import RagSettings

ROOT = Path(__file__).resolve().parent.parent.parent
CASES = json.loads((ROOT / "vision/handoff/cases.json").read_text(encoding="utf-8-sig"))


@pytest.fixture
def rag_settings(tmp_path):
    return RagSettings(index=tmp_path / "index", logs=tmp_path / "logs")
