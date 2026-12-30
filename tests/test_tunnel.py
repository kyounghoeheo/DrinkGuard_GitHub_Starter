"""와이파이가 달라도 열리는 인터넷 주소. cloudflared와 인터넷은 대역을 쓴다."""

import math
import time

import pytest
import segno

from server import config, store, tunnel


class Cloudflared:
    """켜진 cloudflared 하나."""

    def __init__(self):
        self.code = None  # 꺼지면 숫자가 들어간다

    def poll(self):
        return self.code

    def kill(self):
        self.code = -9

    def wait(self):
        assert self.code is not None


class Internet:
    def __init__(self):
        self.misses = 0  # 앞으로 이만큼은 “아직 이어지지 않았다”고 답한다
        self.spread = True  # 새 주소가 퍼졌는지
        self.started = []

    def open(self):
        self.tunnel = tunnel.Tunnel("cloudflared")
        self.tunnel.start()

    def popen(self, command, **_):
        self.started.append(Cloudflared())
        return self.started[-1]

    def get(self, url):
        if url.startswith(tunnel.DNS):
            return {"Answer": ["104.16.0.1"]} if self.spread else {}
        if self.misses:
            self.misses -= 1
            return {}
        return {"hostname": address(len(self.started)).removeprefix("https://")}


@pytest.fixture
def internet(server, tmp_path, monkeypatch):
    internet = Internet()
    monkeypatch.setattr(tunnel, "LOG", tmp_path / "cloudflared.log")
    monkeypatch.setattr(tunnel, "_get", internet.get)
    monkeypatch.setattr(tunnel.subprocess, "Popen", internet.popen)
    for name in ("ASK_S", "CHECK_S", "QUIT_S", "RETRY_S"):
        monkeypatch.setattr(tunnel, name, 0.01)
    yield internet
    internet.tunnel.stop()


def address(number):
    return f"https://address-{number}.trycloudflare.com"


def qr(url):
    return segno.make(url, error="m").svg_inline(omitsize=True)


def wait_until(done):
    until = time.monotonic() + 5
    while not done():
        assert time.monotonic() < until, "기다려도 바뀌지 않았어요"
        time.sleep(0.01)


def test_주소가_퍼진_다음에_QR에_들어간다(server, internet):
    internet.spread = False
    internet.open()
    time.sleep(0.1)
    page = server.get("/table/T1").text
    assert "QR을 만들고 있어요" in page and "<svg" not in page
    assert server.get("/api/dev/T1/status").json()["phone_url"] is None

    internet.spread = True
    wait_until(lambda: config.PUBLIC_URL == address(1))
    assert qr(address(1) + "/t/T1") in server.get("/table/T1").text


def test_주소가_퍼졌는지_확인할_수_없으면_기다렸다가_연다(internet, monkeypatch):
    monkeypatch.setattr(tunnel, "NAME_S", 0.05)
    internet.spread = False
    internet.open()
    wait_until(lambda: config.PUBLIC_URL == address(1))


def test_잠깐_끊긴_것은_같은_주소로_기다린다(internet):
    internet.open()
    wait_until(lambda: config.PUBLIC_URL == address(1))
    internet.misses = tunnel.LOST - 1
    wait_until(lambda: not internet.misses)
    time.sleep(0.1)
    assert config.PUBLIC_URL == address(1)


def test_오래_끊기면_새_주소를_만들고_옛_휴대폰의_감시를_끝낸다(internet, other_phone):
    internet.open()
    wait_until(lambda: config.PUBLIC_URL == address(1))
    other_phone.leave()
    time.sleep(0.05)
    internet.misses = tunnel.LOST
    wait_until(lambda: config.PUBLIC_URL == address(2))
    assert internet.started[0].code == -9
    assert store.active_session("T1") is None  # 남아 있으면 새 휴대폰에 “이미 감시 중이에요”가 나온다


def test_cloudflared가_꺼지면_다시_켠다(internet):
    internet.open()
    wait_until(lambda: config.PUBLIC_URL == address(1))
    internet.started[0].code = 1
    wait_until(lambda: config.PUBLIC_URL == address(2))


def test_서버를_켜기_전에_시작한_감시는_끝낸다(internet, phone):
    time.sleep(0.05)
    internet.open()
    wait_until(lambda: config.PUBLIC_URL == address(1))
    assert store.active_session("T1") is None


def test_주소를_만드는_동안_시작한_감시는_그대로_둔다(internet, other_phone):
    internet.spread = False
    internet.open()
    other_phone.leave()
    internet.spread = True
    wait_until(lambda: config.PUBLIC_URL == address(1))
    assert store.active_session("T1")


def test_만들지_못하면_같은_와이파이_주소를_쓰고_다시_해_본다(server, internet, monkeypatch, capsys):
    monkeypatch.setattr(tunnel, "CONNECT_S", 0.02)
    internet.misses = math.inf
    internet.open()
    wait_until(lambda: len(internet.started) > 2)
    assert config.PUBLIC_URL == ""
    assert qr(config.phone_url("T1")) in server.get("/table/T1").text
    assert capsys.readouterr().out.count("만들지 못했어요") == 1  # 다시 해 볼 때마다 알리지는 않는다

    internet.misses = 0
    wait_until(lambda: config.PUBLIC_URL)


def test_서버를_끄면_cloudflared도_꺼진다(internet, capsys):
    internet.open()
    wait_until(lambda: config.PUBLIC_URL == address(1))
    internet.tunnel.stop()
    assert [process.code for process in internet.started] == [-9]
    assert "끊겨서" not in capsys.readouterr().out


def test_cloudflared가_없으면_설치하는_방법을_알려_준다(monkeypatch, capsys):
    monkeypatch.setattr(config, "PUBLIC_URL", "")
    monkeypatch.setattr(tunnel.shutil, "which", lambda name: None)
    monkeypatch.setattr(tunnel, "PLACES", ())
    assert tunnel.start() is None
    assert config.PUBLIC_URL == ""
    assert "winget install --id Cloudflare.cloudflared" in capsys.readouterr().out
