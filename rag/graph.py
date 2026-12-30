"""LangGraph 흐름.

    guard → search → rerank → judge ─충분→ generate → verify → 끝
                ↑                └부족→ rewrite (최대 2회)      └실패→ 문단 그대로
                └───────────────────────┘

검사에 걸리면 이유를 알려 주고 한 번만 다시 쓰게 한다. 그래도 걸리면 문단을 그대로 보여 준다.
앞서 물은 말이 있으면 guard에서 이번 질문을 혼자서도 뜻이 통하게 고쳐 쓴다.

키가 없으면 rerank·judge·generate·verify가 모델 대신 규칙으로 움직인다.
mode: improved 전체 흐름 / basic 임베딩 검색 3개로 바로 생성 / llm 문서 없이 생성(비교용)
"""

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import guard, prompts

MAX_REWRITE = 2
REDO_SECONDS = 8  # 이만큼 남아 있을 때만 답변을 다시 쓴다
# 키 없는 모드에서 근거로 인정하는 BM25 점수. rag/data/questions.json으로 맞춘 값이다.
MIN_SCORE = 4.0
# 키 없는 모드에서 검색어에 덧붙이는 비슷한 말
SYNONYMS = {
    "마셔도": "마시던 음료 술잔 버리지 말고 보관",
    "버려": "음료 술잔 그대로 보관",
    "버리": "음료 술잔 그대로 보관",
    "치워": "음료 술잔 그대로 보관",
    "남은 술": "마시던 음료 보관",
    "신고하": "즉시 112에 신고",
    "병원": "병원 응급실에 직접 신고",
    "숨": "응급환자 119 신고",
    "정신": "응급환자 119 신고",
    "토하": "응급환자 119 신고",
    "쓰러": "응급환자 119 신고",
    "의식": "응급환자 환자의 상태 119",
    "몰래": "말로 신고하기 어려우면 숫자 버튼",
    "조용": "말로 신고하기 어려우면 숫자 버튼",
    "소리": "말로 신고하기 어려우면 숫자 버튼",
    "어딘지": "주소를 모를 때 자신의 위치를 모르거나",
    "들키": "말로 신고하기 어려우면 비밀 채팅",
    "검사": "혈액 소변 채취",
    "씻": "소변 몸을 씻지 않은 상태 채취",
}


class State(TypedDict, total=False):
    question: str
    history: list  # 앞서 물은 말
    query: str
    tags: tuple
    observed: str
    mode: str
    api: Any  # Furiosa 또는 None(키 없음)
    found: list  # 문단 번호
    enough: bool
    tries: int
    redo: int  # 답변을 다시 쓴 횟수
    problem: str  # 검사에서 걸린 이유
    again: bool
    text: str
    steps: list
    used: list
    path: list  # 지나온 단계. 시험과 발표용


def build(search):
    chunks = search.chunks

    def pick(indexes):
        return [chunks[i] for i in indexes]

    def by_ids(ids, allowed):
        ids = {str(i).strip("[] ") for i in ids} if isinstance(ids, list) else set()
        return [i for i in allowed if chunks[i].id in ids]

    def pin(ranked, tags):
        """버튼의 핵심 문단을 맨 앞에 넣는다."""
        pinned = prompts.PINNED.get(tags, ())
        first = [i for i, c in enumerate(chunks) if c.id in pinned]
        return list(dict.fromkeys([*first, *ranked]))

    def went(state, name):
        return [*state.get("path", []), name]

    def check_question(state):
        question, query, api = state["question"], state["query"], state["api"]
        blocked = not state["tags"] and guard.unknowable(question)
        if api and state["history"] and not blocked and state["mode"] == "improved":
            reply = api.chat_json(
                prompts.FOLLOW, prompts.follow(state["history"], question)
            )
            question = query = str(reply.get("question") or question)[:300]
            blocked = guard.unknowable(question)
        if not api and not state["tags"]:
            extra = [v for k, v in SYNONYMS.items() if k in question]
            query = " ".join([query, *extra])
        return {
            "path": went(state, "guard"),
            "question": question,
            "query": query,
            "tries": 0,
            "redo": 0,
            "problem": "",
            "enough": not blocked,
            "found": [],
            "used": [],
            "text": "",
            "steps": [],
        }

    def find(state):
        query, api = state["query"], state["api"]
        if state["mode"] == "basic":
            found = search.dense(query, api, 3)
        elif api:
            found = search.hybrid(query, state["tags"], api)
        else:
            scored = search.keyword(query)
            tagged = search.tagged(state["tags"])
            if tagged:
                # 버튼은 상황 이름표가 붙은 문단만 쓰고, 순서만 검색 점수로 정한다.
                order = {i: s for i, s in scored}
                found = sorted(dict.fromkeys(tagged), key=lambda i: -order.get(i, 0))
            else:
                best = scored[0][1] if scored else 0
                found = [
                    i for i, s in scored if s >= max(MIN_SCORE, best * 0.6)
                ]
        return {"path": went(state, "search"), "found": found}

    def rerank(state):
        found, api = state["found"], state["api"]
        if api and found:
            texts = [chunks[i].search_text for i in found]
            found = [found[k] for k in api.rerank(state["query"], texts, len(texts))]
        if state["tags"]:
            found = pin(found, state["tags"])
        return {"path": went(state, "rerank"), "found": found[:3]}

    def judge(state):
        found, api = state["found"], state["api"]
        if api and found:
            reply = api.chat_json(
                prompts.JUDGE, prompts.ask(state["question"], pick(found))
            )
            kept = by_ids(reply.get("ids"), found)
            found = kept if reply.get("enough") is True else []
        return {
            "path": went(state, "judge"),
            "enough": bool(found),
            "found": found,
            "used": found,
        }

    def rewrite(state):
        tried = f"{state['question']}\n(이미 써 본 검색어: {state['query']})"
        reply = state["api"].chat_json(prompts.REWRITE, prompts.ask(tried, []))
        return {
            "path": went(state, "rewrite"),
            "query": str(reply.get("query") or state["query"])[:300],
            "tries": state["tries"] + 1,
        }

    def quote(state):
        """모델 문장 없이 찾은 문단을 그대로 보여 준다."""
        used = state["used"]
        return {
            "path": went(state, "quote"),
            "text": "공식 문서에서 찾은 내용이에요.",
            "steps": [chunks[i].text for i in used],
        }

    def generate(state):
        api = state["api"]
        if state["mode"] == "llm":
            reply = api.chat_json(
                prompts.LLM_ONLY, prompts.ask(state["question"], [], state["observed"])
            )
            used = []
        else:
            allowed = state["used"] or state["found"]
            user = prompts.ask(state["question"], pick(allowed), state["observed"])
            if state["problem"]:
                user += (
                    f"\n\n방금 쓴 답은 검사에 걸렸다: {state['problem']}\n"
                    "그 부분을 빼고 문단에 있는 내용으로만 다시 쓴다."
                )
            reply = api.chat_json(prompts.GENERATE, user)
            used = by_ids(reply.get("ids"), allowed)
        steps = reply.get("steps")
        return {
            "path": went(state, "generate"),
            "text": str(reply.get("text") or ""),
            "steps": [str(s) for s in steps][:4] if isinstance(steps, list) else [],
            "used": used,
            "enough": bool(used) or state["mode"] == "llm",
        }

    def verify(state):
        cited = pick(state["used"])
        if not cited or not state["text"]:
            problem = "근거 문단 번호나 답변이 비어 있음"
        else:
            problem = guard.problem(state["text"], state["steps"], cited)
        if not problem:
            body = "\n".join([state["text"], *state["steps"]])
            reply = state["api"].chat_json(
                prompts.VERIFY,
                f"<문단>\n{prompts.passages(cited)}\n</문단>\n\n<답변>\n{body}\n</답변>",
            )
            if reply.get("grounded") is not True:
                problem = str(reply.get("problem") or "문단에 없는 내용")[:200]
        # 판정을 통과한 근거는 있으므로, 실패하면 그 문단을 그대로 보여 준다.
        used = state["used"] or state["found"]
        again = bool(
            problem and not state["redo"] and state["api"].left() > REDO_SECONDS
        )
        return {
            "path": went(state, "verify"),
            "enough": not problem,
            "problem": problem,
            "redo": state["redo"] + 1 if problem else state["redo"],
            "again": again,
            "used": state["found"] if again else used,
        }

    def after_verify(state):
        if state["enough"]:
            return END
        return "generate" if state["again"] else "quote"

    def after_guard(state):
        if state["mode"] == "llm":
            return "generate"
        return "search" if state["enough"] else END

    def after_judge(state):
        if state["enough"]:
            return "generate" if state["api"] else "quote"
        again = state["api"] and state["tries"] < MAX_REWRITE
        return "rewrite" if again else END

    g = StateGraph(State)
    for name, node in {
        "guard": check_question,
        "search": find,
        "rerank": rerank,
        "judge": judge,
        "rewrite": rewrite,
        "generate": generate,
        "verify": verify,
        "quote": quote,
    }.items():
        g.add_node(name, node)
    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["search", "generate", END])
    g.add_conditional_edges(
        "search",
        lambda s: "generate" if s["mode"] == "basic" else "rerank",
        ["generate", "rerank"],
    )
    g.add_edge("rerank", "judge")
    g.add_conditional_edges("judge", after_judge, ["generate", "quote", "rewrite", END])
    g.add_edge("rewrite", "search")
    g.add_conditional_edges(
        "generate",
        lambda s: "verify" if s["mode"] == "improved" else END,
        ["verify", END],
    )
    g.add_conditional_edges("verify", after_verify, ["generate", "quote", END])
    g.add_edge("quote", END)
    return g.compile()
