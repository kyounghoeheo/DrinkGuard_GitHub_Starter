"""누가 무엇을 쓸 수 있는지 정한다."""

import secrets
from typing import Annotated

from fastapi import Cookie, Depends, Header, HTTPException, Request

from . import config


async def _known_table(table_id: str) -> str:
    if table_id not in config.TABLES:
        raise HTTPException(404, "없는 테이블이에요.")
    return table_id


async def _phone(phone: Annotated[str | None, Cookie()] = None) -> str:
    """QR로 들어올 때 받은 쿠키. '감시를 시작한 휴대폰'인지 이것으로 구분한다."""
    if not phone:
        raise HTTPException(401, "QR을 다시 찍어 주세요.")
    return phone


async def team_only(request: Request, x_edge_key: Annotated[str, Header()] = "") -> None:
    """조작판과 카메라 신호는 서버를 켠 컴퓨터에서만, 또는 EDGE_KEY를 아는 노트북에서만 쓴다."""
    # 인터넷 주소(tunnel.py)로 온 손님도 이 컴퓨터의 cloudflared를 거쳐 들어온다. 그래서 어떤 주소로 열었는지도 함께 본다.
    local = ("127.0.0.1", "localhost", "::1")
    on_this_computer = request.client.host in local and request.url.hostname in local
    knows_key = config.EDGE_KEY and secrets.compare_digest(x_edge_key.encode(), config.EDGE_KEY.encode())
    if not (on_this_computer or knows_key):
        raise HTTPException(403, "서버를 켠 컴퓨터에서만 쓸 수 있어요.")


Table = Annotated[str, Depends(_known_table)]
Phone = Annotated[str, Depends(_phone)]
