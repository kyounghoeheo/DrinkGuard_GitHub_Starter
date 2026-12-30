"""시험 질문으로 채점: python -m rag.evaluate [--set demo|dev|new] [--mode improved|basic|llm|all]

demo 시연 5개 / dev 만들며 쓴 20개 / new 따로 만든 20개. all은 세 방식을 차례로 돌려 이름을 가린 채점표도 만든다.

출처 일치만 자동으로 센다. 답변 내용이 맞는지는 저장된 표를 보고 사람이 채점한다.
"""

import argparse
import csv
import json
import random
from datetime import datetime
from pathlib import Path
from time import perf_counter

from .furiosa import ModelError
from .schemas import HelpRequest
from .service import Rag

DATA = Path(__file__).parent / "data"
SETS = {
    "demo": DATA / "questions_demo.json",
    "dev": DATA / "questions.json",
    "new": DATA / "questions_new.json",
}
MODES = ["llm", "basic", "improved"]


def grade(answer, docs):
    if not docs:
        return answer.status == "no_evidence"
    cited = {s.doc_id for s in answer.sources}
    return answer.status == "ok" and bool(cited & set(docs))


def evaluate(rag, mode="improved", path=SETS["dev"]):
    rows = []
    for item in json.loads(path.read_text(encoding="utf-8")):
        start = perf_counter()
        try:
            answer, _ = rag.run(HelpRequest(topic="question", question=item["q"]), mode)
        except ModelError as exc:
            rows.append(
                {
                    "질문": item["q"],
                    "맞음": False,
                    "근거 있는 질문": bool(item["docs"]),
                    "상태": f"실패 {exc}",
                }
            )
            continue
        rows.append(
            {
                "질문": item["q"],
                "맞음": grade(answer, item["docs"]),
                "근거 있는 질문": bool(item["docs"]),
                "상태": answer.status,
                "방식": answer.engine,
                "기대 출처": " ".join(item["docs"]),
                "실제 출처": " ".join(dict.fromkeys(s.doc_id for s in answer.sources)),
                "답변": " / ".join([answer.text, *answer.steps]),
                "ms": round((perf_counter() - start) * 1000),
                "내용 채점(사람)": "",
            }
        )
    return rows


def save(path, rows):
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
    print("저장:", path)


def blind(results, seed=5):
    """세 방식의 답을 질문마다 섞어 이름을 가린 채점표와 정답지를 만든다."""
    order, sheet, key = random.Random(seed), [], []
    for rows in zip(*results.values()):
        modes = list(zip(results, rows))
        order.shuffle(modes)
        for name, (mode, row) in zip("가나다", modes):
            sheet.append(
                {
                    "질문": row["질문"],
                    "답": name,
                    "답변": row.get("답변") or "확인할 수 없음",
                    "내용이 맞음(1/0)": "",
                    "메모": "",
                }
            )
            key.append({"질문": row["질문"], "답": name, "방식": mode})
    return sheet, key


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=[*MODES, "all"], default="improved")
    parser.add_argument("--set", choices=SETS, default="dev", dest="name")
    opts = parser.parse_args()
    rag = Rag()
    if opts.mode != "improved" and not rag.settings.api_key:
        parser.error("이 비교에는 .env의 FURIOSA_API_KEY가 필요합니다")
    rag.settings.logs.mkdir(exist_ok=True)
    stamp = f"{opts.name}_{datetime.now():%m%d_%H%M%S}"
    results = {}
    for mode in MODES if opts.mode == "all" else [opts.mode]:
        rows = results[mode] = evaluate(rag, mode, SETS[opts.name])
        for row in rows:
            print("O" if row["맞음"] else "X", row["질문"], "→", row.get("실제 출처") or row["상태"])
        known = [r for r in rows if r["근거 있는 질문"]]
        unknown = [r for r in rows if not r["근거 있는 질문"]]
        print(
            f"\n{mode}: {sum(r['맞음'] for r in rows)}/{len(rows)}"
            f" (출처 일치 {sum(r['맞음'] for r in known)}/{len(known)},"
            f" 근거 없음 안내 {sum(r['맞음'] for r in unknown)}/{len(unknown)})"
        )
        if not rag.settings.api_key:
            print("키가 없어 모델 없이 문단만 찾은 결과입니다. 답변 품질 점수가 아닙니다.")
        save(rag.settings.logs / f"eval_{mode}_{stamp}.csv", rows)
    if len(results) > 1:
        sheet, key = blind(results)
        save(rag.settings.logs / f"채점표_{stamp}.csv", sheet)
        save(rag.settings.logs / f"정답지_{stamp}.csv", key)


if __name__ == "__main__":
    main()
