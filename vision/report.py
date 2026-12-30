"""Summarize trial rows by actual session and setup, never pooling demo data."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .metrics import ROOT


def summarize_packets(root):
    rows = []
    for folder in sorted(root.glob("*/summary.csv")):
        with folder.open(encoding="utf-8-sig") as f:
            summary = next(csv.DictReader(f), None)
        if not summary or summary["source"] == "SIMULATED":
            continue
        counts = Counter()
        path = folder.with_name("events.jsonl")
        if path.exists():
            for line in path.read_text(encoding="utf8").splitlines():
                event = json.loads(line)
                counts[event["status"]] += 1
                quality = event.get("quality", {})
                counts["review"] += bool(quality.get("flags"))
                counts["similar"] += quality.get("near_duplicates", 0)
        rows.append(
            [
                folder.parent.name,
                summary["source"],
                summary["frames"],
                summary["avg_delay_ms"],
                *[
                    summary.get(k + "_events", "")
                    for k in (
                        "tip",
                        "drop",
                        "pour",
                        "cover",
                        "move",
                        "blind",
                        "unknown",
                    )
                ],
                counts["review"],
                counts["similar"],
                counts["READY"],
                counts["INCOMPLETE"],
            ]
        )
    if rows:
        out = root / "analysis.csv"
        with out.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "session",
                    "source",
                    "frames",
                    "avg_delay_ms",
                    "TIP",
                    "DROP",
                    "POUR",
                    "COVER",
                    "MOVE",
                    "BLIND",
                    "UNKNOWN",
                    "quality_review",
                    "similar_pairs",
                    "ready6",
                    "incomplete",
                ]
            )
            w.writerows(rows)
        print(out)
    return rows


def report(root=ROOT):
    summarize_packets(root)
    groups = defaultdict(list)
    for f in sorted(Path(root).glob("*/trials.csv")):
        with f.open(encoding="utf-8-sig") as file:
            for r in csv.DictReader(file):
                if r["source"] == "SIMULATED":
                    continue
                mode = (
                    "MANUAL"
                    if "MANUAL" in r["modes"]
                    else ("ADJUST" if "ADJUST" in r["modes"] else r["start_mode"])
                )
                key = (
                    f.parent.name,
                    r["source"],
                    r["imgsz"],
                    r["cup"],
                    r["light"],
                    mode,
                    r["scene"],
                    r["approach"],
                    r["area_pct"],
                    r["seconds"],
                )
                groups[key].append(r)
    if not groups:
        print("실제 카메라 시험이 없습니다. 모의 입력은 집계에서 제외합니다.")
        return None
    out = root / "comparison.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as file:
        w = csv.writer(file)
        w.writerow(
            [
                "session",
                "source",
                "imgsz",
                "cup",
                "light",
                "mode",
                "scene",
                "distance",
                "area_pct",
                "seconds",
                "valid",
                "invalid",
                "pass",
                "false_alarm",
                "unverified",
                "unknown_frames",
                "all_frames",
                "metric",
                "percent",
                "mean_trial_fps",
                "miss",
                "drop_miss_stage",
            ]
        )
        for key, rows in sorted(groups.items()):
            results = [r for r in rows if r["result"] != "INVALID"]
            n = len(results)
            passed = sum(r["result"] == "PASS" for r in results)
            false = sum(r["result"] == "FALSE_ALARM" for r in results)
            unseen = sum(
                r["result"] in ("UNVERIFIED", "CHECK_POSITION") for r in results
            )
            normal = key[6] == "옆 통과"
            metric = "false_alarm" if normal else "success"
            denominator = n - unseen if normal else n
            rate = (
                round(100 * (false if normal else passed) / denominator, 1)
                if denominator
                else ""
            )
            w.writerow(
                [
                    *key,
                    n,
                    len(rows) - n,
                    passed,
                    false,
                    unseen,
                    sum(int(r["unknown_frames"]) for r in results),
                    sum(int(r["frames"]) for r in results),
                    metric,
                    rate,
                    round(sum(float(r["fps"]) for r in results) / n, 1) if n else "",
                    sum(r["result"] == "MISS" for r in results),
                    str(
                        dict(
                            Counter(
                                r.get("pinch_progress", "")
                                for r in results
                                if r["result"] == "MISS" and key[6] == "집어 놓기"
                            )
                        )
                    ),
                ]
            )
    print(out)
    return out


if __name__ == "__main__":
    report()
