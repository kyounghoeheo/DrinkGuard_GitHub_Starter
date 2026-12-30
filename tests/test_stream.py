"""알림이 휴대폰에 바로 도착하는지, 진짜 서버를 켜서 확인한다."""

import json
import time

import httpx2

from server import live


def test_장면을_보내면_열려_있는_휴대폰에_바로_뜬다(address):
    with httpx2.Client(base_url=address, timeout=5) as phone:
        phone.get("/t/T1")
        phone.post("/api/tables/T1/guard")
        with phone.stream("GET", "/api/tables/T1/stream") as stream:
            messages = (json.loads(line[6:]) for line in stream.iter_lines() if line.startswith("data: "))
            assert next(messages)["alerts"] == []

            sent = time.time()
            httpx2.post(f"{address}/api/dev/T1/scene/cover")
            [alert] = next(messages)["alerts"]
            assert alert["title"] == "손이 잔 입구를 가렸어요"
            assert time.time() - sent < 1

    until = time.time() + 3
    while live._screens["T1"] and time.time() < until:
        time.sleep(0.05)
    assert not live._screens["T1"], "닫은 휴대폰 화면은 목록에서 빠져야 해요"


def test_화면이_열려_있어도_서버를_끌_수_있다(address):
    phone = httpx2.Client(base_url=address, timeout=5)
    phone.get("/t/T1")
    stream = phone.send(phone.build_request("GET", "/api/tables/T1/stream"), stream=True)
    assert stream.status_code == 200
