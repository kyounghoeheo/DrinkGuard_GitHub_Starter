"""이 폴더의 코드가 함께 쓰는 위치와 API 키. 결과는 깃에 올라가지 않는 outputs/model_compare에 쓴다."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "outputs" / "model_compare"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))

import server.config  # noqa: E402, F401  .env의 퓨리오사 API 키를 읽어 둔다
