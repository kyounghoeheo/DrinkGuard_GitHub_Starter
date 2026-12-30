"""휴대폰과 카메라 없이 NPU로 하는 일만 차례로 확인한다: uv run check.py

사진 판독(구본준)과 답변(허경회)이 이 컴퓨터에서 되는지, 안 되면 어디서 막혔는지 알려 준다.
사진은 비전의 모의 입력(그림)을 쓴다. 부른 기록은 조작판의 ‘NPU 호출’ 표에 남는다.
"""

import time
from pathlib import Path
from tempfile import TemporaryDirectory

from ai.client import KEYFILE, MODEL, Failure, request
from edge.signals import hand_event
from rag.schemas import HelpRequest
from server import answers, config, rules, vlm

# (오류에 들어 있는 말, 할 일). 같은 까닭도 ai/와 rag/가 적는 말이 다르다.
WHY = (
    (("missing_key", "키 없음"), f"키가 없어요. .env의 FURIOSA_API_KEY에 적거나 {KEYFILE.name} 파일을 이 폴더에 두세요."),
    (("invalid_key",), "키에 빈칸이나 한글이 섞여 있어요. 키를 다시 복사해 넣으세요."),
    (("401",), "키가 틀렸거나 기간이 끝났어요."),
    (("403",), "이 키로는 쓸 수 없는 모델이거나, 접속이 막혔어요."),
    (("404",), "모델 이름이 달라졌어요."),
    (("429",), "너무 많이 불렀어요. 잠시 뒤에 다시 해 보세요."),
    (("connection_error", "ConnectError"), "퓨리오사 서버에 닿지 못했어요. 인터넷을 확인하고, 학교나 카페 와이파이라면 휴대폰 핫스팟으로 해 보세요."),
    (("http_5", "HTTP 5", "Timeout", "제한 시간"), "퓨리오사 서버가 답을 못 하고 있어요. 잠시 뒤에 다시 해 보세요."),
    (("invalid_result", "response", "token_limit"), "NPU가 답은 했는데 정해진 형식이 아니었어요. 한 번 더 해 보고, 계속 이러면 구본준에게 알려 주세요."),
)


def main() -> None:
    steps = [("퓨리오사 연결", connect), ("얼굴 검사", check_faces), ("사진 판독", read_photos), ("답변", answer)]
    failed = [name for name, step in steps if not run(name, step)]
    print(f"\n안 되는 것: {', '.join(failed)}" if failed else "\n모두 돼요. 이제 서버와 비전을 켜면 돼요.")
    raise SystemExit(bool(failed))


def run(name, step) -> bool:
    started = time.perf_counter()
    try:
        found = step()
        print(f"O {name} ({time.perf_counter() - started:.1f}초): {found}", flush=True)
        return True
    except Exception as e:
        todo = next((f"\n  {todo}" for words, todo in WHY if any(word in str(e) for word in words)), "")
        print(f"X {name}: {type(e).__name__} {e}{todo}", flush=True)
        return False


def connect() -> str:
    if MODEL not in [model["id"] for model in request("/models")["data"]]:
        raise Failure(f"모델 목록에 {MODEL}이 없어요")
    return f"키가 맞고 {MODEL}을 쓸 수 있어요"


def check_faces() -> str:
    vlm._shows_a_face(demo_photos()["frames"])
    return "카메라 사진을 보내기 전에 얼굴이 있는지 볼 수 있어요"


def read_photos() -> str:
    event = demo_photos()
    seen = vlm.read_frames(event["frames"], event["offsets_ms"], event["simulated"])
    notice = rules.NOTICES[rules.judge("hand", seen, event["signals"])]
    return f"집었다 놓는 손 그림 6장 → {seen.action}, {notice.level} “{notice.title}”\n  근거: {seen.reason}"


def answer() -> str:
    reply, trace = answers.answer(HelpRequest(topic="report", message=rules.NOTICES["put_in"].title))
    if reply.engine != "npu":
        raise RuntimeError(f"NPU가 답을 쓰지 못했어요({trace.get('error') or trace.get('problem') or '키 없음'})")
    lines = [f"“신고하고 싶어요” → {reply.text}", *(f"  {n}. {step}" for n, step in enumerate(reply.steps, 1))]
    return "\n".join([*lines, *(f"  출처: {org}" for org in dict.fromkeys(s.org for s in reply.sources))])


def demo_photos() -> dict:
    """비전의 모의 입력에서 집었다 놓는 장면을 골라, 카메라가 보낼 때와 똑같은 신호로 만든다."""
    from vision.demo import illustrated, sample
    from vision.packet import Packets
    from vision.state import Limits, Monitor

    photos, monitor = [], Monitor()
    with TemporaryDirectory() as folder:
        packets = Packets(Path(folder), "SIMULATED", sink=photos.append)
        for i in range(60, 120):  # 1초에 15장씩, 4초부터 8초까지
            frame, cups, hands = sample(i / 15, True)
            item, _ = monitor.step(frame.shape, cups, hands, i / 15, Limits(), frame)
            if monitor.locked or monitor.arm(frame, item):
                packets.update(i / 15, illustrated(frame, hands, i / 15), item, bool(hands))
        packets.close()
    events = [hand_event(wire, time.time()) for wire in photos]
    return next(event for event in events if "DROP" in event["signals"])


if __name__ == "__main__":
    print("NPU 키를 찾은 곳:", config.NPU_KEY or "없음")
    main()
