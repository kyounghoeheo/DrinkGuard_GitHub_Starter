"""키를 넣은 뒤 모델 연결을 차례로 점검한다: python -m rag.check

임베딩 → 재정렬 → 답변 모델(JSON) → 질문 세 개. 키 값은 화면에 찍지 않는다.
"""

import sys

import httpx

from . import settings as config
from .furiosa import Furiosa, ModelError
from .schemas import HelpRequest
from .service import Rag

HINTS = {
    "HTTP 401": "키가 틀렸습니다. .env의 FURIOSA_API_KEY를 다시 확인하세요.",
    "HTTP 403": "이 키로 쓸 수 없는 모델이거나 접근이 막혔습니다.",
    "HTTP 404": "모델 이름이나 주소가 다릅니다. .env의 RAG_ 값과 FURIOSA_BASE_URL을 확인하세요.",
    "HTTP 429": "호출이 너무 많습니다. 잠시 뒤 다시 해 보세요.",
    "ConnectError": "서버에 연결하지 못했습니다. 인터넷, RNGD를 쓴다면 SSH 터널을 확인하세요.",
}
QUESTIONS = [
    ("찝찝한데 남은 술을 버려도 되나요?", "ok"),
    ("의심 가는 사람이 옆에 있어서 말로 신고하기 어려워요.", "ok"),
    ("무슨 약을 넣은 거예요?", "no_evidence"),
]


def embedding(api):
    size = len(api.embed(["남은 술 보관"])[0])
    return f"숫자 {size}개"


def reranking(api):
    texts = ["오늘의 날씨는 맑습니다.", "마시던 음료와 술잔은 증거로 보존한다."]
    if api.rerank("남은 술을 버려도 되나요?", texts, 2)[:1] != [1]:
        raise ModelError("관련 있는 문단이 1등이 아닙니다")
    return "관련 문단이 1등"


def writing(api):
    reply = api.chat_json('JSON만 출력한다: {"ok": true}', "연결 확인")
    return f"JSON 답변 {reply}"


def check(rag):
    """모두 통과하면 True."""
    s = rag.settings
    if not s.api_key:
        print("X 키가 없습니다. .env의 FURIOSA_API_KEY= 뒤에 적고 다시 실행하세요.")
        return False
    good = True
    for name, model, step in [
        ("임베딩", s.embed, embedding),
        ("재정렬", s.rerank, reranking),
        ("답변 모델", s.llm, writing),
    ]:
        api = Furiosa(s, rag.http)
        try:
            print(f"O {name} ({model}): {step(api)}, {api.calls[-1]['ms']}ms")
        except ModelError as exc:
            good = False
            print(f"X {name} ({model}): {exc}\n  {HINTS.get(str(exc), '')}")
    if not good:
        return False
    for question, expected in QUESTIONS:
        answer, trace = rag.run(HelpRequest(topic="question", question=question))
        passed = answer.status == expected and (
            expected != "ok" or answer.engine == "npu"
        )
        good &= passed
        print(f"\n{'O' if passed else 'X'} 질문: {question}")
        print("  답변:", answer.text or "확인할 수 없음")
        for step in answer.steps:
            print("   -", step)
        for title in dict.fromkeys(f"{s.org} · {s.title}" for s in answer.sources):
            print("  출처:", title)
        if answer.engine == "fallback":
            why = trace.get("problem") or trace.get("error")
            print("  모델 문장 대신 문단을 보여 줬습니다. 이유:", why)
        print(f"  모델 호출 {len(trace['calls'])}번, {sum(c['ms'] for c in trace['calls'])}ms")
    print("\n모두 통과했습니다." if good else "\nX 표시를 확인하세요.")
    return good


if __name__ == "__main__":
    try:
        rag = Rag(config.load())
        passed = check(rag)
        # 2는 키가 없다는 뜻. rag_check.bat이 .env를 열어 준다.
        sys.exit(0 if passed else 1 if rag.settings.api_key else 2)
    except httpx.InvalidURL:
        sys.exit("X 주소 형식이 틀렸습니다. .env의 FURIOSA_BASE_URL을 확인하세요.")
