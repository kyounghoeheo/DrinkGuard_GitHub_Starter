"""Append-only event journal and offline viewer. Keep raw requests out of both."""
import csv
import json
import re
import webbrowser
from datetime import datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "outputs"
JOURNAL = "npu_events.jsonl"
RESULTS = "npu_results.csv"
FIELDS = (
    "detected_at", "finished_at", "source", "status", "local_actions",
    "action", "level", "message", "reason", "evidence_frames", "limitation",
    "error", "api_ms", "latency_ms", "total_ms", "frame_count", "view_at_capture",
    "quality_flags", "offset_ms", "model", "model_setting", "prompt_version", "session_id", "event_id",
)


def cell(value):
    if isinstance(value, list):
        value = " / ".join(map(str, value))
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def append(folder, row):
    # Strict allowlist. Never write the packet, request headers or raw completion.
    data = {key: row[key] for key in FIELDS if key in row}
    with (folder / JOURNAL).open("a", encoding="utf-8") as out:
        out.write(json.dumps(data, ensure_ascii=False) + "\n")
    if row["status"] in ("failed", "done"):
        with (folder / RESULTS).open("a", newline="", encoding="utf-8-sig") as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            if out.tell() == 0:
                writer.writeheader()
            writer.writerow({k: cell(v) for k, v in data.items()})


def latest(path):
    events = {}
    source, armed = "", False
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
                source = row["source"]
                if row["status"] == "armed":
                    armed = True
                if "event_id" in row:
                    events[row["session_id"], row["event_id"]] = row
            except (ValueError, KeyError, TypeError):
                continue  # An interrupted final write must not hide earlier results.
    return source, armed, list(events.values())


def render(root=ROOT):
    pages = []
    for path in sorted(root.glob("*/" + JOURNAL), reverse=True):
        source, armed, rows = latest(path)
        title = path.parent.name.removesuffix("_check")
        if re.fullmatch(r"\d{8}_\d{6}_\d{6}", title):
            title = datetime.strptime(title, "%Y%m%d_%H%M%S_%f").strftime("%Y-%m-%d %H:%M:%S")
        kind = "모의 입력" if source == "SIMULATED" else source
        pages.append(f"<section><h2>{escape(title)} · {escape(kind)} · {len(rows)}건</h2>")
        if not rows:
            pages.append("자리 비움 중 감지된 사건 없음" if armed else "미리보기만 실행")
        for row in reversed(rows):
            def show(key):
                val = row.get(key)
                if isinstance(val, list):
                    val = ", ".join(map(str, val))
                return escape(str(val)) if val is not None and val != "" else "—"

            when = datetime.fromisoformat(row["detected_at"]).astimezone()
            state = {"failed": "판독 실패", "pending": "판독 중 또는 종료 기록 없음",
                     "done": "판독 완료"}.get(row["status"], "미확인")
            level = show("level")
            color = {"L2":"#a52a1c", "L1":"#946000", "L0":"#096457"}.get(level,"#40526b")
            pages.append(f"""<article style="border-color:{color}">
            <b style="color:{color}">{when:%H:%M:%S} · {state} · {level}</b>
            <h3>{show('message')}</h3>
            <p>로컬 감지 {show('local_actions')}　 /　 AI 행동 {show('action')}　 /　 사진 {show('frame_count')}장</p>
            <p><strong>판단 근거</strong>　{show('reason')}　 (사진 {show('evidence_frames')})</p>
            <p><strong>관찰 한계</strong>　{show('limitation')}</p>
            <p><strong>실패 사유</strong>　{show('error')}</p>
            <small>API 요청 {show('api_ms')} ms　 ·　 감지부터 종료 {show('total_ms')} ms
            <br>{show('model')} · {show('model_setting')} · {show('prompt_version')} · {show('event_id')}</small></article>""")
        pages.append("</section>")
    return """<!doctype html><html lang="ko"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>DrinkGuard · NPU 판독 기록</title><style>
    body{background:#f3f6fa;font:16px/1.55 'Malgun Gothic',sans-serif;color:#192d44;max-width:900px;margin:32px auto;padding:0 18px}
    section{margin:36px 0}h2{font-size:19px}article{background:white;border-left:5px solid;padding:20px;margin:14px 0;border-radius:8px;overflow-wrap:anywhere}
    p,h3{margin:8px 0}small{color:#536880}</style><body><h1>DrinkGuard · NPU 판독 기록</h1>
    <p>PC 현지 시각 기준입니다. 새 결과는 npu_history.bat을 다시 실행하면 반영됩니다.
    L2는 우선 확인이 필요한 동작입니다. 실제 투입 여부나 음료의 안전은 확인할 수 없습니다.</p>""" + (
        "".join(pages) or "<p>자동 저장 기능 추가 이후의 NPU 실행 기록이 없습니다.</p>"
    ) + "</body></html>"


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    report = ROOT / "npu_history.html"
    report.write_text(render(), encoding="utf-8")
    print(report)
    webbrowser.open(report.as_uri())

