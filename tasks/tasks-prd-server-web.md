# 서버·웹·카메라 통신 작업 목록

PRD: [prd-server-web.md](prd-server-web.md)

하나씩 할 때는 AI에게 이렇게 말한다.

> tasks/process-task-list.md 방식으로 tasks/tasks-prd-server-web.md의 1.4를 해 줘.

## 요구사항별 검증 경로

| 요구사항 | 구현 | 확인할 시험 |
|---|---|---|
| 1~3, 7~9 감시·재연결 | `edge/guard.py`, `edge/link.py`, `server/camera.py` | `tests/test_guard.py`, `tests/test_link.py` |
| 4~6 신호 변환 | `vision/packet.py`, `edge/signals.py`, `contracts/http.py` | `tests/test_signals.py` |
| 10~13 판독·알림 결정 | `server/vlm.py`, `ai/api.py`, `server/rules.py` | `tests/test_vlm.py`, `tests/test_rules.py` |
| 14~15 개인 알림·기록 | `server/guest.py`, `server/store.py`, `web/guest.js` | `tests/test_guest.py`, `tests/test_camera.py`, `tests/test_stream.py` |
| 15 알림과 사진 | `server/photos.py`, `server/guest.py`, `web/guest.js` | `tests/test_photos.py` |
| 16 도움 요청 | `server/answers.py`, `rag/service.py` | `tests/test_answers.py`, `tests/test_contracts.py` |
| 17~19 QR·외부 접근 | `server/tunnel.py`, `server/access.py`, `web/table.js` | `tests/test_tunnel.py`, `tests/test_team.py` |
| 20 112에 말할 문장 | `server/report.py`, `server/rules.py`, `web/guest.js` | `tests/test_report.py` |
| 21 내 잔 고르기 | `edge/cups.py`, `edge/guard.py`, `server/camera.py`, `server/guest.py` | `tests/test_cups.py`, `tests/test_guard.py` |

체크된 하위 작업에는 팀이 앞서 확인한 기록이 포함되어 있다. 실장비·사람의 확인은 자동 시험과 구분한다.

## 관련 파일

새로 만든 것

- `edge/signals.py` - 비전의 사진 묶음을 서버로 보낼 신호로 바꾼다
- `edge/link.py` - 1초마다 서버에 상태를 묻고, 신호를 뒤에서 보낸다
- `edge/guard.py` - 휴대폰에 맞춰 컵을 고정하고 풀며, 잔이 옮겨지거나 안 보이거나 카메라가 끊긴 것을 알린다
- `edge/app.py` - 비전 창을 이어받아 위 세 개를 붙인 프로그램
- `server/tunnel.py`, `web/table.js` - 와이파이가 달라도 열리는 인터넷 주소를 만들고, 열어 둔 QR이 따라가게 한다
- `tests/test_signals.py`, `tests/test_link.py`, `tests/test_guard.py`, `tests/test_tunnel.py` - 위 기능의 시험
- `server/answers.py` - `rag/`에 답변을 맡기고 NPU 호출 기록을 옮겨 적는다
- `check.py` - 휴대폰과 카메라 없이 NPU로 하는 일만 확인한다
- `tests/test_vlm.py`, `tests/test_answers.py` - 사진 판독과 답변을 잇는 부분의 시험
- `docs/합치기_기록.md` - 받은 코드를 어디에 넣었는지, 고칠 점
- `server/photos.py`, `tests/test_photos.py` - 알림과 함께 보여 줄 사진과 그 시험
- `server/report.py`, `tests/test_report.py` - 112에 말할 문장과 그 시험
- `edge/cups.py`, `tests/test_cups.py` - 화면의 컵을 세고, 고르는 사진에서 컵만 남기고 덮기와 그 시험

고친 것

- `contracts/http.py`, `contracts/rag.py` - 비전 신호와 답변 규격
- `server/rules.py` - `DROP` 규칙과 문구, NPU의 답을 등급으로 바꾸는 표
- `server/camera.py`, `server/vlm.py` - 사진을 `ai/`에 넘기고 판단 근거를 기록하기
- `server/guest.py`, `server/store.py`, `server/fakes.py` - 답변을 `rag/`에 맡기고 기록하기
- `edge/send_example.py` - 통신 함수를 `edge/link.py`와 함께 쓰기
- `run.py`, `server/config.py`, `server/main.py`, `server/dev.py`, `web/guest.js` - 인터넷 주소 켜고 끄기, 밖에서 열리는 주소 줄이기, SSE가 없을 때 1초마다 묻기
- `web/guest.html`, `web/guest.js`, `web/style.css`, `web/table.html`, `web/icon.svg`, `server/main.py` - 손님 화면과 테이블 QR의 디자인. 그림(webp)과 글꼴(woff2)도 `web/`에 더함
- `tests/test_rules.py`, `tests/test_camera.py` - `DROP` 규칙 시험
- `tests/test_team.py` - 인터넷 주소로 열리는 것과 막히는 것 시험
- `README.md`, `docs/A_B_연결방법.md`, `docs/기능테스트_기록.md`, `docs/문제해결_기록.md`

### 참고

- 시험은 `uv run pytest`로 돌린다. 한 파일만 돌릴 때는 `uv run pytest tests/test_signals.py`
- `vision/`, `ai/`(구본준 님), `rag/`(허경회 님) 안의 파일은 고치지 않는다.

## 작업

- [x] 0.0 지금까지 끝낸 것
  - [x] 0.1 손님 화면, 서버, 기록을 대역으로 만들기 (12월 25~26일. [기능 테스트 11개](../docs/기능테스트_기록.md) 통과)
  - [x] 0.2 비전 4차를 `vision/`으로 모으고 설치를 `uv sync` 하나로 맞추기 (12월 28일. [폴더정리_기록.md](../docs/폴더정리_기록.md))

- [ ] 1.0 내 노트북에서 둘 다 켜 보고, 되돌릴 지점 만들기
  - [x] 1.1 `uv sync`를 하고 `uv run pytest`가 통과하는지 본다 (12월 28일. 윈도우에서 114개 통과, 창을 띄우는 시험 1개는 건너뜀)
  - [x] 1.2 `uv run run.py`로 서버를 켜서 조작판에서 알림을 한 번 보내 본다
  - [x] 1.3 `uv run -m vision.setup_models`, `uv run -m vision.app`으로 비전을 켜서 내 컵과 손이 잡히는지 본다
  - [x] 1.4 `chore/repo-structure`에서 `.env`, `/data/`, `/models/`가 빠졌는지 확인하고 [PR #1](https://github.com/kyounghoeheo/DrinkGuard_GitHub_Starter/pull/1)을 열었다. [자동 검사 결과](../docs/기능테스트_기록.md#12월-30일-저장소-통합-시험)
  - 확인 방법: 비전 창에서 컵에 네모가, 입구에 타원이 그려진다. PR에서 변경한 파일과 자동 검사 결과를 확인한다.

- [ ] 2.0 비전 신호를 서버 형식으로 바꾸기 (요구사항 4~6, 13)
  - [x] 2.1 `EventIn`에 비전 신호 이름 칸을 더한다. 비워도 되게 해서 조작판과 `edge/send_example.py`가 그대로 돌게 한다
  - [x] 2.2 `DROP` 규칙과 손님에게 보이는 말을 더하고 시험한다
  - [x] 2.3 `edge/signals.py`에 묶음을 신호로 바꾸는 함수를 만든다
  - [x] 2.4 비전 예시 7건(`vision/handoff/cases.json`)과 신호가 섞인 묶음으로 시험한다
  - 확인 방법: `uv run pytest tests/test_signals.py`. 예시 7건 중 손동작 4건은 `hand`로 바뀐다. 5번(옮겨짐)과 6번(안 보임)은 손동작이 아니므로 3.0에서 따로 보낸다. 7번(사진이 모자람)은 보내지 않는다.

- [ ] 3.0 휴대폰으로 비전을 켜고 신호 보내기 (요구사항 1~3, 7~9)
  - [x] 3.1 `edge/link.py`를 만든다. 서버를 껐다 켜도 멈추지 않는지 시험한다
  - [x] 3.2 `edge/app.py`를 만든다. ‘자리 비움’이면 컵을 고정하고 ‘돌아왔어요’면 푼다
  - [x] 3.3 컵을 못 찾았을 때, 안 보이다 다시 보일 때, 카메라가 끊겼을 때를 보낸다
  - [x] 3.4 잔이 옮겨진 뒤 새 자리에서 다시 고정한다
  - [x] 3.5 가짜 판독을 넣은 자동 시험으로 L1과 L2 알림까지 이어지는지 확인한다
  - [x] 3.6 `.env`를 `CAMERA=real`로 바꾸고 모의 입력으로 처음부터 끝까지 돌려 본다 (12월 28일, 리눅스에서)
  - [ ] 3.7 내 노트북에서 실제 휴대폰과 카메라로 아래 ‘확인 방법’을 해 본다. 순서는 [README](../README.md)의 ‘서버와 비전 함께 켜기’
  - 확인 방법: 휴대폰에서 ‘자리 비움’을 누르면 노트북의 비전이 저절로 시작한다. 잔을 옮기면 “잔이 옮겨졌어요”, 치우면 “잔이 제자리에 보이지 않아요”가 온다.

- [ ] 4.0 사진 판독 연결 확인하기 (요구사항 10~12)
  - [x] 4.1 구본준 님의 NPU 코드를 받는다 (12월 28일)
  - [x] 4.2 받은 코드를 `ai/`와 `vision/`에 넣고 `server/vlm.py`에서 부른다. 전체 시험을 돌린다 (12월 28일. [합치기_기록.md](../docs/합치기_기록.md))
  - [x] 4.3 흉내 낸 NPU와 비전의 모의 입력으로 자리 비움부터 답변까지 한 바퀴를 돌린다 (12월 28일, 리눅스). 실제 NPU로도 돌린다 (12월 29일. [기록](../docs/기능테스트_기록.md))
  - [ ] 4.4 내 노트북에서도 `uv run check.py`의 네 줄이 모두 O인지 본다. 순서는 [README](../README.md)의 ‘NPU부터 확인하기’
  - [ ] 4.5 실제 카메라 앞에서 입구 가리기, 집었다 놓기, 물 따르기를 해 본다
  - 확인 방법: 손으로 입구를 가리면 L1, 물을 따르면 L2 알림이 온다. 조작판의 ‘NPU 호출’ 표에 모델과 걸린 시간이 남는다.

- [ ] 5.0 RAG 연결 확인하기 (요구사항 16)
  - [x] 5.1 허경회 님의 코드를 `rag/`에 넣고 `server/answers.py`에서 부른다. 전체 시험을 돌린다 (12월 28일)
  - [ ] 5.2 `.env`를 `RAG=real`로 바꾸고 도움 버튼 4개와 직접 질문을 눌러 본다
  - [x] 5.3 시험 질문으로 답변 품질을 재고 표를 남긴다 (12월 29일, 실제 NPU. 문서 20건으로 65개 중 62개. [표](../docs/실제NPU_기록_12월29일/답변_채점.csv))
  - [ ] 5.4 답변 내용이 맞는지 사람이 읽고 그 표의 ‘내용 채점(사람)’ 칸을 채운다
  - [x] 5.5 허경회 님이 더한 공식 문서 14건을 넣고 버튼, 시험 질문, 한 바퀴를 실제 NPU로 다시 확인한다 (12월 29일. [기록](../docs/기능테스트_기록.md))
  - 확인 방법: 답변 아래에 문서 이름과 링크가 나온다. “무슨 약을 넣었나요?”에는 확인할 수 없다고 답한다.

- [ ] 6.0 실제 장비로 끝까지 시험하기 (성공 기준)
  - [ ] 6.1 실제 휴대폰과 카메라로 기능 테스트 11개를 다시 하고 [기록](../docs/기능테스트_기록.md)의 오른쪽 칸을 채운다
  - [x] 6.2 투입 동작 감지부터 휴대폰에 알림이 표시될 때까지 [10회 측정](../docs/시연20번_12월30일/번호별_결과.csv)했다. 중앙값은 3.8초(3.46\~4.31초)였다.
  - [ ] 6.3 지나가기만 했는데 온 알림과, 가렸는데 안 온 알림을 세어 적는다
  - [ ] 6.4 발표 순서대로 연속 3번 해 본다 (12월 30일 낮 12시까지)
  - 확인 방법: 노트북을 만지지 않고 휴대폰만으로 발표 순서가 끝까지 된다.
  - [12월 30일 실기기 시험](../docs/시연20번_12월30일/README.md)에서 빈손 통과 10회에는 알림이 없었다. 머그컵 입구를 가리고 사탕을 넣은 추가 시험 1회에는 L1이 떴다. 가림 동작을 반복해 누락 횟수를 확인하고, 6.1의 남은 항목과 6.4의 연속 시연을 확인해야 한다.

- [ ] 7.0 와이파이가 달라도 QR로 들어오기 (요구사항 17~19)
  - [x] 7.1 `server/tunnel.py`를 만든다. 서버를 켜면 인터넷 주소를 만들고, 만들지 못하면 같은 와이파이 주소를 쓴다
  - [x] 7.2 QR 화면이 새 주소를 저절로 따라가게 한다
  - [x] 7.3 조작판, 기록, `/docs`, 카메라 신호 주소가 인터넷 주소로 열리지 않는지 시험한다
  - [x] 7.4 SSE가 막힌 주소에서도 알림이 1초 안에 오는지, 연결이 끊기면 휴대폰이 알려 주는지 확인한다
  - [ ] 7.5 내 노트북에 cloudflared를 설치하고, 와이파이를 끈 휴대폰으로 QR을 찍어 본다. 순서는 [README](../README.md)의 ‘와이파이가 달라도 열리게 하기’
  - 확인 방법: 휴대폰이 LTE인 채로 QR을 찍어 ‘자리 비움’을 누르고, 조작판이나 실제 잔으로 알림을 받는다. 휴대폰에서 그 주소 끝을 `/dev`로 바꾸면 조작판이 열리지 않는다.

- [ ] 8.0 손님 화면 디자인 바꾸기
  - [x] 8.1 손님 화면과 테이블 QR에 새 색, 글꼴, 그림을 입힌다. 버튼 구성과 문구는 그대로 둔다
  - [x] 8.2 화면이 쓰는 파일이 모두 열리는지 시험한다(`tests/test_web.py`)
  - [ ] 8.3 휴대폰으로 열어 눈으로 확인한다
  - 확인 방법: 시작, 지켜보는 중, 알림(L1, L2, 관찰 불가), 답변 화면을 휴대폰으로 넘겨 보며 잘리거나 겹친 글자가 없는지 본다.

- [ ] 9.0 실제로 써 보고 더한 것 (요구사항 13, 15, 20, 21)
  - [x] 9.1 보던 잔이 안 보이면 카메라가 끊긴 것과 나눠 “잔이 제자리에 보이지 않아요”(L1)로 알린다
  - [x] 9.2 손동작 알림과 함께 사진 6장을 보여 준다
  - [x] 9.3 ‘신고하고 싶어요’에 112에 말할 문장을 보여 준다
  - [x] 9.4 컵이 여러 개면 휴대폰에서 내 잔을 고르게 한다
  - [ ] 9.5 실제 카메라와 휴대폰으로 확인한다
  - 확인 방법: 잔을 화면 밖으로 치우면 L1 알림이 온다. 손으로 입구를 가리면 알림 글이 먼저 뜨고 사진 6장이 이어서 나온다. ‘사진 지우기’를 누르면 사라진다. ‘신고하고 싶어요’를 누르면 문장이 바로 나오고, 가게 이름을 적으면 문장에 들어간다. 컵 두 개를 놓고 ‘자리 비움’을 누르면 고르는 화면이 나오고, 고르지 않은 컵에 손을 대면 알림이 오지 않는다.
