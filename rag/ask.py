"""터미널에서 RAG 시험.

python -m rag.ask "남은 술을 버려도 되나요?"
python -m rag.ask --topic nearby --event mock-03
python -m rag.ask --docs          문서 상태 보기
"""

import argparse
import json

from . import settings as config
from .corpus import read_doc
from .schemas import HelpRequest
from .service import Rag

CASES = config.ROOT / "vision" / "handoff" / "cases.json"


def from_case(case, topic, question=""):
    """비전 cases.json의 한 건을 RAG 입력으로 바꾼다."""
    return HelpRequest(
        topic=topic,
        question=question,
        actions=case["header"]["actions"],
        level=case["mock_phone"]["level"],
        message=case["mock_phone"]["message"],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="?", default="")
    parser.add_argument("--topic", choices=["drank", "report", "nearby", "check"])
    parser.add_argument("--event", help="cases.json의 id. 예) mock-03")
    parser.add_argument("--mode", choices=["improved", "basic", "llm"], default="improved")
    parser.add_argument("--docs", action="store_true")
    opts = parser.parse_args()
    if opts.docs:
        for path in sorted(config.load().docs.glob("*.md")):
            meta, chunks = read_doc(path)
            print(f"{meta['id']}  문단 {len(chunks)}개  [{meta['text']}]  {meta['title']}")
        return
    if not opts.question and not opts.topic:
        parser.error("질문이나 --topic이 필요합니다")
    topic = opts.topic or "question"
    request = HelpRequest(topic=topic, question=opts.question)
    if opts.event:
        cases = {c["id"]: c for c in json.loads(CASES.read_text(encoding="utf-8-sig"))}
        if opts.event not in cases:
            parser.error(f"{opts.event}이(가) 없습니다: {', '.join(cases)}")
        request = from_case(cases[opts.event], topic, opts.question)
    answer, trace = Rag().run(request, opts.mode)
    if answer.observed:
        print("카메라가 본 것:", answer.observed)
    print(f"[{answer.status} · {answer.engine}]", answer.text)
    for n, step in enumerate(answer.steps, 1):
        print(f"  {n}. {step}")
    for s in answer.sources:
        print(f"  출처: {s.org} · {s.title} {s.page}{' (요약본)' if s.summary else ''}")
    print("과정:", " → ".join(trace["path"]))
    for call in trace["calls"]:
        print(f"  {call['model']}  {call['ms']}ms  {'성공' if call['ok'] else call['error']}")


if __name__ == "__main__":
    main()
