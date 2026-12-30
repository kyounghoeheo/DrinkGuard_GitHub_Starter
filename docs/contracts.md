# 파트 간 연결 규격

| 보내는 쪽 | 받는 쪽 | 형식과 책임 | 실행 가능한 예 |
|---|---|---|---|
| 비전 | 카메라 연결 프로그램 | [Packets](../vision/packet.py)가 6장을 모으면 [hand_event](../edge/signals.py)가 서버 입력으로 바꾼다. | [7개 합성 사례](../tests/test_signals.py) |
| 카메라 | 서버 | [EventIn / EventOut / CameraState / CupsIn](../contracts/http.py). 서버가 현재 감시 상태를 확인하고 사진을 판독한다. | [카메라 테스트](../tests/test_camera.py), [내 잔 고르기 테스트](../tests/test_cups.py) |
| 서버 | NPU | [read_frames](../server/vlm.py)가 장수, 순서, 실사 얼굴 검사를 맡는다. [inspect_frames](../ai/api.py)는 판독 후 Observation을 돌려준다. | [판독 테스트](../tests/test_vlm.py) |
| 웹 | 서버 | [ChatIn / ChatOut / GuestState / ReportOut](../contracts/http.py). 휴대폰은 자기 세션의 알림과 사진만 읽는다. | [손님 화면 테스트](../tests/test_guest.py), [사진 테스트](../tests/test_photos.py), [신고 문장 테스트](../tests/test_report.py) |
| 서버 | RAG | [HelpRequest / Answer / Source](../contracts/rag.py). [서버 연결부](../server/answers.py)가 Rag.run의 답변과 호출 기록을 분리한다. | [답변 테스트](../tests/test_answers.py) |

형식은 `contracts/`에서 한 번만 정의한다. 이전 `server.models`와 `rag.schemas` 경로도 같은 타입을 반환한다. 구조가 바뀌면 보내는 쪽과 받는 쪽의 예시, [통합 시험](../tests/test_contracts.py)을 같은 PR에서 갱신한다. 실행 중인 서버의 `/docs`에서 실제 HTTP 명세를 확인한다.

## 카메라에서 휴대폰까지

1. 휴대폰이 `POST /api/tables/T1/guard`로 감시를 시작한다. 카메라는 `GET /api/tables/T1/state`로 받은 감시 번호가 바뀌면 이전 컵 고정을 해제한다. 물을 때마다 `?cups=`에 지금 보이는 컵의 수를 함께 보낸다. 카메라용 설정은 [edge/config.py](../edge/config.py)에서 읽는다.
2. 묶음의 `images`, `offset_ms`는 각각 `frames`, `offsets_ms`가 된다. 시각은 6장과 같은 순서이며 단위는 ms다. `offset_ms`의 마지막 값과 현재 시각으로 `started_at`을 구한다. `MOVE`, `BLIND`만 있는 장면은 이 경로에서 제외한다.
3. `POST /api/tables/T1/events`가 보낸 `recorded=true`는 손동작 판독을 접수했다는 뜻이다. 이때 `level`과 `event_id`는 비어 있을 수 있다. 감시 중이 아니면 `recorded=false`다. 불완전한 묶음은 비전이 전송하지 않는다.
4. [서버 규칙](../server/rules.py)이 판독 결과와 신호를 합쳐 등급을 정한다. L0은 기록, L1은 확인, L2는 우선 확인, UNKNOWN은 관찰 불가다. 보던 잔이 안 보이면 `cup_missing`으로 L1, 시작하고 잔을 한 번도 찾지 못하면 `cup_not_found`로 UNKNOWN이 된다. 영상으로 음료 성분이나 안전을 판정하지 않는다. 손동작 판독 실패는 한 번 재시도한 뒤 관찰 불가로 기록한다.
5. `GET /api/tables/T1/stream`은 화면 상태를 SSE로 전달한다. `GET /api/tables/T1/me`는 현재 상태를 다시 읽는다. `DELETE /api/tables/T1/guard`는 감시를 시작한 휴대폰이 호출한다. 다른 휴대폰에 사진이나 상세 알림을 보내지 않는다.
6. 손동작 알림에는 판독한 사진 6장이 딸린다. `GuestState`의 `alerts[].photos`에는 사진마다의 시각만 있고, 휴대폰이 `GET /api/alerts/{알림 번호}/photos/{1~6}`으로 한 장씩 받는다. 얼굴이 잡혀 보여 주지 않으면 빈 목록, 사진이 없거나 지웠으면 `null`이다.
7. 컵이 여러 개면 카메라가 `POST /api/tables/T1/cups`로 컵만 남기고 덮은 사진과 컵의 자리(`CupsIn`)를 보낸다. 휴대폰은 `GuestState`의 `cups`를 보고 `GET /api/tables/T1/cups/{질문 번호}`로 사진을 받아 `POST /api/tables/T1/cups/{질문 번호}/{컵 번호}`로 고른다. 카메라는 `CameraState`의 `asked`와 `picked`로 손님이 고른 컵을 안다.

## 도움 요청

관찰은 화면의 알림에, 안내는 문서 근거와 함께 답변에 표시한다. HTTP 예시는 다음과 같다.

```json
{"alert_id": 1, "help_type": "free", "question": "잔을 어떻게 해야 하나요?"}
```

`alert_id`는 해당 휴대폰이 실제로 받은 값으로 바꾼다. `POST /api/chat`의 네 버튼은 `report`, `nearby`, `check`, `drank`다. 직접 질문 `free`는 RAG에서 `question`이 된다. 웹 질문은 최대 200자, RAG 내부 입력은 300자이며 최근 답변된 질문 세 개까지만 포함한다.

`report` 버튼을 누르면 답변과 별도로 112에 말할 문장이 나온다. 휴대폰은 알림에 들어 있는 `report` 문장을 먼저 보여 주고, `POST /api/alerts/{알림 번호}/report`로 NPU가 자세히 쓴 문장(`ReportOut`)을 받아 바꾼다. 빈칸이 오면 처음 문장을 그대로 쓴다.

| RAG 결과 | 웹 상태 | 화면 처리 |
|---|---|---|
| ok와 출처 | answered | 본문 또는 단계와 근거 링크 |
| no_evidence | not_found | 확인 불가 |
| error, 시간 초과, 출처 없는 ok | failed | 답변 실패 표시와 기존 도움 버튼 유지 |

일반적인 모델 장애는 RAG가 문단 검색으로 대체할 수 있다. 이때 엔진 표시는 `fallback`이다. API 키 없이 문단을 검색하면 `offline`이다. 두 경로 모두 원격 추론 성공으로 세지 않는다.

## 공개 범위와 한계

- `edge/`에서 서버나 NPU를 초기화하지 않는다. 카메라 노트북은 CAMERA, PORT, EDGE_KEY 설정을 사용한다. 별도 컴퓨터에 배포할 때는 그 컴퓨터에 NPU 키를 복사할 필요가 없다.
- 감시 번호는 카메라의 대기열 관리에 쓰인다. 현행 POST 본문에는 서버 감시 번호나 재전송 식별자가 없다. 끊김 직후의 중복 전송과 세션 교차 방지는 별도 개선·시험 항목이다.
- 사진은 메모리로만 전달하고 파일로 저장하지 않는다. 알림에 딸린 사진은 돌아온 뒤 30분이 지나면 지운다. 실제 사진, API 키, 개인 식별 정보는 이슈·커밋·시험 결과에서 제외한다.
