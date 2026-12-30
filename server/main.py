"""서버의 시작점. 화면 파일을 내보내고 나머지 주소를 모은다."""

import asyncio
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import segno
from fastapi import Cookie, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from . import answers, camera, config, dev, guest, store
from .access import Table

WEB = config.ROOT / "web"
GuestFile = Literal[
    "about.html", "situations.html",
    "guest.js", "table.js", "style.css", "icon.svg", "wanted-sans.woff2",
    "glass.webp", "glass-lit.webp", "ring.webp", "ring-near.webp",
    "light-red.webp", "light-red-still.webp", "light-amber.webp", "light-amber-still.webp",
]
HEAVY = {".webp": "image/webp", ".woff2": "font/woff2"}  # 윈도우는 이 형식의 이름을 모를 수 있어 직접 적는다


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.open_db(config.DB_PATH)
    if config.RAG == "real":
        threading.Thread(target=answers.prepare, daemon=True).start()
    watching = asyncio.create_task(camera.watch_connection())
    yield
    watching.cancel()


# 주소 목록(/docs)은 누구나 열 수 있게 되어 있어서 끄고, dev.py에서 팀원에게만 연다.
app = FastAPI(title="드링크 스파이킹 예방 서비스", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(guest.router)
app.include_router(camera.router)
app.include_router(dev.router)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")  # 고친 화면이 휴대폰에 바로 보이게
    if not request.url.path.startswith("/docs"):
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'self'"
    return response


@app.get("/")
async def home() -> RedirectResponse:
    return RedirectResponse("/dev")


@app.get("/t/{table_id}")
async def guest_page(request: Request, table_id: Table, phone: Annotated[str | None, Cookie()] = None) -> FileResponse:
    """QR이 여는 화면. 처음 온 휴대폰에는 이름표(쿠키)를 붙여 다른 휴대폰과 구분한다."""
    page = FileResponse(WEB / "guest.html")
    if phone is None:
        page.set_cookie(
            "phone",
            secrets.token_urlsafe(16),
            max_age=12 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
        )
    return page


@app.get("/table/{table_id}")
async def table_page(table_id: Table) -> HTMLResponse:
    """테이블에 놓는 QR. 알림은 손님 휴대폰에만 뜨고, 이 화면에서는 주소가 바뀔 때 QR만 바뀐다."""
    url = config.phone_url(table_id)
    qr = segno.make(url, error="m").svg_inline(omitsize=True) if url else "<p>QR을 만들고 있어요. 30초쯤 걸려요.</p>"
    page = (WEB / "table.html").read_text(encoding="utf-8")
    return HTMLResponse(page.replace("{{qr}}", qr).replace("{{minutes}}", str(config.PHOTO_MINUTES)))


@app.get("/web/{name}")
async def web_file(name: GuestFile) -> FileResponse:
    """손님에게 보여도 되는 파일만 내보낸다. 조작판 파일은 dev.py가 팀원에게만 준다."""
    heavy = HEAVY.get(Path(name).suffix)
    if heavy is None:
        return FileResponse(WEB / name)
    # 그림과 글꼴은 화면을 열 때마다 다시 받지 않게 한 시간 동안 휴대폰에 둔다.
    return FileResponse(WEB / name, media_type=heavy, headers={"Cache-Control": "max-age=3600"})
