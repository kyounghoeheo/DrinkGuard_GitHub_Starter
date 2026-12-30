"""기록 저장(SQLite). 사진은 넣지 않고 시각, 등급, 문장만 남긴다."""

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from contracts.rag import Answer

from . import config
from .rules import GAPS

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (      -- '자리 비움'부터 '돌아왔어요'까지 한 번
  id INTEGER PRIMARY KEY,
  table_id TEXT NOT NULL,
  owner TEXT NOT NULL,                     -- 시작한 휴대폰
  started_at REAL NOT NULL,
  watched_until REAL NOT NULL,             -- 카메라가 보고 있었다고 확인된 마지막 시각
  ended_at REAL
);
-- 한 테이블에서 감시는 한 번에 하나만 돌아간다.
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON sessions(table_id) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS events (        -- 컵 주변에서 생긴 일
  id INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id),
  kind TEXT NOT NULL,                      -- 노트북이 보낸 신호
  result TEXT NOT NULL,                    -- rules.NOTICES의 이름
  level TEXT NOT NULL,
  title TEXT NOT NULL,                     -- 손님에게 보인 말
  detail TEXT NOT NULL DEFAULT '',         -- NPU가 적은 판단 근거
  source TEXT NOT NULL,                    -- camera, fake(조작판), server
  at REAL NOT NULL,                        -- 손이 다가온 시각
  until REAL,                              -- 안 보이던 잔이 다시 보인 시각
  judged_at REAL NOT NULL,                 -- 등급이 정해진 시각
  seen_at REAL,                            -- 휴대폰 화면에 뜬 시각
  photos_at REAL,                          -- 사진까지 다 뜬 시각
  closed_at REAL                           -- 손님이 알림을 닫은 시각
);

CREATE TABLE IF NOT EXISTS chats (         -- 도움 버튼과 질문
  id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL REFERENCES events(id),
  at REAL NOT NULL,
  help_type TEXT NOT NULL,
  question TEXT NOT NULL,
  status TEXT NOT NULL,                    -- answered, not_found, failed
  answer TEXT NOT NULL,
  sources TEXT NOT NULL,
  rag TEXT NOT NULL,                       -- fake(임시), npu, offline(키 없음), fallback(NPU 실패), real(답변 실패)
  total_ms INTEGER NOT NULL,
  search_ms INTEGER,
  llm_ms INTEGER,
  llm_calls INTEGER,
  error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS npu_calls (     -- 퓨리오사 NPU 호출 로그
  id INTEGER PRIMARY KEY,
  at REAL NOT NULL,
  step TEXT NOT NULL,                      -- 이미지 판독, 임베딩, 재정렬, 답변 작성 등
  model TEXT NOT NULL,
  ok INTEGER NOT NULL,
  total_ms INTEGER NOT NULL,
  input_tokens INTEGER,
  output_tokens INTEGER,
  error TEXT NOT NULL DEFAULT ''
);
"""

_db: sqlite3.Connection | None = None
_lock = threading.Lock()  # A와 B의 함수, tunnel.py는 다른 스레드에서 돌기 때문에 한 번에 하나씩 쓴다


def open_db(path: Path) -> None:
    global _db
    with _lock:
        if _db is not None:
            _db.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        _db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        _db.row_factory = sqlite3.Row
        _db.executescript(SCHEMA)
        if "photos_at" not in [column["name"] for column in _db.execute("PRAGMA table_info(events)")]:
            _db.execute("ALTER TABLE events ADD COLUMN photos_at REAL")  # 12월 29일까지 만든 기록에는 없는 칸


def _run(sql: str, *args) -> tuple[list[sqlite3.Row], int | None]:
    if _db is None:
        open_db(config.DB_PATH)
    with _lock:
        cursor = _db.execute(sql, args)
        return cursor.fetchall(), cursor.lastrowid


def _rows(sql: str, *args) -> list[sqlite3.Row]:
    return _run(sql, *args)[0]


def _one(sql: str, *args) -> sqlite3.Row | None:
    return next(iter(_rows(sql, *args)), None)


# ── 감시 ──────────────────────────────────────────────────────────


def start_session(table_id: str, owner: str) -> bool:
    """이미 감시 중이면 False."""
    now = time.time()
    try:
        _run(
            "INSERT INTO sessions(table_id, owner, started_at, watched_until) VALUES (?, ?, ?, ?)",
            table_id, owner, now, now,
        )
        return True
    except sqlite3.IntegrityError:
        return False


def restart(session_id: int, at: float) -> None:
    """내 잔을 고른 때부터 시작한 것으로 센다. 그 전에 남은 일이 있으면 그대로 둔다."""
    _run(
        "UPDATE sessions SET started_at = ? WHERE id = ? AND id NOT IN (SELECT session_id FROM events)", at, session_id
    )


def end_session(session_id: int) -> None:
    now = time.time()
    _run("UPDATE sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL", now, session_id)
    close_gap(session_id, now)


def mark_watched(session_id: int, until: float) -> None:
    _run("UPDATE sessions SET watched_until = max(watched_until, ?) WHERE id = ?", until, session_id)


def active_session(table_id: str) -> sqlite3.Row | None:
    return _one("SELECT * FROM sessions WHERE table_id = ? AND ended_at IS NULL", table_id)


def ended_at(session_id: int) -> float | None:
    return _one("SELECT ended_at FROM sessions WHERE id = ?", session_id)["ended_at"]


def last_session(table_id: str, owner: str) -> sqlite3.Row | None:
    return _one("SELECT * FROM sessions WHERE table_id = ? AND owner = ? ORDER BY id DESC LIMIT 1", table_id, owner)


# ── 컵 주변에서 생긴 일 ───────────────────────────────────────────


def add_event(session_id: int, *, kind, result, notice, detail, source, at, until=None) -> int:
    return _run(
        "INSERT INTO events(session_id, kind, result, level, title, detail, source, at, until, judged_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        session_id, kind, result, notice.level, notice.title, detail, source, at, until, time.time(),
    )[1]


def events(session_id: int) -> list[sqlite3.Row]:
    return _rows("SELECT * FROM events WHERE session_id = ? ORDER BY id", session_id)


def event_of(event_id: int, owner: str) -> sqlite3.Row | None:
    """그 휴대폰이 시작한 감시에서 생긴 일만 찾는다."""
    return _one(
        "SELECT events.*, table_id FROM events JOIN sessions ON sessions.id = session_id"
        " WHERE events.id = ? AND owner = ?",
        event_id, owner,
    )


_OPEN_GAP = f"session_id = ? AND result IN {GAPS} AND until IS NULL"


def open_gap(session_id: int) -> sqlite3.Row | None:
    """잔이 아직 안 보이는 중이면 그 기록."""
    return _one(f"SELECT * FROM events WHERE {_OPEN_GAP}", session_id)


def close_gap(session_id: int, until: float) -> None:
    _run(f"UPDATE events SET until = max(at, ?) WHERE {_OPEN_GAP}", until, session_id)


def mark_seen(event_id: int) -> None:
    _run("UPDATE events SET seen_at = ? WHERE id = ? AND seen_at IS NULL", time.time(), event_id)


def mark_photos_seen(event_id: int) -> None:
    _run("UPDATE events SET photos_at = ? WHERE id = ? AND photos_at IS NULL", time.time(), event_id)


def close_event(event_id: int) -> None:
    _run("UPDATE events SET closed_at = ? WHERE id = ? AND closed_at IS NULL", time.time(), event_id)


# ── 도움 요청 ─────────────────────────────────────────────────────


def add_chat(event_id: int, *, help_type, question, status, answer: Answer, rag, calls, total_ms, error) -> None:
    writing = [call["ms"] for call in calls if call["path"] == "/chat/completions"]
    _run(
        "INSERT INTO chats(event_id, at, help_type, question, status, answer, sources, rag, total_ms,"
        " search_ms, llm_ms, llm_calls, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        event_id, time.time(), help_type, question, status, "\n".join([answer.text, *answer.steps]),
        " / ".join(dict.fromkeys(f"{s.org} {s.title}" for s in answer.sources)), rag, total_ms,
        sum(call["ms"] for call in calls) - sum(writing), sum(writing), len(writing), error,
    )


def chats(session_id: int) -> list[sqlite3.Row]:
    return _rows(
        "SELECT chats.* FROM chats JOIN events ON events.id = event_id WHERE session_id = ? ORDER BY chats.id",
        session_id,
    )


# ── NPU 호출 로그 ─────────────────────────────────────────────────


def add_npu_call(*, at, step, model, ok, total_ms, input_tokens=None, output_tokens=None, error="") -> None:
    _run(
        "INSERT INTO npu_calls(at, step, model, ok, total_ms, input_tokens, output_tokens, error)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        at, step, model, ok, total_ms, input_tokens, output_tokens, error,
    )


class NpuCall:
    input_tokens: int | None = None
    output_tokens: int | None = None

    def usage(self, response) -> None:
        """응답에서 토큰 수를 읽는다. OpenAI와 수업에서 쓴 ChatOpenAI는 적어 두는 곳이 다르다."""
        if used := getattr(response, "usage_metadata", None):  # ChatOpenAI
            self.input_tokens, self.output_tokens = used["input_tokens"], used["output_tokens"]
        elif used := getattr(response, "usage", None):  # OpenAI
            self.input_tokens = used.prompt_tokens
            self.output_tokens = getattr(used, "completion_tokens", None)  # 임베딩에는 없다


@contextmanager
def npu_call(step: str, model: str):
    """NPU를 부르는 줄을 감싸면 걸린 시간과 성공 여부가 저절로 기록된다.

    with npu_call("이미지 판독", MODEL) as call:
        response = client.chat.completions.create(...)
        call.usage(response)
    """
    call, start, error = NpuCall(), time.perf_counter(), ""
    try:
        yield call
    except BaseException as e:
        error = f"{type(e).__name__}: {e}"[:300]
        raise
    finally:
        add_npu_call(
            at=time.time(), step=step, model=model, ok=not error, error=error,
            total_ms=round((time.perf_counter() - start) * 1000),
            input_tokens=call.input_tokens, output_tokens=call.output_tokens,
        )


# ── 내보내기 ──────────────────────────────────────────────────────

EXPORTS = {
    "sessions": "SELECT id, table_id, started_at, ended_at FROM sessions ORDER BY id",
    # delay_s와 photo_s: 손이 다가온 뒤 휴대폰에 알림이 뜰 때까지, 사진까지 다 뜰 때까지 걸린 시간
    "events": "SELECT events.id, table_id, session_id, source, kind, level, title, detail, at, judged_at, seen_at,"
    " round(seen_at - at, 1) AS delay_s, round(photos_at - at, 1) AS photo_s, until, closed_at"
    " FROM events JOIN sessions ON sessions.id = session_id ORDER BY events.id",
    "chats": "SELECT id, event_id, at, help_type, question, status, answer, sources, rag, total_ms, search_ms, llm_ms,"
    " llm_calls, error FROM chats ORDER BY id",
    "npu_calls": "SELECT * FROM npu_calls ORDER BY id",
}


def export(name: str) -> list[sqlite3.Row]:
    return _rows(EXPORTS[name])
