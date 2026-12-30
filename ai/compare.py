"""Paired synthetic cases. Expected labels stay local."""
import base64
import csv
import json
from statistics import mean, median
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import cv2
import numpy as np

from vision.demo import illustrated, sample
from vision.packet import Packets
from vision.state import Monitor, Limits
from .client import chat, MODELS, Failure
from .history import ROOT, cell
from .prompt import VERSION, prompt
from .schema import LABELS, parse


def cases():
    with TemporaryDirectory() as tmp:
        packets = []
        monitor = Monitor()
        f, c, h = sample(0, True)
        if not monitor.arm(f, monitor.step(f.shape, c, h, 0, Limits())[0]):
            raise RuntimeError("Demo lock failed")
        p = Packets(Path(tmp), "SIMULATED", sink=lambda s: packets.append(json.loads(s)))
        for i in range(180):
            t = i / 15
            f, c, h = sample(t, True)
            reading, _ = monitor.step(f.shape, c, h, t, Limits(), f)
            p.update(t, illustrated(f, h, t), reading, bool(h))
        p.close()
    expected = [("tip1","TIP"), ("tip2","TIP"), ("drop","DROP_LIKE"), ("pour","POUR_LIKE")]
    for (name, action), data in zip(expected, packets, strict=True):
        yield name, action, data["offset_ms"], data["images"]
    for name, action in [("still", "CLEAR"), ("move","MOVE"),
                         ("cover","COVER"), ("dark","UNOBSERVABLE")]:
        images = []
        for i in range(6):
            frame = sample(0, True)[0][95:525, 175:785].copy()
            if name == "move":
                frame = cv2.warpAffine(frame, np.float32([[1,0,34*i],[0,1,0]]),
                                       (610,430), borderMode=cv2.BORDER_REPLICATE)
            if name == "dark":
                frame.fill(0)
            if name == "cover" and i >= 2:
                cv2.rectangle(frame, (180,80), (425,200), (160,168,210), -1)
            im = cv2.resize(frame,(384,271),interpolation=cv2.INTER_AREA)
            images.append(base64.b64encode(cv2.imencode(".jpg",im,[cv2.IMWRITE_JPEG_QUALITY,85])[1]).decode())
        yield name, action, [-400,-170,0,140,320,560], images



def summarize(rows):
    for model in MODELS.values():
        group = [r for r in rows if r["model"] == model]
        ok = [r for r in group if r["status"] == "done"]
        times = [int(r["api_ms"]) for r in group]
        yield dict(model=model, total=len(group), valid=len(ok),
                   action_match=sum(int(r["action_match"]) for r in group),
                   level_match=sum(int(r["level_match"]) for r in group),
                   l2_false_positive=sum(r["level"] == "L2" and r["expected_level"] != "L2" for r in ok),
                   l2_missed=sum(r.get("level") != "L2" and r["expected_level"] == "L2" for r in group),
                   mean_ms=round(mean(times),1), median_ms=median(times),
                   valid_mean_ms=round(mean(int(r["api_ms"]) for r in ok),1) if ok else "")


def main():
    root = ROOT / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + "_comparison")
    root.mkdir(parents=True)
    print(root, flush=True)
    rows = []
    with (root / "comparison.csv").open("w", newline="", encoding="utf-8-sig") as out:
        fields = ["case","expected_action","expected_level","model","setting","version","status",
                  "action","level","action_match","level_match","api_ms","error",
                  "reason","evidence_frames","limitation"]
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for i, (name, expected, offsets, images) in enumerate(cases()):
            text = prompt(offsets)
            for key in (["gemma","exaone"] if i % 2 == 0 else ["exaone","gemma"]):
                model = MODELS[key]
                level = LABELS[expected][0]
                row = dict(case=name, expected_action=expected, expected_level=level, model=model,
                           setting="thinking_off" if key == "exaone" else "default",version=VERSION)
                start = monotonic()
                try:
                    result = parse(chat(text, images, model=model))
                    result.pop("message")
                    row.update(result, status="done", action_match=int(result["action"] == expected),
                               level_match=int(result["level"] == level))
                except Failure as exc:
                    row.update(error=str(exc),status="failed",action_match=0,level_match=0)
                row["api_ms"] = round(1000*(monotonic()-start))
                rows.append(row)
                writer.writerow({k:cell(v) for k,v in row.items()})
                out.flush()
                print(name,key,row.get("action",row.get("error")),row["api_ms"],flush=True)


    summary = list(summarize(rows))
    with (root / "summary_models.csv").open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    for stats in summary:
        print(stats)


if __name__ == "__main__":
    main()
