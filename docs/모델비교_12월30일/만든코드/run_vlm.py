"""새 그림 장면을 모델 하나에 차례로 보낸다: run_vlm.py 모델이름 [scenes.json] [결과.csv]"""
import csv, json, sys, time

from paths import OUT
from ai import client
from ai.prompt import VERSION, prompt
from ai.schema import parse
from server import rules
from server.models import Observation

NAMES = {"gemma": client.MODEL, "exaone": client.EXAONE, "qwen": "furiosa-ai/Qwen3-VL-32B-Instruct"}
client.MODELS["qwen"] = NAMES["qwen"]
key = sys.argv[1]
scenes = json.load(open(sys.argv[2] if len(sys.argv) > 2 else OUT / "scenes.json"))
out = open(sys.argv[3] if len(sys.argv) > 3 else OUT / f"vlm_{key}.csv", "w", newline="", encoding="utf-8-sig")
w = csv.writer(out)
w.writerow(["장면", "종류", "빠르기", "묶음", "비전 신호", "모델", "본 것", "등급", "휴대폰 문구", "걸린 ms", "근거", "오류", "지시문"])
for s in scenes:
    for k, x in enumerate(s["sets"], 1):
        t, seen, error = time.perf_counter(), None, ""
        try:
            seen = Observation.model_validate(parse(client.chat(prompt(x["offsets"]), x["images"], model=NAMES[key])))
        except Exception as e:
            error = f"{type(e).__name__} {e}"[:200]
        ms = round((time.perf_counter() - t) * 1000)
        n = rules.NOTICES[rules.judge("hand", seen, x["signals"])]
        w.writerow([s["name"], s["kind"], "빠르게" if s["fast"] else "보통", k, " ".join(x["signals"]), NAMES[key].split("/")[-1],
                    seen.action if seen else "", n.level, n.title, ms, seen.reason if seen else "", error, VERSION])
        out.flush()
print("끝", key)
