"""사진 판독을 동시에 1·2·4개 보낼 때 하나하나가 얼마나 걸리는지. 팀 기획서 06번에 적은 시험."""
import csv, json, statistics as st, time
from concurrent.futures import ThreadPoolExecutor

from paths import OUT
from ai.client import chat
from ai.prompt import prompt
from ai.schema import parse
sets = [x for s in json.load(open(OUT / "scenes.json")) for x in s["sets"]]
rows, i = [], 0
def one(x):
    t = time.perf_counter()
    try: parse(chat(prompt(x["offsets"]), x["images"])); ok = 1
    except Exception as e: ok = 0; print(type(e).__name__, e)
    return round((time.perf_counter() - t) * 1000), ok
for n in (1, 2, 4):
    got = []
    with ThreadPoolExecutor(n) as pool:
        for turn in range(10):
            batch = [sets[(i + k) % len(sets)] for k in range(n)]; i += n
            got += list(pool.map(one, batch))
    ms = [m for m, _ in got]
    rows += [(n, m, ok) for m, ok in got]
    print(f"동시에 {n}개: {len(got)}번, 성공 {sum(o for _, o in got)}, 중앙값 {st.median(ms)/1000:.1f}초, 가장 늦은 것 {max(ms)/1000:.1f}초, 5초 안 {sum(m <= 5000 for m in ms)}", flush=True)
with open(OUT / "load_gemma.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f); w.writerow(["동시 요청 수", "걸린 ms", "성공"]); w.writerows(rows)
