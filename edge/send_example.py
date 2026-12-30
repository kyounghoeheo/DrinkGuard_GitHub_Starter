"""비전 없이 서버와 주고받기만 해 보는 예제. 실제로 비전을 잇는 프로그램은 app.py다.

    서버의 .env에 CAMERA=real을 적고 서버를 켠 다음
    uv run edge/send_example.py                              서버와 같은 컴퓨터일 때
    uv run edge/send_example.py http://192.168.0.10:8000     서버가 다른 컴퓨터일 때 (양쪽 .env에 같은 EDGE_KEY)

휴대폰에서 '자리 비움'을 누르면 3초 뒤에 "잔이 옮겨졌어요" 알림이 간다.
"""

import base64
import sys
import time
from functools import partial
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from edge import link  # noqa: E402

call = partial(link.call, sys.argv[1] if len(sys.argv) > 1 else link.SERVER)


def send(kind: str, started_at: float, jpegs: list[bytes] = (), offsets_ms: list[int] = ()) -> dict:
    """jpegs: 시간순 6장. OpenCV라면 cv2.imencode(".jpg", 이미지)[1].tobytes()
    offsets_ms: 사진마다 손이 다가온 때부터 몇 밀리초 뒤인지. 예: [-400, -170, 0, 140, 320, 560]"""
    frames = [base64.b64encode(jpeg).decode() for jpeg in jpegs]
    return call("events", {"kind": kind, "started_at": started_at, "frames": frames, "offsets_ms": list(offsets_ms)})


def main() -> None:
    session = None
    while True:
        # 1초마다 물어본다. 5초 넘게 묻지 않으면 서버가 카메라가 꺼진 것으로 보고 손님에게 알린다.
        state = call("state")
        if state["session"] != session:
            session = state["session"]
            if session is None:
                print("감시 끝. 카메라 영상을 분석하지 않는다.")
            else:
                print("감시 시작. 컵 위치를 새로 잡고 손을 찾기 시작한다.")
                started = time.time()
        if session and started and time.time() - started > 3:
            print("보냄:", send("cup_moved", time.time()))
            # 손이 다가왔을 때는 이렇게 보낸다: send("hand", 손이_다가온_시각, 이미지_6장, 찍힌_때_6개)
            started = None
        time.sleep(1)


if __name__ == "__main__":
    main()
