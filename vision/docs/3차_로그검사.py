"""Offline audit of the original 3rd screen recording and zipped event logs."""

from pathlib import Path
import csv, io, json, zipfile
from collections import Counter
import cv2
import numpy as np

out = Path(__file__).resolve().parent
root = out.parents[2]
with zipfile.ZipFile(next((root / "outputs_3차").glob("2026*.zip"))) as z:
    assert z.testzip() is None

    def read(name):
        return z.read(next(p for p in z.namelist() if p.endswith("/" + name))).decode(
            "utf-8-sig"
        )

    rows = list(csv.DictReader(io.StringIO(read("events.csv"))))
    events = [json.loads(l) for l in read("events.jsonl").splitlines() if l.strip()]
    print(read("performance.csv"), read("summary.csv"))
v = cv2.VideoCapture(str(root / "3차.mp4"))
assert v.get(7) == 6202 and v.get(5) == 30


def patch(f):
    return f[190:245, 1560:1740]


refs = {}
for t, name in [
    (3, "UNKNOWN"),
    (30, "CLEAR"),
    (139, "NEAR"),
    (143, "BRIEF"),
    (144, "COVER"),
]:
    v.set(1, 30 * t)
    refs[name] = patch(v.read()[1]).copy()
v.set(1, 0)
data = []
i = 0
while v.grab():
    if i % 3 == 0:
        f = v.retrieve()[1]
        score, name = min(
            (np.mean(cv2.absdiff(patch(f), p)), k) for k, p in refs.items()
        )
        locked = bool(np.mean(f[52:86, 317:328, 1]) > 120)
        data.append((i / 30, name, int(locked), round(score, 2)))
    i += 1
v.release()
assert i == 6202


def save(file, keys, values):
    with (out / file).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(keys.split())
        w.writerows(values)


save("3차_화면상태.csv", "video_s state locked template_mae", data)
print(
    "locked changes",
    [(p[0], p[2]) for p, q in zip(data[1:], data) if p[2] != q[2]],
    "max error",
    max(r[3] for r in data),
)
t = np.array([r[0] for r in data])
st = np.array([r[1] for r in data])
rt = np.array([float(r["t_s"]) for r in rows])
rs = np.array([r["state"] for r in rows])


def alignment(start, end):
    sel = (t >= start) & (t < end)
    return min(
        (
            np.sum(
                rs[np.searchsorted(rt, t[sel] + d / 100, side="right") - 1] != st[sel]
            ),
            d / 100,
        )
        for d in range(11900, 12101)
    )


for a, b in [(0, 206.8), (0, 135), (135, 186), (186, 206.8)]:
    print(a, b, alignment(a, b))
err, offset = alignment(0, 206.8)
for a, b in [
    (0, 26),
    (33.3, 41),
    (43, 56),
    (75, 85),
    (86, 96),
    (100, 125),
    (127, 135),
    (135.5, 185.7),
    (186, 199),
]:
    sel = (t >= a) & (t < b)
    print(
        a,
        b,
        Counter(st[sel]),
        sum((st[1:] == "UNKNOWN") & (st[:-1] != "UNKNOWN") & sel[1:]),
    )
locked = [r for r in rows if r["mode"] == "LOCK_AUTO"]
base = float(locked[0]["t_s"])
assert len({e["event_id"] for e in events}) == len(events)
assert len({e["session_id"] for e in events}) == 1
packets = []
for i, e in enumerate(events, 1):
    x = e["offset_ms"]
    assert (
        e["status"] == "READY"
        and e["frame_count"] == len(set(x)) == len(x) == 6
        and x == sorted(x)
        and x[2] == 0
    )
    assert e["encoding"] == "image/jpeg" and "images" not in e
    start = base + e["t_s"]
    cues = set()
    for r in locked:
        if start - 0.06 <= float(r["t_s"]) <= start + x[-1] / 1000 + 0.06:
            if r["state"] == "COVER":
                cues.add("COVER")
            if r["actions"]:
                cues.update(r["actions"].split("+"))
    assert set(e["actions"]) <= cues
    packets.append(
        [
            i,
            e["t_s"],
            round(start - offset, 3),
            "+".join(e["actions"]),
            e["view"],
            e["status"],
            *x,
            x[-1] - x[0],
        ]
    )
save(
    "3차_6장검사.csv",
    "id away_s video_est_s actions view status pre2_ms pre1_ms trigger_ms post1_ms post2_ms post3_ms span_ms",
    packets,
)
for p in packets:
    print(p)
print("counts", Counter(a for e in events for a in e["actions"]))

v = cv2.VideoCapture(str(root / "3차.mp4"))
for t in range(127, 136):
    v.set(1, t * 30)
    gray = cv2.cvtColor(v.read()[1], cv2.COLOR_BGR2GRAY)
    print(t, round(np.mean(gray[701:772, 644:784] >= 245), 3))
v.release()
