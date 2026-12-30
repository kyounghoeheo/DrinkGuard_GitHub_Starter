"""조작판, 기록 내려받기, 주소 목록(/docs). 팀원만 쓴다."""

import csv
import io
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, Response

from . import camera, config, fakes, live, store
from .access import Table, team_only
from .models import CupsIn, EventIn, EventOut

router = APIRouter(dependencies=[Depends(team_only)])
KST = timezone(timedelta(hours=9))


@router.get("/dev")
async def panel() -> FileResponse:
    return FileResponse(config.ROOT / "web" / "dev.html")


@router.get("/web/dev.js")
async def panel_script() -> FileResponse:
    return FileResponse(config.ROOT / "web" / "dev.js")


@router.get("/docs", include_in_schema=False)
async def docs() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/openapi.json", title="주소와 데이터 형식")


@router.get("/openapi.json", include_in_schema=False)
async def openapi(request: Request) -> dict:
    return request.app.openapi()


@router.post("/api/dev/{table_id}/scene/{name}")
async def scene(table_id: Table, name: str) -> EventOut:
    """카메라가 이 장면을 본 것처럼 신호를 보낸다."""
    if name not in fakes.SCENES and name != "cups":
        raise HTTPException(404, "없는 장면이에요.")
    if not live.cameras[table_id].on():
        raise HTTPException(409, "카메라가 꺼져 있어서 장면을 보낼 수 없어요.")
    if name == "cups":
        try:
            drawn = fakes.cups()
        except ImportError:
            raise HTTPException(409, "비전 패키지까지 설치해야 컵 그림을 만들 수 있어요.")
        return camera.ask(table_id, CupsIn(asked=time.time_ns() // 1_000_000, **drawn))
    kind, seen = fakes.SCENES[name]
    event = EventIn(kind=kind, started_at=time.time(), observation=seen, **fakes.drawings(name))
    return camera.handle(table_id, event, source="fake")


@router.post("/api/dev/{table_id}/camera/{on}", status_code=204)
async def switch_camera(table_id: Table, on: bool) -> None:
    if config.CAMERA != "fake":
        raise HTTPException(409, "실제 카메라를 쓰는 중이라 조작판에서 끌 수 없어요.")
    live.cameras[table_id].fake_on = on
    camera.check_connection(table_id)
    live.refresh(table_id)


@router.post("/api/dev/{table_id}/end", status_code=204)
async def force_end(table_id: Table) -> None:
    """감시를 시작한 휴대폰이 없어졌을 때 쓴다. 기록은 지우지 않는다."""
    camera.end(table_id)


@router.get("/api/dev/{table_id}/status")
async def status(table_id: Table) -> dict:
    return {
        "camera": config.CAMERA,
        "camera_on": live.cameras[table_id].on(),
        "rag": config.RAG,
        "npu_key": bool(config.NPU_KEY),
        "watching": store.active_session(table_id) is not None,
        "phone_url": config.phone_url(table_id),
        **{name: [_readable(row) for row in store.export(name)[-20:][::-1]] for name in store.EXPORTS},
    }


@router.get("/api/records/{name}.csv")
async def records(name: str) -> Response:
    if name not in store.EXPORTS:
        raise HTTPException(404, "없는 기록이에요.")
    rows = store.export(name)
    text = io.StringIO()
    writer = csv.writer(text)
    if rows:
        writer.writerow(rows[0].keys())
        writer.writerows([_excel_safe(v) for v in _readable(row).values()] for row in rows)
    return Response(
        text.getvalue().encode("utf-8-sig"),  # 엑셀에서 한글이 깨지지 않게
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )


def _readable(row) -> dict:
    """시각(숫자)을 한국 시간 글자로 바꾼다."""
    values = dict(row)
    for key, value in values.items():
        if value and (key in ("at", "until") or key.endswith("_at")):
            values[key] = datetime.fromtimestamp(value, KST).strftime("%Y-%m-%d %H:%M:%S.%f")[:-5]
    return values


def _excel_safe(value):
    # 손님이 적은 글이 '='로 시작하면 엑셀이 수식으로 실행하므로 글자로 바꾼다.
    return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@" and value else value
