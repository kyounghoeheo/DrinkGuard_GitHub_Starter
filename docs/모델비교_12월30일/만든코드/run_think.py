"""EXAONE의 생각하는 방식을 켜고 장면 일부만 본다. 느린 대신 맞히는지 확인: run_think.py exaone"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor

import requests

from paths import OUT
from ai.client import BASE, EXAONE, MODEL, credential
from ai.prompt import prompt
from ai.schema import parse
which = sys.argv[1]
model = EXAONE if which == "exaone" else MODEL
scenes = json.load(open(OUT / "scenes.json"))
pick = [s for s in scenes if s["name"] in ("02", "06", "10", "14", "17", "18", "21", "22", "25", "26", "33", "37")]

def one(s):
    x = s["sets"][-1]
    parts = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + im}} for im in x["images"]] + [{"type": "text", "text": prompt(x["offsets"])}]
    t = time.perf_counter()
    r = requests.post(BASE + "/chat/completions", headers={"Authorization": "Bearer " + credential()}, timeout=170,
                      json=dict(model=model, temperature=0, max_tokens=8192, messages=[{"role": "user", "content": parts}], chat_template_kwargs={"enable_thinking": True}))
    sec = time.perf_counter() - t
    try:
        c = r.json()["choices"][0]; text = (c["message"]["content"] or "").rsplit("</think>", 1)[-1].strip()
        d = parse(text); out = (d["action"], d["level"])
    except Exception as e:
        out = (f"{type(e).__name__} {str(e)[:60]}", c.get("finish_reason") if r.ok else r.status_code)
    use = r.json().get("usage", {}) if r.ok else {}
    return s["name"], s["kind"], *out, round(sec, 1), use.get("completion_tokens")
with ThreadPoolExecutor(3) as pool:
    for row in pool.map(one, pick):
        print(*row, sep=" | ", flush=True)
