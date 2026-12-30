"""시험 질문을 답변 모델만 바꿔 돌린다: run_rag.py 모델이름 [warm]"""
import csv, json, sys, time
from concurrent.futures import ThreadPoolExecutor

from paths import OUT, ROOT
from rag import furiosa, settings
from rag.evaluate import grade
from rag.furiosa import ModelError
from rag.schemas import HelpRequest
from rag.service import Rag

NAMES = {"gemma": "furiosa-ai/gemma-4-31B-it-FP8-block", "exaone": "furiosa-ai/EXAONE-4.5-33B-FP8", "qwen": "furiosa-ai/Qwen3-VL-32B-Instruct"}
key = sys.argv[1]
if key == "exaone":  # 사진 판독과 같은 조건으로, 생각하는 과정을 끈다
    plain = furiosa.Furiosa._post
    def post(self, path, model, body, base=""):
        if path == "/chat/completions":
            body = {**body, "chat_template_kwargs": {"enable_thinking": False}}
        return plain(self, path, model, body, base)
    furiosa.Furiosa._post = post
s = settings.load(); s.llm = NAMES[key]; s.logs = OUT / f"logs_{key}"; s.logs.mkdir(exist_ok=True)
rag = Rag(s)
if len(sys.argv) > 2:
    a, tr = rag.run(HelpRequest(topic="question", question="찝찝한데 남은 술을 버려도 되나요?"))
    print(a.status, a.engine, a.text[:80], tr["path"], [c["ms"] for c in tr["calls"]]); sys.exit()
data = ROOT / "rag" / "data"
items = [(n, q) for n in ("questions", "questions_new", "questions_added") for q in json.loads((data / f"{n}.json").read_text(encoding="utf-8"))]

def one(job):
    name, item = job
    t = time.perf_counter()
    try:
        a, tr = rag.run(HelpRequest(topic="question", question=item["q"]))
        calls = tr["calls"]
        return dict(묶음=name, 질문=item["q"], 맞음=int(grade(a, item["docs"])), 근거있는질문=int(bool(item["docs"])), 상태=a.status, 방식=a.engine,
                    ms=round((time.perf_counter() - t) * 1000), 답변모델ms=sum(c["ms"] for c in calls if c["path"] == "/chat/completions"),
                    답변모델호출=sum(c["path"] == "/chat/completions" for c in calls), 단계=" ".join(tr["path"]), 문제=tr.get("problem", ""), 오류=tr.get("error", ""),
                    기대출처=" ".join(item["docs"]), 실제출처=" ".join(dict.fromkeys(x.doc_id for x in a.sources)), 답변=" / ".join([a.text, *a.steps]))
    except ModelError as e:
        return dict(묶음=name, 질문=item["q"], 맞음=0, 근거있는질문=int(bool(item["docs"])), 상태=f"실패 {e}", ms=round((time.perf_counter() - t) * 1000))

with ThreadPoolExecutor(2) as pool:
    rows = list(pool.map(one, items))
fields = list(dict.fromkeys(k for r in rows for k in r))
with open(OUT / f"rag_{key}.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fields); w.writeheader(); w.writerows(rows)
print("끝", key, sum(r["맞음"] for r in rows), len(rows))
