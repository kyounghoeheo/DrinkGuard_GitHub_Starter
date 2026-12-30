"""카메라 노트북(A)이 보내는 신호."""

import time

import pytest

from server import camera, config, live, store, vlm
from server.models import Observation

PICTURE = "/9j/4AAQSkZJRgABAQ_jpeg_as_base64"
PHOTOS = {"frames": [PICTURE] * 6, "offsets_ms": [-400, -170, 0, 140, 320, 560]}
COVERED = Observation(action="COVER", reason="손이 잔 입구를 가렸습니다.", evidence_frames=[3, 4])


@pytest.fixture
def send(server):
    def send(kind, **more):
        return server.post("/api/tables/T1/events", json={"kind": kind, "started_at": time.time(), **more})

    return send


def wait_for(check, seconds=3):
    """뒤에서 도는 판독이 끝날 때까지 기다린다."""
    until = time.time() + seconds
    while not (result := check()):
        assert time.time() < until, "기다려도 끝나지 않았어요"
        time.sleep(0.02)
    return result


def test_노트북은_감시_중인지_물어볼_수_있다(server, other_phone):
    assert server.get("/api/tables/T1/state").json() == {"watching": False, "session": None}
    other_phone.leave()
    assert server.get("/api/tables/T1/state").json() == {"watching": True, "session": 1}


def test_감시_중이_아닐_때_온_신호는_버린다(server, send):
    assert send("cup_moved").json()["recorded"] is False
    assert store.export("events") == []


def test_없는_테이블은_거절한다(server):
    assert server.get("/api/tables/T9/state").status_code == 404
    assert server.get("/t/T9").status_code == 404


# ── 이미지 판독 ───────────────────────────────────


def test_이미지를_판독해_알린다(phone, send, monkeypatch):
    given = []
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: given.append(photos) or COVERED)
    assert send("hand", **PHOTOS, simulated=True).json() == {"recorded": True, "event_id": None, "level": None}
    alert = wait_for(phone.alerts)[0]
    assert (alert["level"], alert["title"], alert["until"]) == ("L1", "손이 잔 입구를 가렸어요", None)
    assert given == [(PHOTOS["frames"], PHOTOS["offsets_ms"], True)]
    assert store.export("events")[0]["detail"] == "손이 잔 입구를 가렸습니다. (사진 3, 4)"


def test_비전이_놓는_손동작을_잡았으면_사진에_안_보여도_알린다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: Observation(action="CLEAR"))
    send("hand", **PHOTOS, signals=["TIP"])
    send("hand", **PHOTOS, signals=["DROP", "TIP"])
    [alert] = wait_for(phone.alerts)
    assert (alert["level"], alert["title"]) == ("L1", "잔 위에서 무언가 놓는 듯한 손동작이 보였어요")


def test_사진에_잔이_잘_안_보이면_그_몇_초만_관찰_불가다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: Observation(action="UNOBSERVABLE"))
    send("hand", **PHOTOS, signals=["TIP"])
    [alert] = wait_for(phone.alerts)
    assert alert["level"] == "UNKNOWN" and alert["until"]


def test_이미지는_저장하지_않는다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: COVERED)
    send("hand", **PHOTOS)
    wait_for(phone.alerts)
    for file in config.DB_PATH.parent.iterdir():
        assert file.name.startswith("guard.db")
        assert PICTURE.encode() not in file.read_bytes()


@pytest.mark.parametrize("broken", [lambda: 1 / 0, lambda: time.sleep(0.3)], ids=["오류", "시간_초과"])
def test_두_번_판독하지_못하면_관찰_불가로_알린다(phone, send, monkeypatch, broken):
    calls = []
    monkeypatch.setattr(config, "VLM_TIMEOUT_S", 0.1)
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: calls.append(1) or broken())
    send("hand", **PHOTOS)
    alert = wait_for(phone.alerts)[0]
    assert alert["level"] == "UNKNOWN" and alert["until"]
    assert len(calls) == 2


def test_감시를_끝낸_뒤에_나온_판독도_남는다(phone, send, monkeypatch):
    monkeypatch.setattr(vlm, "read_frames", lambda *photos: time.sleep(0.2) or COVERED)
    send("hand", **PHOTOS)
    assert phone.come_back().json()["alerts"] == []
    wait_for(phone.alerts)
    assert phone.state()["status"] == "ended"


def test_이미지나_찍힌_때가_없는_손_신호는_거절한다(phone, send):
    assert send("hand").status_code == 422
    assert send("hand", frames=PHOTOS["frames"]).status_code == 422


# ── 잔이 안 보일 때 ───────────────────────────────


@pytest.mark.parametrize("back", ["cup_back", "cup_moved"])
def test_잔이_안_보이다가_다시_보이면_끝난_시각이_남는다(phone, send, back):
    first = send("cup_missing").json()
    assert send("cup_missing").json()["event_id"] == first["event_id"]  # 같은 일을 두 번 알리지 않는다
    [alert] = phone.alerts()
    assert (alert["level"], alert["title"]) == ("L1", "잔이 제자리에 보이지 않아요")
    assert alert["note"] and alert["gap"] and alert["until"] is None
    send(back)
    alert = phone.alerts()[0]
    assert alert["title"] == "잔이 제자리에 보이지 않았어요" and alert["until"]


@pytest.mark.parametrize("kind", ["cup_not_found", "camera_lost"])
def test_잔에_생긴_일이_아니면_관찰_불가로_알린다(phone, send, kind):
    assert send(kind).json()["level"] == "UNKNOWN"
    [alert] = phone.alerts()
    assert alert["title"] == "이 시간에는 잔을 확인하지 못했어요" and alert["gap"] and alert["until"] is None


def test_카메라가_돌아왔는데_잔이_없으면_새로_알린다(phone, send):
    send("camera_lost")
    send("cup_missing")
    send("camera_lost")  # 잔이 없다고 이미 알렸으므로 다시 알리지 않는다
    lost, missing = phone.alerts()
    assert lost["level"] == "UNKNOWN" and lost["until"]
    assert missing["level"] == "L1" and missing["until"] is None


def test_손_신호만으로는_잔이_다시_보인다고_하지_않는다(phone, send):
    send("cup_missing")
    send("hand", observation=COVERED.model_dump())
    assert phone.alerts()[0]["until"] is None


def test_감시를_끝내면_안_보인_시간도_끝난다(phone, send):
    send("cup_missing")
    assert phone.come_back().json()["alerts"][0]["until"]


def test_시각은_감시_시작_전으로_가지_않는다(phone, send):
    send("cup_moved", started_at=time.time() - 3600)
    assert phone.alerts()[0]["at"] == phone.state()["started_at"]


# ── 카메라가 꺼졌을 때 ────────────────────────────


@pytest.fixture
def real_camera(server, monkeypatch):
    monkeypatch.setattr(config, "CAMERA", "real")
    monkeypatch.setattr(config, "CAMERA_TIMEOUT_S", 0.3)
    return lambda: server.get("/api/tables/T1/state")


def test_노트북이_조용하면_관찰_불가로_알린다(server, other_phone, real_camera):
    assert other_phone.leave().status_code == 503  # 아직 노트북이 연결되지 않았다
    real_camera()
    assert other_phone.leave().status_code == 200
    real_camera()
    last_signal = time.time()
    camera.check_connection("T1")
    assert other_phone.alerts() == []

    time.sleep(0.2)
    camera.check_connection("T1")
    time.sleep(0.2)
    camera.check_connection("T1")
    camera.check_connection("T1")
    [alert] = other_phone.alerts()
    assert alert["level"] == "UNKNOWN" and alert["until"] is None
    assert abs(alert["at"] - last_signal) < 0.1  # 알아챈 때가 아니라 끊긴 때부터 센다

    real_camera()
    camera.check_connection("T1")
    assert other_phone.alerts()[0]["until"]


def test_다시_연결된_노트북이_잔이_안_보인다고_하면_이어서_알린다(server, phone, send):
    server.post("/api/dev/T1/camera/off")
    server.post("/api/dev/T1/camera/on")
    server.post("/api/dev/T1/camera/off")
    live.cameras["T1"].fake_on = True  # 서버가 아직 알아채기 전에
    send("cup_missing")
    camera.check_connection("T1")
    assert [a["until"] is None for a in phone.alerts()] == [False, False, True]


def test_서버가_꺼져_있던_시간도_남긴다(phone):
    store._run("UPDATE sessions SET started_at = started_at - 60, watched_until = watched_until - 60")
    camera.check_connection("T1")
    camera.check_connection("T1")
    [alert] = phone.alerts()
    assert 59 < alert["until"] - alert["at"] < 62


def test_조작판에서_카메라를_껐다_켤_수_있다(server, phone):
    server.post("/api/dev/T1/camera/off")
    assert phone.alerts()[0]["until"] is None
    server.post("/api/dev/T1/camera/on")
    assert phone.alerts()[0]["until"]
    assert live.cameras["T1"].on()
