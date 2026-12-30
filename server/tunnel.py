"""와이파이가 달라도 QR로 들어올 수 있게 인터넷 주소를 만든다. .env에 TUNNEL=1이 있을 때만 쓴다.

Cloudflare의 cloudflared가 이 컴퓨터와 인터넷을 잇는다. 가입은 필요 없지만 주소가 켤 때마다 바뀐다.
그래서 주소가 실제로 열리는 것을 확인한 다음 config.PUBLIC_URL에 넣고, QR은 그 값을 따라간다.
"""

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from http.client import HTTPException
from urllib.request import Request, urlopen

from . import config, store

LOG = config.ROOT / "data" / "cloudflared.log"  # 이어지지 않은 이유가 여기에 적힌다
DNS = "https://1.1.1.1/dns-query"
CONNECT_S = 60  # 인터넷에 이어지기를 기다리는 시간
NAME_S = 40  # 새 주소가 퍼지기를 기다리는 시간. 보통 3~33초 걸린다
ASK_S = 1  # 되었는지 물어보는 간격
CHECK_S = 5  # 이어진 다음에 살펴보는 간격
LOST = 12  # 연속으로 이만큼(1분) 끊겨 있으면 없어진 주소로 보고 새로 만든다
QUIT_S = 3  # Ctrl+C를 누르면 cloudflared가 먼저 꺼진다. 서버도 꺼지는 중인지 이만큼 기다려 본다
RETRY_S = 30

# 설치하기 전에 열어 둔 터미널은 새로 생긴 프로그램을 모르므로, 설치되는 폴더도 직접 본다.
PLACES = (
    r"%ProgramFiles%\cloudflared\cloudflared.exe",
    r"%ProgramFiles(x86)%\cloudflared\cloudflared.exe",
    r"%LOCALAPPDATA%\Microsoft\WinGet\Links\cloudflared.exe",
)


class Tunnel:
    """cloudflared를 켜 두고, 끊기면 새 주소를 만든다. 만들지 못하면 원래 주소(같은 와이파이)를 쓴다."""

    def __init__(self, program: str):
        self.program = program
        self.usual = config.PUBLIC_URL
        self._since = time.time()  # 이보다 먼저 시작한 감시는 옛 주소로 들어온 휴대폰의 것이다
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._keep_open, daemon=True)

    def start(self) -> None:
        config.PUBLIC_URL = None
        self._thread.start()

    def stop(self) -> None:
        self._stopped.set()
        self._thread.join()

    def _keep_open(self) -> None:
        failed = False
        while True:
            opened = self._run()
            if self._stopped.wait(QUIT_S):
                return
            if opened:
                config.PUBLIC_URL = None
                self._since = time.time()
                _say("인터넷 주소가 끊겨서 새로 만들고 있어요. QR이 바뀌면 휴대폰으로 다시 찍어 주세요.")
            else:
                config.PUBLIC_URL = self.usual
                if not failed:
                    _say(f"인터넷 주소를 만들지 못했어요. 계속 다시 해 볼게요. 그동안은 같은 와이파이에서만 열려요.\n자세한 기록: {LOG}")
                if self._stopped.wait(RETRY_S):
                    return
            failed = not opened

    def _run(self) -> bool:
        """cloudflared를 켜고 끊길 때까지 지켜본다. 주소가 열린 적이 있으면 True."""
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("w", encoding="utf-8") as log:
            try:
                process = subprocess.Popen(self._command(port), stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            except OSError as e:
                log.write(f"cloudflared를 켜지 못했어요: {e}")
                return False
        try:
            address = self._open(process, f"http://127.0.0.1:{port}")
            if address:
                _end_sessions(before=self._since)
                config.PUBLIC_URL = address
                _say(f"인터넷 주소가 준비됐어요. 휴대폰이 LTE나 다른 와이파이를 써도 QR로 열려요.\n{config.phone_url('T1')}")
                self._watch(process, f"http://127.0.0.1:{port}")
            return address is not None
        finally:
            process.kill()
            process.wait()

    def _command(self, port: int) -> list[str]:
        return [
            self.program, "tunnel", "--no-autoupdate",
            "--protocol", "http2",  # 기본값이 쓰는 UDP를 막아 둔 와이파이가 있다
            "--url", f"http://127.0.0.1:{config.PORT}",
            "--metrics", f"127.0.0.1:{port}",  # 만들어진 주소와 연결 상태를 물어볼 곳
        ]

    def _open(self, process: subprocess.Popen, status: str) -> str | None:
        """휴대폰에서 실제로 열리는 주소. 이어지지 않으면 None."""
        until = time.monotonic() + CONNECT_S
        while not (_get(f"{status}/ready") and (made := _get(f"{status}/quicktunnel"))):
            if process.poll() is not None or time.monotonic() > until or self._stopped.wait(ASK_S):
                return None
        host = made["hostname"].removeprefix("https://")

        # 새 주소가 퍼지기 전에 휴대폰이 찾으면 ‘없는 주소’로 기억해서 30분까지 안 열릴 수 있다.
        # 확인할 수 없는 네트워크에서는 NAME_S만 기다린다.
        until = time.monotonic() + NAME_S
        while time.monotonic() < until and not _get(f"{DNS}?name={host}&type=A").get("Answer"):
            if process.poll() is not None or self._stopped.wait(ASK_S):
                return None
        return f"https://{host}"

    def _watch(self, process: subprocess.Popen, status: str) -> None:
        """주소가 없어지면 돌아온다. 잠깐 끊긴 것은 cloudflared가 스스로 다시 잇는다."""
        missed = 0
        while process.poll() is None and missed < LOST and not self._stopped.wait(CHECK_S):
            missed = 0 if _get(f"{status}/ready") else missed + 1


def start() -> Tunnel | None:
    """서버를 켜기 전에 부른다. 주소는 뒤에서 만들고, 그동안 서버는 먼저 켜진다."""
    program = shutil.which("cloudflared") or next(filter(os.path.isfile, map(os.path.expandvars, PLACES)), None)
    if program is None:
        _say(
            "cloudflared가 없어서 지금은 같은 와이파이에서만 열려요. 다른 와이파이에서도 열리게 하려면\n"
            "아래 줄을 터미널에서 한 번 실행하고 서버를 다시 켜 주세요.\n\n"
            "winget install --id Cloudflare.cloudflared"
        )
        return None
    tunnel = Tunnel(program)
    tunnel.start()
    return tunnel


def _end_sessions(before: float) -> None:
    """주소가 바뀌면 옛 주소로 들어온 휴대폰은 돌아올 수 없다. 남은 감시를 끝내야 새 휴대폰이 시작할 수 있다."""
    for table_id in config.TABLES:
        session = store.active_session(table_id)
        if session and session["started_at"] < before:
            store.end_session(session["id"])


def _get(url: str) -> dict:
    """답이 없거나 아직 준비되지 않았으면 빈칸."""
    headers = {"Accept": "application/dns-json", "User-Agent": "dns-check"}
    try:
        with urlopen(Request(url, headers=headers), timeout=3) as response:
            return json.load(response)
    except (OSError, ValueError, HTTPException):
        return {}


def _say(text: str) -> None:
    print(f"\n{text}\n", flush=True)
