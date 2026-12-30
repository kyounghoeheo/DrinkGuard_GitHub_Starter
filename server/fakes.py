"""카메라와 NPU 없이 화면을 시험할 때 쓰는 대역. 실제 감지 결과도, 실제 RAG 답변도 아니다."""

import base64
import time

from contracts.rag import Answer, HelpRequest, Source

from .models import Observation

DELAY_S = 1.2  # 휴대폰에서 '찾고 있어요' 화면도 볼 수 있게 일부러 기다린다

# 조작판 버튼 → 카메라가 보냈을 신호
SCENES: dict[str, tuple[str, Observation | None]] = {
    "pass": ("hand", Observation(action="CLEAR", reason="손이 잔 옆을 지나갔습니다.", evidence_frames=[3])),
    "cover": ("hand", Observation(action="COVER", reason="손이 잔 입구를 가렸습니다.", evidence_frames=[3, 4])),
    "put_in": ("hand", Observation(action="POUR_LIKE", reason="다른 컵이 잔 쪽으로 기울었습니다.", evidence_frames=[3, 5])),
    "moved": ("cup_moved", None),
    "missing": ("cup_missing", None),
    "back": ("cup_back", None),
}

DRAWN_AT = {"cover": 1.7, "put_in": 9.5}  # 장면 → 비전의 모의 입력에서 비슷한 동작이 나오는 때(초)
OFFSETS_MS = [-400, -170, 0, 140, 320, 560]


def drawings(name: str) -> dict:
    """알림에 붙일 그림 6장. 카메라가 보내는 사진처럼 잔 주변만 잘랐다."""
    try:
        import cv2

        from vision.demo import illustrated, sample
    except ImportError:  # 비전 패키지를 빼고 설치한 컴퓨터에서는 알림만 간다
        return {}
    if name not in DRAWN_AT:
        return {}
    frames = []
    for offset in OFFSETS_MS:
        seconds = DRAWN_AT[name] + offset / 1000
        frame, _, hands = sample(seconds, True)
        picture = illustrated(frame, hands, seconds)[109:486, 270:690]
        frames.append(base64.b64encode(cv2.imencode(".jpg", picture)[1]).decode())
    return {"frames": frames, "offsets_ms": OFFSETS_MS, "simulated": True}


def cups() -> dict:
    """컵이 세 개 놓인 그림. 노트북이 컵을 고르라고 보내는 사진과 같다."""
    from edge.cups import picture
    from vision.demo import sample

    frame, [((left, top, right, bottom), _)], _ = sample(0, True)
    boxes = [(left + shift, top, right + shift, bottom) for shift in (-300, 0, 300)]
    for x, y, r, b in boxes:
        frame[y:b, x:r] = frame[top:bottom, left:right]
    return picture(frame, boxes)


_CAMPUS = dict(
    doc_id="doc1",
    title="캠퍼스 안심 소식지, 마약류 이용 성범죄 편",
    org="경찰청·교육부",
    url="https://global.jj.ac.kr/med/community/notice.do?articleNo=72427&attachNo=48923&mode=download",
    page="1쪽",
)
_SILENT_112 = dict(
    doc_id="doc4",
    title="위급상황, 말로 신고하기 어려울 땐 ‘이렇게’",
    org="정책브리핑",
    url="https://www.korea.kr/multi/visualNewsView.do?newsId=148907462",
)
_EMERGENCY = dict(
    doc_id="doc6",
    title="응급환자에 대한 신고",
    org="찾기쉬운 생활법령",
    url="https://www.easylaw.go.kr/CSA/template/hwp/csm/906/1-2-1-4/parsed/content.view.html",
)

_TEXT_112 = Source(**_SILENT_112, quote="국번 없이 ‘112번’으로 ‘위치와 상황’을 문자로 전송해도 신고 접수")
_KEEP_GLASS = Source(**_CAMPUS, quote="피해가 의심된다면 마시던 음료·술잔 등 증거보존")

# 화면을 확인하려고 저장된 문서를 보고 미리 적어 둔 예시다. RAG가 만든 답이 아니다.
_ANSWERS = {
    "report": Answer(
        status="ok",
        text="국번 없이 112로 위치와 상황을 문자로 보내도 신고돼요.",
        steps=[
            "112에 지금 있는 위치와 상황을 문자로 보내세요.",
            "위치를 설명하기 어려우면 경찰이 문자로 보내는 링크를 눌러 위치를 보내세요.",
            "마시지 말고, 버리지도 말고 음료와 잔을 그대로 두세요.",
        ],
        sources=[
            _TEXT_112,
            Source(**_SILENT_112, quote="경찰이 발송한 ‘보이는 112’ 링크를 클릭해 주변 영상 및 위치 정보 전송"),
            _KEEP_GLASS,
        ],
    ),
    "nearby": Answer(
        status="ok",
        text="112에 전화한 뒤 경찰관 안내에 따라 숫자 버튼을 누르세요. 말하지 않아도 돼요. 112로 문자를 보내도 신고돼요.",
        sources=[
            Source(
                **_SILENT_112,
                quote="경찰관의 안내에 따라 가볍게 숫자 버튼을 ‘똑똑’ 누르면 신고가 접수되는 시스템",
            ),
            _TEXT_112,
        ],
    ),
    "check": Answer(
        status="ok",
        text="색이나 냄새로는 약이 들었는지 구별하기 어려워요. 마시지 말고, 버리지도 말고 음료와 잔을 그대로 두세요. "
        "직접 검사를 맡기는 방법은 공식 문서에서 확인하지 못했어요.",
        sources=[
            Source(**_CAMPUS, quote="성범죄에 악용되는 마약류 등은 무색·무취로 음료에 타는 경우 식별하기 어렵고"),
            _KEEP_GLASS,
        ],
    ),
    "drank": Answer(
        status="ok",
        text="119에는 지금 있는 위치와 몸 상태, 어떻게 된 일인지 알려 주세요. "
        "소변을 보거나 씻지 말고, 경찰의 도움을 받아 검사를 받으세요.",
        sources=[
            Source(**_EMERGENCY, quote="응급상황이 발생한 경위와 환자의 상태"),
            Source(**_CAMPUS, quote="소변을 보거나 몸을 씻지 않고 경찰의 도움을 받아"),
        ],
    ),
}


def answer(request: HelpRequest) -> tuple[Answer, dict]:
    time.sleep(DELAY_S)
    return _ANSWERS.get(request.topic) or Answer(status="no_evidence"), {"calls": []}
