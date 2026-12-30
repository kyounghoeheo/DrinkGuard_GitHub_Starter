"""같은 사진을, 어느 모델에도 맞춰 다듬지 않은 짧은 지시문으로 보낸다: run_vlm_neutral.py 모델이름"""
import csv, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor

from paths import OUT
from ai import client
NAMES = {"gemma": client.MODEL, "exaone": client.EXAONE, "qwen": "furiosa-ai/Qwen3-VL-32B-Instruct"}
client.MODELS["qwen"] = NAMES["qwen"]
ASK = """사진 6장은 컵 하나를 약 1초 동안 차례로 찍은 것이다. 이 1초 동안 일어난 일을 하나만 고른다.
put: 손가락을 벌려 컵 안에 무언가를 떨어뜨렸거나, 다른 용기를 기울여 부었다.
pass: 손이 컵 위로 다가왔거나 지나갔지만 넣지는 않았다.
cover: 손이 컵 입구를 가렸다.
none: 손이 없고 아무 일도 없었다.
JSON 하나만 출력한다: {"action": "put/pass/cover/none 중 하나", "reason": "한 문장"}"""
key = sys.argv[1]
scenes = json.load(open(OUT / "scenes.json"))
jobs = [(s, k, x) for s in scenes for k, x in enumerate(s["sets"], 1)]

def one(job):
    s, k, x = job
    t, action, reason, error = time.perf_counter(), "", "", ""
    try:
        text = client.chat(ASK, x["images"], model=NAMES[key])
        d = json.loads(re.search(r"\{.*\}", text, re.S).group())
        action, reason = d["action"], d["reason"]
    except Exception as e:
        error = f"{type(e).__name__} {e}"[:200]
    return [s["name"], s["kind"], "빠르게" if s["fast"] else "보통", k, " ".join(x["signals"]), key, action, "L2" if action == "put" else ("L1" if action in ("pass", "cover") else "L0"), "", round((time.perf_counter() - t) * 1000), reason, error, "짧은 지시문"]

with ThreadPoolExecutor(2) as pool:
    rows = list(pool.map(one, jobs))
with open(OUT / f"neutral_{key}.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["장면", "종류", "빠르기", "묶음", "비전 신호", "모델", "본 것", "등급", "휴대폰 문구", "걸린 ms", "근거", "오류", "지시문"])
    w.writerows(rows)
print("끝", key)
