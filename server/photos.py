"""알림과 함께 손님에게 보여 줄 사진. 파일에도 기록(DB)에도 쓰지 않고 서버의 메모리에만 둔다.

돌아온 뒤 config.PHOTO_MINUTES분이 지나거나, 손님이 먼저 지우거나, 서버를 끄면 없어진다.
"""

import time
from typing import NamedTuple

from . import config, store


class Photos(NamedTuple):
    session_id: int
    offsets_ms: list[int]  # 사진마다 동작이 잡힌 때부터 몇 밀리초 뒤인지
    jpegs: list[bytes]  # 시간순. 얼굴이 잡혀서 보여 주지 않을 때는 둘 다 빈 목록이다


_kept: dict[int, Photos] = {}  # 알림 번호 → 사진


def keep(event_id: int, photos: Photos) -> None:
    _kept[event_id] = photos


def of(event_id: int) -> Photos | None:
    return _kept.get(event_id)


def delete(event_id: int) -> None:
    _kept.pop(event_id, None)


def delete_old() -> None:
    """돌아온 뒤 정한 시간이 지난 사진을 지운다. camera.py가 1초마다 부른다."""
    for event_id, photos in list(_kept.items()):
        ended_at = store.ended_at(photos.session_id)
        if ended_at and time.time() - ended_at >= config.PHOTO_MINUTES * 60:
            delete(event_id)
