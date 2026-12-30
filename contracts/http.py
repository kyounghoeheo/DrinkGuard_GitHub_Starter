"""카메라·서버·휴대폰의 전송 규격. docs/contracts.md와 연동 테스트를 함께 확인한다."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .rag import Source

Level = Literal["L0", "L1", "L2", "UNKNOWN"]
HelpType = Literal["report", "nearby", "check", "drank", "free"]


# ── 비전과 NPU → 서버 ─────────────────────────────────────────────


class Observation(BaseModel):
    """NPU가 사진 6장에서 본 것. 이름의 뜻은 ai/prompt.py에 있고, 등급은 rules.py가 정한다."""

    action: Literal["DROP_LIKE", "POUR_LIKE", "TIP", "COVER", "MOVE", "CLEAR", "UNOBSERVABLE"]
    reason: str = ""  # 무엇을 보고 그렇게 판단했는지
    evidence_frames: list[int] = []  # 근거가 된 사진 번호(1~6)


class EventIn(BaseModel):
    # cup_missing은 보던 잔이 안 보일 때, cup_not_found는 감시를 시작하고 아직 한 번도 찾지 못했을 때다
    kind: Literal["hand", "cup_moved", "cup_missing", "cup_not_found", "cup_back", "camera_lost"]
    started_at: AwareDatetime  # 그 일이 시작된 시각. time.time() 값을 그대로 보내면 된다
    frames: list[str] = Field(default=[], max_length=6)  # base64로 바꾼 JPEG. 파일로 저장하지 않는다
    offsets_ms: list[int] = Field(default=[], max_length=6)  # 사진마다 동작이 잡힌 때부터 몇 밀리초 뒤인지
    simulated: bool = False  # 카메라가 아니라 비전의 모의 입력(그림)이면 True
    signals: list[str] = Field(default=[], max_length=10)  # 비전이 잡은 손동작 이름. 예: ["DROP", "TIP"]
    observation: Observation | None = None  # 이미 판독했을 때만. 조작판이 쓴다

    @model_validator(mode="after")
    def _hand_needs_something_to_read(self):
        if self.kind == "hand" and not self.frames and self.observation is None:
            raise ValueError("hand 신호에는 frames나 observation이 있어야 해요")
        if len(self.frames) != len(self.offsets_ms):
            raise ValueError("offsets_ms에는 사진마다 찍힌 때가 하나씩 있어야 해요")
        return self


class EventOut(BaseModel):
    recorded: bool  # 감시 중이 아닐 때 온 신호는 기록하지 않는다
    event_id: int | None = None
    level: Level | None = None  # hand 신호는 판독이 끝나야 정해지므로 비어 있다


class CameraState(BaseModel):
    watching: bool  # False면 카메라 영상을 분석하지 않는다
    session: int | None  # 번호가 바뀌면 새 감시이므로 컵 위치를 다시 잡는다


# ── 서버 ↔ 손님 휴대폰 ────────────────────────────────────────────


class Alert(BaseModel):
    id: int
    level: Level
    label: str
    title: str
    note: str  # 까닭을 덧붙이는 말. 없으면 빈칸
    advice: str
    at: float
    gap: bool  # 잔을 보지 못한 시간이 있는 알림
    until: float | None  # 그 시간이 끝난 시각. 아직 안 보이면 None
    # 함께 보여 줄 사진. 사진마다 동작이 잡힌 때부터 몇 밀리초 뒤인지 적는다.
    # 사진이 없는 알림이거나 지웠으면 None, 얼굴이 잡혀서 보여 주지 않으면 빈 목록이다.
    photos: list[int] | None
    report: str  # 112에 신고할 때 쓸 문장
    closed: bool
    seen: bool


class GuestState(BaseModel):
    """휴대폰 화면은 이 값 하나만 보고 그린다."""

    status: Literal["idle", "busy", "watching", "ended"]
    now: float
    camera: bool
    real_calls: bool
    photo_minutes: int  # 사진을 돌아온 뒤 몇 분까지 두는지
    started_at: float | None = None
    ended_at: float | None = None
    passes: int = 0  # 손이 지나가기만 해서 알리지 않은 횟수
    alerts: list[Alert] = []


class ReportOut(BaseModel):
    sentence: str  # NPU가 쓴 신고 문장. 쓰지 못했으면 빈칸이고, 휴대폰은 Alert의 report를 그대로 쓴다


class ChatIn(BaseModel):
    alert_id: int
    help_type: HelpType
    question: str = Field("", max_length=200)

    @model_validator(mode="after")
    def _free_needs_a_question(self):
        self.question = self.question.strip()
        if self.help_type == "free" and not self.question:
            raise ValueError("질문이 비어 있어요")
        return self


class ChatOut(BaseModel):
    status: Literal["answered", "not_found", "failed"]
    text: str = ""
    steps: list[str] = []  # 차례로 할 일이 있을 때만
    sources: list[Source] = []  # 근거로 쓴 문단
    fake: bool = False  # 임시 답변이면 화면에 표시한다
