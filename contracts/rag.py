"""RAG의 입력과 출력. 화면·서버를 바꿔도 이 형식만 맞으면 그대로 붙는다."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

Action = Literal["TIP", "DROP", "COVER", "POUR", "MOVE", "BLIND"]
Topic = Literal["drank", "report", "nearby", "check", "question"]


class HelpRequest(BaseModel):
    """topic은 도움 버튼, 나머지는 비전 handoff/cases.json의 값이다."""

    topic: Topic
    question: str = Field(default="", max_length=300)
    # 직접 질문 화면에서 앞서 물은 말. "그건 어디서 해요?" 같은 이어 묻기에 쓴다.
    history: list[Annotated[str, Field(max_length=300)]] = Field(default=[], max_length=3)
    actions: list[Action] = []  # header.actions
    level: str = ""  # mock_phone.level
    message: str = ""  # mock_phone.message


class Source(BaseModel):
    doc_id: str
    org: str
    title: str
    url: str
    page: str = ""
    quote: str  # 근거로 쓴 문단
    summary: bool = False  # 원문이 아니라 요약해 둔 문단이면 True


class Answer(BaseModel):
    status: Literal["ok", "no_evidence", "error"]
    # 카메라가 본 것. 문서 안내(text, steps)와 섞지 않고 따로 보여 준다.
    observed: str = ""
    text: str = ""  # 질문에 대한 답(문장)
    steps: list[str] = []
    sources: list[Source] = []
    # npu: 모델이 쓴 답 / offline: 키 없이 문단만 찾음 / fallback: 모델 실패로 문단만 보여 줌
    engine: Literal["npu", "offline", "fallback"] = "offline"
