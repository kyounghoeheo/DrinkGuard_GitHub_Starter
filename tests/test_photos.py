"""알림과 함께 보여 주는 사진 6장."""

import sqlite3
import time
from base64 import b64encode

import pytest
from conftest import wait_for

from server import config, photos, store, vlm
from server.models import Observation

JPEGS = [f"\xff\xd8 시험용 사진 {n}".encode() for n in range(1, 7)]
OFFSETS = [-400, -170, 0, 140, 320, 560]
PHOTOS = {"frames": [b64encode(jpeg).decode() for jpeg in JPEGS], "offsets_ms": OFFSETS, "simulated": True}


@pytest.fixture(autouse=True)
def npu(monkeypatch):
    """NPU는 늘 손이 잔을 가렸다고 답한다."""
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: Observation(action="COVER"))


@pytest.fixture
def alert(phone, send):
    """사진이 딸린 알림."""
    send("hand", **PHOTOS)
    return wait_for(phone.alerts)[0]


def photo(phone, alert, number=1):
    return phone.call("GET", f"/api/alerts/{alert['id']}/photos/{number}")


def test_알림과_함께_사진_6장이_찍힌_차례로_온다(phone, alert):
    assert alert["photos"] == OFFSETS
    answers = [photo(phone, alert, number) for number in range(1, 7)]
    assert [answer.content for answer in answers] == JPEGS
    assert answers[0].headers["content-type"] == "image/jpeg"
    assert answers[0].headers["cache-control"] == "no-store"  # 휴대폰에도 파일로 남기지 않는다
    assert photo(phone, alert, 0).status_code == photo(phone, alert, 7).status_code == 404


def test_시작한_휴대폰만_사진을_보고_지울_수_있다(server, phone, other_phone, alert):
    path = f"/api/alerts/{alert['id']}/photos"
    assert photo(other_phone, alert).status_code == 404
    assert other_phone.call("DELETE", path).status_code == 404
    assert server.get(path + "/1").status_code == 401
    assert photo(phone, alert).status_code == 200


def test_사진은_파일로_저장하지_않는다(phone, alert):
    assert photo(phone, alert).content == JPEGS[0]
    for file in config.DB_PATH.parent.iterdir():
        assert file.name.startswith("guard.db")
        saved = file.read_bytes()
        assert JPEGS[0] not in saved and PHOTOS["frames"][0].encode() not in saved


def test_손님이_먼저_지울_수_있다(phone, alert):
    assert phone.call("DELETE", f"/api/alerts/{alert['id']}/photos").status_code == 204
    assert phone.alerts()[0]["photos"] is None  # 알림은 그대로 남는다
    assert photo(phone, alert).status_code == 404


def test_돌아온_뒤_30분이_지나면_지워진다(phone, alert):
    def came_back(minutes_ago):
        store._run("UPDATE sessions SET ended_at = ?", time.time() - minutes_ago * 60)

    store._run("UPDATE sessions SET started_at = started_at - 7200")
    photos.delete_old()
    assert photo(phone, alert).status_code == 200  # 돌아오기 전에는 오래 지나도 지우지 않는다
    phone.come_back()
    came_back(minutes_ago=29)
    photos.delete_old()
    assert photo(phone, alert).status_code == 200
    came_back(minutes_ago=30)
    wait_for(lambda: phone.alerts()[0]["photos"] is None)  # 서버가 1초마다 확인해서 지운다
    assert photo(phone, alert).status_code == 404


def test_사진까지_뜬_시각이_남는다(phone, alert):
    phone.call("POST", f"/api/alerts/{alert['id']}/photos/seen")
    assert store.export("events")[0]["photo_s"] is not None


def test_손이_지나가기만_했으면_사진을_두지_않는다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: Observation(action="CLEAR"))
    send("hand", **PHOTOS)
    wait_for(lambda: phone.state()["passes"])
    assert photo(phone, {"id": 1}).status_code == 404


# ── 사진이나 판독이 잘못돼도 ──────────────────────


def test_NPU가_읽지_못해도_사진은_보여_준다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: 1 / 0)
    send("hand", **PHOTOS)
    [alert] = wait_for(phone.alerts)
    assert alert["level"] == "UNKNOWN" and alert["photos"] == OFFSETS


def test_얼굴이_찍혔으면_사진을_보여_주지_않는다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "shows_a_face", lambda frames, simulated: True)
    send("hand", **PHOTOS | {"simulated": False})
    [alert] = wait_for(phone.alerts)
    assert alert["photos"] == []  # 왜 사진이 없는지 화면에 말해 준다
    assert photo(phone, alert).status_code == 404


def test_얼굴은_알림마다_한_번만_찾는다(phone, send, monkeypatch):
    """0.5초쯤 걸린다. 판독과 사진 준비가 따로 찾으면 알림이 그만큼 늦어진다."""
    looked, told = [], []
    monkeypatch.setattr(vlm, "shows_a_face", lambda frames, simulated: looked.append(1) or False)
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: told.append(photos[3]) or Observation(action="COVER"))
    send("hand", **PHOTOS | {"simulated": False})
    wait_for(phone.alerts)
    assert looked == [1] and told == [False]


@pytest.mark.parametrize("broken", [{"simulated": False}, {"frames": ["사진이 아님"] * 6}])
def test_사진을_보여_줄_수_없어도_알림은_간다(phone, send, broken):
    """앞의 것은 사진이 깨져서 얼굴이 있는지 볼 수 없고, 뒤의 것은 사진으로 바꿀 수 없다."""
    send("hand", **PHOTOS | broken)
    [alert] = wait_for(phone.alerts)
    assert alert["title"] == "손이 잔 입구를 가렸어요" and alert["photos"] is None


def test_사진_기능이_없던_때의_기록에_이어_쓴다(tmp_path):
    old = tmp_path / "old.db"
    with sqlite3.connect(old) as db:
        db.executescript(store.SCHEMA.replace("  photos_at REAL,", "  --"))
        assert "photos_at" not in [column[1] for column in db.execute("PRAGMA table_info(events)")]
    for _ in range(2):  # 두 번째 켤 때는 칸이 이미 있다
        store.open_db(old)
    store.mark_photos_seen(1)
