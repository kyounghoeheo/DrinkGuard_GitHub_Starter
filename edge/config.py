"""카메라 노트북의 설정. 서버나 NPU를 초기화하지 않고 통신에 필요한 값만 쓴다."""

import os
from pathlib import Path

from dotenv import dotenv_values


def _settings() -> tuple[str, str, int]:
    values = dotenv_values(Path(__file__).resolve().parents[1] / ".env", encoding="utf-8-sig")

    def get(name: str, default: str) -> str:
        return os.environ.get(name, values.get(name)) or default

    return get("CAMERA", "fake"), get("EDGE_KEY", ""), int(get("PORT", "8000"))


CAMERA, EDGE_KEY, PORT = _settings()
