from pathlib import Path
import csv, json, io, zipfile, cv2, numpy as np
from collections import Counter

out = Path(__file__).resolve().parent
root = out.parents[2]
z = zipfile.ZipFile(next(root.glob("4차아웃*.zip")))
folders = sorted(
    p.rsplit("/", 1)[0] for p in z.namelist() if p.endswith("/summary.csv")
)


def read(d, n):
    return z.read(d + "/" + n).decode("utf-8-sig")


def rows(d, n="events.csv"):
    return list(csv.DictReader(io.StringIO(read(d, n))))


def packets(d):
    return (
        [json.loads(s) for s in read(d, "events.jsonl").splitlines() if s.strip()]
        if d + "/events.jsonl" in z.namelist()
        else []
    )


d = folders[0]
a = rows(d)
e = packets(d)

assert z.testzip() is None


def save(file, head, data):
    with (out / ("4차실측_" + file + ".csv")).open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        w = csv.writer(f)
        w.writerow(head.split())
        w.writerows(data)


def feature(im):
    return np.clip((im.max(axis=2).astype("float32") - 65) * 2, 0, 255)


def status(f):
    return feature(f[189:244, 1550:1740])


def mode(f):
    return feature(f[793:841, 1190:1529])


def nearest(img, refs):
    return min((float(cv2.absdiff(img, ref).mean()), key) for key, ref in refs.items())


def scan(path, k):
    v = cv2.VideoCapture(str(path))

    def get(t):
        v.set(1, round(t * 30))
        return v.read()[1]

    times = [
        (3, 30, 139, 143, 144),
        (2, 121, 144.6, 137.6, 138.3, 87),
        (2, 112, 110, 105, 116, 19),
    ][k]
    refs = {
        name: status(get(t))
        for name, t in zip(
            ["UNKNOWN", "CLEAR", "NEAR", "BRIEF", "COVER", "CHECK"], times
        )
    }
    base = get(times[0])
    dash = feature(base[244:283, 1790:1890])
    manual = mode(get([30, 121, 19][k]))
    v.set(1, 0)
    samples = []
    i = 0
    while v.grab():
        if i % 3 == 0:
            f = v.retrieve()[1]
            err, state = nearest(status(f), refs)
            number = np.mean(cv2.absdiff(feature(f[244:283, 1790:1890]), dash))
            lock = np.mean(f[52:84, 317:328, 1]) > 120
            man = k != 2 and np.mean(cv2.absdiff(mode(f), manual)) < 3
            tag = "LOCK" if lock else "MANUAL" if man else "NONE"
            if not lock and not man:
                if state == "UNKNOWN":
                    tag = "NONE"
                elif state == "CHECK":
                    tag = "WEAK" if number > 8 else "HOLD"
                elif k > 0 or number > 8:
                    tag = "STRONG"
                else:
                    tag = "HOLD"
            samples.append(
                (
                    ["V3", "A", "B"][k],
                    i / 30,
                    state,
                    tag,
                    round(err, 2),
                    round(float(number), 2),
                )
            )
        i += 1
    assert i == int(v.get(7))
    v.release()
    print(path.name, i, Counter(p[3] for p in samples), max(p[4] for p in samples))
    for tag in ["MANUAL", "LOCK"]:
        print(
            tag,
            [
                (p[1], p[3])
                for p, q in zip(samples[1:], samples)
                if (p[3] == tag) != (q[3] == tag)
            ][:10],
        )
    return samples


allrows = [scan(root / p, k) for k, p in enumerate(["3차.mp4", "4차.mp4", "4차-2.mp4"])]
save("화면", "clip t_s state tag mae number_error", sum(allrows, []))


def group(c, begin=0, end=1000):
    return Counter(
        r[3] for r in c if begin <= r[1] < end and r[3] not in ("LOCK", "MANUAL")
    )


def measure(name, g):
    n = sum(g.values())
    strong = g["STRONG"]
    weak = g["WEAK"]
    hold = g["HOLD"]
    return [
        name,
        n,
        strong,
        weak,
        hold,
        g["NONE"],
        round(100 * strong / n, 2),
        round(100 * (strong + weak) / n, 2),
        round(100 * (strong + weak + hold) / n, 2),
    ]


m = [measure(c[0][0], group(c)) for c in allrows]
m.append(measure("A+B", group(allrows[1]) + group(allrows[2])))
for c, s, b in [
    (0, 127, 135),
    (1, 112.4, 120.4),
    (2, 97.8, 105.8),
    (1, 0, 26),
    (1, 60, 85),
    (1, 90, 110),
    (2, 0, 26),
    (2, 30, 40),
    (2, 65, 85),
    (2, 90, 105),
]:
    m.append(measure(f"{c}_{s}-{b}", group(allrows[c], s, b)))
save("컵구간", "clip n strong weak hold none strong_pct with_weak_pct with_hold_pct", m)
print(m)
rt = np.array([float(r["t_s"]) for r in a])
rs = np.array([r["state"] for r in a])
offsets = []
for c, origin in [(1, 59), (2, 336.6)]:
    t = np.array([r[1] for r in allrows[c] if r[3] == "LOCK"])
    st = np.array([r[2] for r in allrows[c] if r[3] == "LOCK"])
    err, dt = min(
        (np.sum(rs[np.searchsorted(rt, t + x / 100, side="right") - 1] != st), x / 100)
        for x in range(round(origin * 100) - 50, round(origin * 100) + 51)
    )
    offsets.append(dt)
    print("sync", c, err, len(st), dt)
assert len({p["event_id"] for p in e}) == len(e)
ids = list(dict.fromkeys(p["session_id"] for p in e))
starts = [
    next(float(r["t_s"]) for r in a if r["mode"] == mode)
    for mode in ["LOCK_MANUAL", "LOCK_AUTO"]
]
aud = []
for i, p in enumerate(e, 1):
    k = ids.index(p["session_id"])
    t = starts[k] + p["t_s"]
    q = p["quality"]
    x = p["offset_ms"]
    assert (
        p["status"] == "READY"
        and p["encoding"] == "image/jpeg"
        and p["frame_count"] == len(set(x)) == len(x) == 6
        and x[2] == 0
        and x == sorted(x)
        and "images" not in p
    )
    assert (
        all(len(q[n]) == 6 for n in ["focus", "white_pct", "dark_pct"])
        and len(q["delta"]) == 5
    )
    assert (
        not q["flags"]
        and not q["near_duplicates"]
        and min(q["focus"]) >= 35
        and min(q["delta"]) >= 1.5
        and max(q["white_pct"]) <= 50
        and max(q["dark_pct"]) <= 60
    )
    cues = set()
    for r in a:
        if t - 0.15 <= float(r["t_s"]) <= t + x[-1] / 1000 + 0.15:
            if r["actions"]:
                cues.update(r["actions"].split("+"))
            if r["state"] == "COVER":
                cues.add("COVER")
    assert set(p["actions"]) <= cues
    aud.append(
        [
            i,
            "AB"[k],
            round(t - offsets[k], 3),
            "+".join(p["actions"]),
            p["view"],
            *x,
            x[-1] - x[0],
            q["width"],
            q["height"],
            min(q["focus"]),
            min(q["delta"]),
            max(q["dark_pct"]),
            max(q["white_pct"]),
            p["status"],
        ]
    )
save(
    "묶음",
    "id clip video_est_s actions view pre2 pre1 trigger post1 post2 post3 span_ms width height min_focus min_delta max_dark_pct max_white_pct status",
    aud,
)
print([(r[0], r[2], r[3]) for r in aud])
for t in "focus delta dark_pct white_pct".split():
    u = np.array([p["quality"][t] for p in e])
    print(t, u.min(), np.median(u), u.max())

with zipfile.ZipFile(next((root / "outputs_3차").glob("2026*.zip"))) as old:
    assert old.testzip() is None

    def prior(n):
        return list(
            csv.DictReader(
                io.StringIO(
                    old.read(
                        next(p for p in old.namelist() if p.endswith("/" + n))
                    ).decode("utf-8-sig")
                )
            )
        )

    metrics = []
    for phase, v3, v4 in [
        ("ALL", prior("summary.csv")[0], rows(d, "summary.csv")[0])
    ] + [
        (r["phase"], r, s)
        for r, s in zip(prior("performance.csv"), rows(d, "performance.csv"))
    ]:
        for key in (
            [
                "avg_fps",
                "avg_delay_ms",
                "mean_camera_fps",
                "mean_yolo_ms",
                "mean_hands_ms",
                "mean_ui_ms",
            ]
            if phase == "ALL"
            else ["camera_fps", "processed_fps", "yolo_ms", "hands_ms", "ui_ms"]
        ):
            x, y = float(v3[key]), float(v4[key])
            metrics.append(
                [phase, key, x, y, round(y - x, 2), round((y / x - 1) * 100, 2)]
            )
    save("성능", "phase key v3 v4 diff pct_change", metrics)
print("exposure", Counter(r["exposure"] for r in a))
print("quality span ms", min(p[11] for p in aud), max(p[11] for p in aud))
