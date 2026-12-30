"""같은 질문을 문서 없이(llm), 기본 검색(basic)으로도 답하게 한다. 답변 모델은 Gemma."""
import csv, json, sys, time
from concurrent.futures import ThreadPoolExecutor

from paths import OUT, ROOT
from rag import settings
from rag.evaluate import grade
from rag.schemas import HelpRequest
from rag.service import Rag
mode = sys.argv[1]
s = settings.load(); s.logs = OUT / f"logs_{mode}"; s.logs.mkdir(exist_ok=True)
rag = Rag(s); data = ROOT / "rag" / "data"
items = [(n, q) for n in ("questions", "questions_new", "questions_added") for q in json.loads((data / f"{n}.json").read_text(encoding="utf-8"))]
def one(job):
    name, item = job; t = time.perf_counter()
    try:
        a, _ = rag.run(HelpRequest(topic="question", question=item["q"]), mode)
        return dict(묶음=name, 질문=item["q"], 맞음=int(grade(a, item["docs"])), 근거있는질문=int(bool(item["docs"])), 상태=a.status, ms=round((time.perf_counter() - t) * 1000),
                    기대출처=" ".join(item["docs"]), 실제출처=" ".join(dict.fromkeys(x.doc_id for x in a.sources)), 답변=" / ".join([a.text, *a.steps]))
    except Exception as e:
        return dict(묶음=name, 질문=item["q"], 맞음=0, 근거있는질문=int(bool(item["docs"])), 상태=f"실패 {e}", ms=round((time.perf_counter() - t) * 1000), 기대출처="", 실제출처="", 답변="")
with ThreadPoolExecutor(2) as pool: rows = list(pool.map(one, items))
with open(OUT / f"mode_{mode}.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
k = [r for r in rows if r["근거있는질문"]]; u = [r for r in rows if not r["근거있는질문"]]
print(mode, "출처 맞음", sum(r["맞음"] for r in k), len(k), "근거 없음 안내", sum(r["맞음"] for r in u), len(u), "실패", sum(str(r["상태"]).startswith("실패") for r in rows))
