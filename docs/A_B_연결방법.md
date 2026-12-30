# 비전, 사진 판독, RAG를 서버에 이은 방법

초기 통합 이력은 [합치기 기록](합치기_기록.md)에 남겨 두었습니다. 현재 파트별 책임과 데이터 형식은 [연결 규격](contracts.md)에서 확인합니다.

| 하는 일 | 부르는 곳 | 불리는 코드 |
| --- | --- | --- |
| 카메라가 본 일을 서버로 보내기 | `edge/` | `vision/` (구본준) |
| 사진 6장 읽기 | `server/vlm.py` | `ai/` (구본준) |
| 답변과 출처 만들기 | `server/answers.py` | `rag/` (허경회) |

서버를 켜고 http://127.0.0.1:8000/docs 를 열면 주소와 데이터 형식을 모두 볼 수 있습니다. 서버를 켠 컴퓨터에서만 열립니다. 비전과 휴대폰이 주고받는 형식의 원본은 `contracts/http.py`, RAG에 묻고 받는 형식의 원본은 `contracts/rag.py`입니다.

## 비전과 서버 연결 (`edge/`, C가 만듦)

비전 창을 그대로 이어받은 프로그램 `edge/app.py`가 비전과 서버를 잇습니다. 켜는 방법은 [README](../README.md)의 ‘서버와 비전 함께 켜기’에 있습니다.

- **1초마다** `GET /api/tables/T1/state`를 부릅니다. `session`에 번호가 있으면 컵 위치를 고정하고 보기 시작합니다. 번호가 바뀌면 새 감시이므로 다시 고정하고, 비어 있으면(`null`) 풉니다. 5초 넘게 부르지 않으면 서버가 카메라가 꺼진 것으로 보고 손님에게 ‘관찰 불가’를 알립니다.
- **일이 생기면** `POST /api/tables/T1/events`로 보냅니다.

| `kind` | 비전에서 언제 보내나 | 손님에게 보이는 것 |
| --- | --- | --- |
| `hand` | `TIP`, `COVER`, `DROP`, `POUR` 중 하나가 잡히고 사진 6장이 모였을 때 | 판독 결과에 따라 L0(알림 없음), L1, L2 |
| `cup_moved` | `MOVE`가 잡혔을 때. 잔이 새 자리에 1초쯤 가만히 있으면 거기서 다시 고정한다 | L1 “잔이 옮겨졌어요” |
| `cup_missing` | 보던 잔이 안 보일 때. `BLIND`가 잡혔거나, 옮겨진 잔을 3초 동안 다시 찾지 못했을 때 | L1 “잔이 제자리에 보이지 않아요” |
| `cup_not_found` | 감시를 시작하고 3초가 지나도 잔을 한 번도 찾지 못했을 때 | 관찰 불가 시작 |
| `cup_back` | 컵이 다시 보일 때, 새로 고정했을 때. 이미 보이던 중이면 아무 일도 일어나지 않는다 | 안 보인 시간이나 관찰 불가가 끝난 시각 |
| `camera_lost` | 카메라 영상이 끊겼을 때. 10초마다 저절로 다시 연결해 본다 | 관찰 불가 시작 |

함께 보내는 값:

- `started_at`: 그 일이 **시작된** 시각(`time.time()` 값). 알림이 뜰 때까지 걸린 시간을 이 값으로 잽니다.
- `frames`: `hand`일 때만. JPEG 6장을 base64로 바꿔 시간순으로 넣습니다. NPU가 읽고, 알림과 함께 손님에게도 보여 줍니다.
- `offsets_ms`: `hand`일 때만. 사진마다 동작이 잡힌 때부터 몇 밀리초 뒤에 찍혔는지입니다. 예: `[-400, -170, 0, 140, 320, 560]`. 사진 판독 지시문에 들어가고, 휴대폰의 사진 밑에 “0.4초 전”처럼 나옵니다.
- `simulated`: 카메라가 아니라 비전의 모의 입력(그림)이면 `true`. 그림에는 얼굴이 없으므로 얼굴 검사를 건너뜁니다.
- `signals`: `hand`일 때만. 비전이 잡은 신호 이름입니다. 예: `["DROP", "TIP"]`. 서버는 `DROP`이 들어 있는데 NPU가 넣는 모습을 못 보면 L1로 알립니다.

비전 코드에서 빌려 쓰는 이름은 아래와 같습니다. 5차에서 이름이 바뀌면 `edge/guard.py`와 `edge/app.py`도 고쳐야 합니다. `uv run pytest`를 돌리고 `uv run -m edge.app --demo`를 켜 보면 어긋난 곳이 나옵니다.

- `vision/ui.py`의 `Dashboard`: `tick`, `toggle`, `unlock`, `start`, `fail`, `active`, `received`, `last`, `tool`, `item`, `note`, `demo`, `demo_base`
- `vision/state.py`의 `Monitor`: `locked`, `position.status`, `position.start`
- `vision/packet.py`의 `Packets`: `sink`, `pending`, `update`, 넘겨주는 JSON의 `actions`, `offset_ms`, `images`, `source`
- `vision/demo.py`의 `sample`, `illustrated`: 카메라 없이 시연할 때 사진에 손 그림을 얹는 데 씁니다

## 사진 판독 (`ai/` → `server/vlm.py`)

`hand` 신호가 오면 서버가 `read_frames(frames, offsets_ms, simulated)`를 부릅니다. 하는 일은 세 가지입니다.

1. 카메라 사진이면 얼굴이 있는지 봅니다. 있으면 NPU로 보내지 않고 `UNOBSERVABLE`로 답합니다. 손님에게도 사진을 보여 주지 않습니다. `ai/worker.py`와 같은 검사입니다.
2. `ai.prompt.prompt`로 지시문을 만들고 `ai.client.chat`으로 NPU에 사진 6장과 함께 보냅니다.
3. `ai.schema.parse`로 답을 검사합니다. 형식이 틀리면 실패로 칩니다.

NPU의 답 가운데 서버가 쓰는 값은 세 개입니다.

```python
{
    "action": "DROP_LIKE",        # 무슨 동작인지
    "reason": "1번에서 모은 손끝이 4번에서 벌어짐",  # 조작판의 ‘판단 근거’에 남는다
    "evidence_frames": [1, 4],    # 근거가 된 사진 번호
}
```

등급은 `server/rules.py`가 `action`을 보고 정합니다. 구본준 님의 `ai/schema.py`와 등급이 같습니다.

| `action` | 등급 | 손님에게 보이는 말 |
| --- | --- | --- |
| `DROP_LIKE`, `POUR_LIKE` | L2 | 잔에 무언가 넣는 동작이 보였어요 |
| `COVER` | L1 | 손이 잔 입구를 가렸어요 |
| `TIP` | L1 | 손끝이 잔 입구에 다가왔어요 |
| `MOVE` | L1 | 잔이 옮겨졌어요 |
| `CLEAR` | L0 | 알리지 않고 기록만 남김 |
| `UNOBSERVABLE` | UNKNOWN | 이 시간에는 잔을 확인하지 못했어요 |

여기에 규칙이 하나 더 있습니다. 비전의 `signals`에 `DROP`이 있는데 NPU의 답이 `DROP_LIKE`, `POUR_LIKE`, `COVER`가 아니면 L1 “잔 위에서 무언가 놓는 듯한 손동작이 보였어요”로 알립니다.

- 15초 안에 답이 없거나 실패하면 한 번 더 부릅니다. 또 실패하면 ‘관찰 불가’로 알립니다.
- 모델은 `ai/client.py`의 `MODEL`(gemma-4-31B)입니다. EXAONE과 비교하려면 `vision/bat/npu_compare.bat`을 실행합니다.
- 구본준 님이 만든 실행 파일(`vision/bat/npu_run.bat` 등)은 서버 없이 비전 창에서 바로 NPU를 부릅니다. 우리 서버와는 따로 돕니다.

## 알림과 함께 보여 주는 사진 (`server/photos.py`)

NPU로 보낸 사진 6장을 손님에게도 그대로 보여 줍니다. 비전은 고칠 것이 없습니다.

- 알림의 글이 먼저 뜨고, 휴대폰이 사진을 한 장씩 따로 불러옵니다. 사진이 오지 않아도 알림과 도움 버튼은 그대로입니다.
- 휴대폰은 `GET /api/alerts/{알림 번호}/photos/{1~6}`으로 받고, `DELETE /api/alerts/{알림 번호}/photos`로 지웁니다. ‘자리 비움’을 누른 휴대폰만 쓸 수 있습니다.
- 서버의 메모리에만 있습니다. 돌아온 뒤 30분(`server/config.py`의 `PHOTO_MINUTES`)이 지나거나 서버를 끄면 없어집니다.
- 얼굴이 하나라도 잡히면 6장을 모두 보여 주지 않습니다. 얼굴 검사를 할 수 없을 때도 마찬가지입니다. NPU가 읽지 못한 사진은 보여 줍니다.
- 손이 지나가기만 한 것(L0)은 알림이 없으므로 사진도 두지 않습니다.

## 112에 말할 문장 (`server/report.py`)

‘신고하고 싶어요’를 누르면 답변 위에 이런 문장이 나옵니다. 답변을 기다리지 않습니다.

> 강남역 ○○술집입니다. 새벽 1시 20분쯤 자리를 비운 사이 누군가 다른 컵을 제 잔 쪽으로 기울여 무언가 넣는 듯한 모습이 카메라에 보였습니다. 아직 마시지 않았고 사진이 있습니다.

| 부분 | 누가 채우나 |
| --- | --- |
| 가게 이름, 마셨는지 | 손님. 휴대폰 안에서만 이어 붙이고 서버로 보내지 않는다 |
| 시각, “사진이 있습니다” | 휴대폰(`web/guest.js`). 사진을 지웠거나 없으면 뺀다 |
| “누군가 … 카메라에 보였습니다.” | 처음에는 `server/rules.py`에 정해 둔 문장. 손동작 알림이면 `POST /api/alerts/{알림 번호}/report`로 NPU가 자세히 쓴 문장을 받아 바꾼다 |

- NPU에는 알림 문구와 사진 판독의 `reason`만 보냅니다. 사진은 다시 보내지 않습니다. 모델과 부르는 함수는 `ai/client.py`의 것입니다.
- NPU의 문장은 “누군가”로 시작해 “듯한 모습이 카메라에 보였습니다.”로 끝나야 씁니다. 약, 독, 범인, 확실 같은 말이나 숫자가 들어 있으면 버립니다.
- 6초가 넘거나 실패하면 정해 둔 문장이 그대로 남습니다.

## 답변 (`rag/` → `server/answers.py`)

손님이 도움 버튼을 누르거나 질문을 보내면 서버가 `answer(HelpRequest)`를 부르고, 이 함수가 허경회 님의 `Rag().run()`을 부릅니다.

```python
HelpRequest(
    topic="report",      # report, nearby, check, drank, question(직접 질문)
    question="",         # 직접 질문일 때만. 버튼마다 무엇을 찾을지는 rag/prompts.py가 정한다
    history=[],          # 직접 질문일 때, 같은 손님이 앞서 묻고 답을 받은 질문 3개까지
    message="손이 잔 입구를 가렸어요",  # 손님에게 보인 알림
)
```

돌아온 값은 화면에 이렇게 나옵니다.

| `Answer`의 값 | 휴대폰 화면 |
| --- | --- |
| `status`가 `ok` | `text`가 맨 위에, `steps`가 번호를 달고 그 아래에 나온다 |
| `status`가 `no_evidence` | “문서에서 확인할 수 없어요. 급하면 112나 119에 바로 연락하세요.” |
| `status`가 `error`, 28초를 넘김, 오류 | “지금은 답변을 가져오지 못했어요. 급하면 112나 119에 바로 연락하세요.” |
| `sources` | 문서마다 한 줄씩 기관, 제목, 링크. ‘근거가 된 문단 보기’를 누르면 `quote`가 나온다 |
| `engine` | 화면에는 나오지 않고 조작판의 ‘누가 쓴 답’에 남는다 |

- `ok`인데 `sources`가 비어 있으면 서버가 답변을 막습니다.
- `rag/`는 25초가 지나거나 NPU가 실패하면 찾아 둔 문단을 그대로 돌려줍니다(`engine`이 `fallback`). 키가 없을 때도 문단을 그대로 돌려줍니다(`offline`). 그래서 서버는 그보다 긴 28초를 기다립니다.
- ‘이미 마셨어요’와 증상을 적은 질문에는 화면이 119 안내를 먼저 보여 줍니다. 이 문구는 AI가 쓰지 않습니다.
- 서버를 켜면 `rag/`를 뒤에서 미리 불러 둡니다. 문서 색인은 첫 질문 때 한 번 만들어 `rag/.index/`에 두고 다시 씁니다.

## API 키와 호출 기록

키는 `.env`의 `FURIOSA_API_KEY`, `RNGD_API_KEY`, 키 파일 `furiosa_api_key_DONOTCOMMIT.txt` 차례로 찾습니다. 서버가 켜질 때 `server/config.py`가 찾아서 `ai/`와 `rag/`에 똑같이 넘깁니다.

NPU를 부를 때마다 시각, 단계, 모델, 성공 여부, 걸린 시간, 토큰 수가 남습니다. 조작판의 ‘NPU 호출’ 표에서 보고 CSV로 내려받습니다. 평가표의 NPU 실행 로그로 쓸 수 있습니다.

- 사진 판독은 `server/vlm.py`가, 신고 문장은 `server/report.py`가 `npu_call`로 감싸서 남깁니다. `ai.client.chat`이 토큰 수를 돌려주지 않아 토큰 칸은 비어 있습니다.
- 답변은 `rag/`가 남긴 기록을 `server/answers.py`가 옮겨 적습니다. 문서 찾기, 문서 순서 정하기, 근거 판정과 답변이 따로 남습니다.
- 따로 실행하는 스크립트와 노트북에서도 아래처럼 감싸면 같은 표에 남습니다.

```python
from server.store import npu_call  # 이 줄이 .env도 함께 읽는다

with npu_call("시험", "모델 이름") as call:
    response = client.chat.completions.create(...)
    call.usage(response)
```

## 새 버전을 받으면

- **비전과 사진 판독(구본준)**: `vision/`과 `ai/`를 새것으로 바꿉니다. bat 파일은 `vision/bat/`에, 시험은 `vision/tests/`에 넣습니다. 자세한 순서는 [폴더정리_기록.md](폴더정리_기록.md)의 ‘비전 5차를 받으면’에 있습니다.
- **RAG(허경회)**: `rag/`를 새것으로 바꿉니다. 시험은 `rag/tests/`에 넣습니다. 받은 묶음의 `.env`는 옮기지 않습니다.
- 그다음 `uv run pytest`와 `uv run check.py`를 차례로 돌립니다. 여기서 실패하면 이름이나 형식이 바뀐 것이므로 `edge/`, `server/vlm.py`, `server/answers.py`를 맞춰 고칩니다.
- 더 필요한 패키지는 `uv add 패키지이름`으로, 비전에서만 쓰는 것은 `uv add --group vision 패키지이름`으로 더합니다.
