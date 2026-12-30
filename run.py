"""서버 켜기: uv run run.py"""

import uvicorn

from server import config, tunnel

if __name__ == "__main__":
    here = f"http://127.0.0.1:{config.PORT}"
    internet = tunnel.start() if config.TUNNEL else None
    print(f"""
조작판 (이 컴퓨터에서)   {here}/dev
테이블 QR (이 컴퓨터에서) {here}/table/T1
손님 휴대폰              {config.phone_url("T1") or "인터넷 주소를 만드는 중이에요. 30초쯤 걸려요."}

카메라 {config.CAMERA} / RAG {config.RAG} / NPU 키 {config.NPU_KEY or "없음"} / 끄려면 Ctrl+C
""")
    try:
        uvicorn.run(
            "server.main:app",
            host="0.0.0.0",  # 같은 와이파이의 휴대폰이 들어올 수 있게
            port=config.PORT,
            access_log=False,
            timeout_graceful_shutdown=1,  # 열려 있는 휴대폰 화면을 기다리지 않고 끈다
        )
    finally:
        if internet:
            internet.stop()
