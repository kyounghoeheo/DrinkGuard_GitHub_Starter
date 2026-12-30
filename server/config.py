"""설정. 프로젝트 폴더의 .env에서 읽고, 없으면 여기 적힌 기본값을 쓴다."""

import os
import socket
from pathlib import Path

from dotenv import load_dotenv

from ai.api import KEYFILE, Failure, credential

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", encoding="utf-8-sig")  # 메모장으로 저장해도 읽히게


def _choice(name: str, default: str, *others: str) -> str:
    value = os.getenv(name) or default
    if value not in (default, *others):
        raise SystemExit(f".env의 {name}={value} 는 쓸 수 없어요. {', '.join((default, *others))} 중에서 고르세요.")
    return value


def _share_npu_key() -> str:
    """키를 한 곳에만 적어도 사진 판독(ai/)과 답변(rag/)이 함께 쓰게 한다.

    .env의 FURIOSA_API_KEY, 수업에서 쓴 이름인 RNGD_API_KEY, 키 파일 차례로 찾아 찾은 곳을 돌려준다. 쓸 키가 없으면 빈칸이다.
    """
    found = next((name for name in ("FURIOSA_API_KEY", "RNGD_API_KEY") if os.getenv(name, "").strip()), "")
    os.environ["FURIOSA_API_KEY"] = os.getenv(found, "")  # 비어 있으면 credential()이 키 파일을 읽는다
    try:
        os.environ["FURIOSA_API_KEY"] = credential()
    except Failure:
        return ""
    return found or KEYFILE.name


NPU_KEY = _share_npu_key()

# 비전과 함께 켤 때는 CAMERA를, 공식 문서에서 찾은 답을 보여 줄 때는 RAG를 real로 바꾼다.
CAMERA = _choice("CAMERA", "fake", "real")  # fake: 조작판이 카메라를 대신한다
RAG = _choice("RAG", "fake", "real")  # fake: 미리 적어 둔 임시 답변을 보여 준다

# 1이면 112·119 버튼이 실제 전화로 연결된다. 시연 중 잘못 거는 일을 막으려고 꺼 두었다.
REAL_CALLS = _choice("REAL_CALLS", "0", "1") == "1"

PORT = int(os.getenv("PORT") or 8000)
PUBLIC_URL = (os.getenv("PUBLIC_URL") or "").rstrip("/")  # 비워 두면 같은 와이파이 주소를 찾아 쓴다
# 1이면 와이파이가 달라도 열리는 인터넷 주소를 만들어 PUBLIC_URL에 넣는다(tunnel.py). 만드는 동안 PUBLIC_URL은 None이다.
TUNNEL = _choice("TUNNEL", "0", "1") == "1"
EDGE_KEY = os.getenv("EDGE_KEY") or ""  # 카메라 노트북이 서버와 다른 컴퓨터일 때만 필요하다
DB_PATH = Path(os.getenv("DB_PATH") or ROOT / "data" / "guard.db")

TABLES = ("T1",)  # MVP는 테이블 하나만 지켜본다
PHOTO_MINUTES = 30  # 알림 사진을 돌아온 뒤 몇 분까지 두는지. 화면에 적힌 시간도 이 값을 따라간다
CAMERA_TIMEOUT_S = 5  # 노트북 신호가 이만큼 끊기면 '관찰 불가'로 알린다
VLM_TIMEOUT_S = 15  # 사진 판독을 기다리는 시간. 넘으면 한 번 더 부른다
REPORT_TIMEOUT_S = 6  # 신고 문장을 기다리는 시간. 넘으면 휴대폰에 이미 보인 문장을 그대로 쓴다
# 답변을 기다리는 시간. 넘으면 112·119 버튼만 보여 준다. rag/는 25초가 지나면 문단이라도 돌려주므로 그보다 길게 둔다.
RAG_TIMEOUT_S = 28


def phone_url(table_id: str) -> str | None:
    """QR에 넣을 주소. 휴대폰에서 열려야 하므로 localhost는 쓸 수 없다. 인터넷 주소를 만드는 중이면 None."""
    if PUBLIC_URL is None:
        return None
    return f"{PUBLIC_URL or f'http://{_wifi_ip()}:{PORT}'}/t/{table_id}"


def _wifi_ip() -> str:
    # 실제로 보내지는 않고, 바깥으로 나갈 때 쓰는 내 주소만 알아낸다.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.254.254.254", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"
