import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient

from ai import client
from server import config, fakes, live, photos
from server.main import app


@pytest.fixture(autouse=True)
def no_real_npu(monkeypatch):
    """키가 있는 컴퓨터에서 시험해도 진짜 NPU는 부르지 않는다."""

    def blocked(*args, **kwargs):
        raise client.Failure("시험 중에는 NPU를 부르지 않아요")

    monkeypatch.setattr(client, "request", blocked)


@pytest.fixture
def server(tmp_path, monkeypatch):
    """시험마다 빈 기록으로 새로 켠 서버. 서버를 켠 컴퓨터에서 접속한 것으로 본다."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "guard.db")
    monkeypatch.setattr(config, "CAMERA", "fake")
    monkeypatch.setattr(config, "RAG", "fake")
    monkeypatch.setattr(config, "EDGE_KEY", "")
    monkeypatch.setattr(config, "PUBLIC_URL", "")
    monkeypatch.setattr(fakes, "DELAY_S", 0)
    monkeypatch.setattr(live, "cameras", {"T1": live.Camera()})
    monkeypatch.setattr(photos, "_kept", {})
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


@pytest.fixture
def address(tmp_path, monkeypatch):
    """진짜로 켠 서버의 주소."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "guard.db")
    monkeypatch.setattr(config, "CAMERA", "fake")
    monkeypatch.setattr(live, "cameras", {"T1": live.Camera()})
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning", timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(timeout=5)
    assert not thread.is_alive(), "휴대폰 화면이 열려 있어도 서버는 꺼져야 해요"


class Phone:
    """QR을 찍고 들어온 휴대폰 하나."""

    def __init__(self, server):
        self.server = server
        self.headers = {"Cookie": f"phone={server.get('/t/T1').cookies['phone']}"}
        server.cookies.clear()

    def call(self, method, path, body=None):
        return self.server.request(method, path, json=body, headers=self.headers)

    def leave(self):
        return self.call("POST", "/api/tables/T1/guard")

    def come_back(self):
        return self.call("DELETE", "/api/tables/T1/guard")

    def state(self):
        return self.call("GET", "/api/tables/T1/me").json()

    def alerts(self):
        return self.state()["alerts"]

    def ask(self, alert_id, help_type, question=""):
        body = {"alert_id": alert_id, "help_type": help_type, "question": question}
        return self.call("POST", "/api/chat", body)


@pytest.fixture
def phone(server):
    """'자리 비움'을 누른 휴대폰."""
    phone = Phone(server)
    assert phone.leave().status_code == 200
    return phone


@pytest.fixture
def other_phone(server):
    return Phone(server)


@pytest.fixture
def send(server):
    """노트북(비전)처럼 신호를 보낸다."""

    def send(kind, **more):
        return server.post("/api/tables/T1/events", json={"kind": kind, "started_at": time.time(), **more})

    return send


def wait_for(check, seconds=3):
    """뒤에서 도는 일이 끝날 때까지 기다린다."""
    until = time.time() + seconds
    while not (result := check()):
        assert time.time() < until, "기다려도 끝나지 않았어요"
        time.sleep(0.02)
    return result


@pytest.fixture
def scene(server):
    """조작판 버튼처럼 장면을 보낸다."""
    return lambda name: server.post(f"/api/dev/T1/scene/{name}").json()
