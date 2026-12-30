# DrinkGuard Vision v4 · Furiosa Gemma 4

> **2026-12-29 안내** · 이 문서의 bat 파일은 모두 `vision/bat/`에 있고, `ai/` 폴더는 맨 위에 있다. 여기 적힌 실행 파일은 서버 없이 비전 창에서 바로 NPU를 부른다. 휴대폰 알림까지 이어서 돌리는 방법은 [맨 위 README](../README.md)에 있다. ‘QR 담당자 연동’의 8765번 주소는 쓰지 않는다. 우리 서버는 `server/vlm.py`에서 `ai/`를 바로 부른다. 이 문단 아래는 구본준 님이 쓴 문서 그대로다.

기존 v4 폴더에서 실행한다. 현재 PC는 상위 폴더의 Python 3.12 가상환경과 모델을 재사용한다. 기존 run.bat과 demo.bat은 로컬 전용이다.

## 실행

1. npu_check.bat으로 인증, 글자 응답, 도형 1장과 6장 순서 검사, 합성 사건 4건을 시험한다. 실제 프로젝트 API를 사용하며 카메라는 열지 않는다.
2. npu_demo.bat을 열어 전송 안내를 확인하고 **자리 비움**을 누른다. 모의 동작은 반복되며 실행 중 계속 API를 사용한다. **자리 돌아옴**으로 새 사건 수집을 중단한다. 늦게 도착한 결과도 **AI 판독 기록**에서 최근 4건을 볼 수 있다.
3. npu_run.bat은 카메라를 사용한다. 컵을 고정하고 테이블과 동의한 참가자의 손만 보이는 상태에서 사용한다. 얼굴이나 개인정보가 없는 승인된 환경에서만 전송한다. 정면 얼굴 감지 시 해당 사건 전송을 막지만 자동 검사는 얼굴을 놓칠 수 있다. 다른 식별 정보는 자동 제거되지 않는다.
4. 사용 후 창을 닫는다. 이미 서버에 보낸 요청은 회수할 수 없다. 프로그램은 사진과 API 키를 결과 파일에 쓰지 않는다. 실시간 API에는 최근 100건을 유지한다. 사건별 기록은 PC에 자동 저장한다.

## 종료 후 판독 기록 확인

**npu_history.bat**을 더블클릭하면 PC의 기본 브라우저에서 실행별 기록이 열린다. 서버와 카메라 없이 볼 수 있다. 가장 최근 실행이 위에 나온다. 미리보기만 실행한 경우와 보호 중 사건이 없었던 경우도 구분한다. 새 기록을 보려면 다시 실행한다.

- outputs/실행폴더/npu_results.csv에 완료·실패 사건별로 한 줄씩 저장한다. 첫 사건 종료 시 파일이 생긴다. 실행 중에는 엑셀에서 이 파일을 열어 잠그지 않는 것이 좋다.
- 같은 폴더의 npu_events.jsonl에는 미리보기 시작, 보호 시작, 감지, 완료·실패 시점을 구분하는 상태 기록이 남는다. CSV가 잠겨도 이 파일로 이력을 조회할 수 있다.
- detected_at과 finished_at은 UTC 시각이며 HTML은 PC 현지 시각으로 표시한다. api_ms는 재시도를 포함한 API 호출 시간, latency_ms는 대기열 진입부터 정상 판독까지, total_ms는 감지부터 완료 또는 실패 처리까지 걸린 시간이다. 휴대폰 표시 시간은 포함되지 않는다.
- 판독 도중 창을 닫으면 남은 요청은 stopped로 기록한다. 정상 종료 전 사진을 다 모으지 못하면 insufficient_frames로 기록한다. 강제 종료로 최종 상태가 없으면 판독 중 또는 종료 기록 없음으로 표시한다.
- 이력은 로컬에 보관된다. 삭제하려면 해당 세션의 npu_events.jsonl과 npu_results.csv를 삭제하고 npu_history.bat을 다시 실행해 outputs/npu_history.html을 갱신한다. 기존 실행의 메모리 전용 결과는 복원되지 않는다.

## 모델 선택과 비교

- npu_run.bat과 npu_demo.bat은 Gemma 4를 사용한다. 기존 실행 방법은 그대로다.
- exaone_run.bat은 카메라, exaone_demo.bat은 합성 시연, exaone_check.bat은 서버와 6장 연동 검사다. EXAONE은 max_tokens 4096과 enable_thinking=false로 요청한다. 판독 기록의 model_setting은 thinking_off다. 최종 답변만 사용한다.
- npu_compare.bat은 실제 서버에 두 모델 합계 16건의 요청을 보내 합성 8장면을 비교한다. 촬영이나 실제 사진 입력은 없다. 결과 폴더는 outputs 아래 실행 시각 뒤에 _comparison이 붙는다. comparison.csv는 개별 응답과 실패 사유, summary_models.csv는 모델별 집계다.
- 결과를 비교할 때는 모델명과 설정, 프롬프트 버전을 확인한다. 과거 기록의 설정 값이 비어 있으면 기록 당시 설정을 별도로 확인한다.

## 연결 경로

Windows 앱이 https://endpoint.access.furiosa.dev/v1/chat/completions 에 직접 요청한다. 기본 모델은 furiosa-ai/gemma-4-31B-it-FP8-block 이며 EXAONE 전용 실행 파일에서는 furiosa-ai/EXAONE-4.5-33B-FP8을 사용한다. 별도 SSH 접속은 필요 없다. VS Code Remote-SSH의 furiosa 대상과 이 API는 서로 다른 접속 경로다. SSH 서버에 프로그램이나 키를 복사하지 않는다.

키는 환경 변수 FURIOSA_API_KEY 또는 로컬 프로젝트의 기존 전용 키 파일에서 읽는다. 환경 변수가 우선이다. 키를 공유하거나 폴더 전체를 압축해 전달하지 않는다. .gitignore는 ZIP에 적용되지 않는다.

- http_401, http_403이면 프로젝트 키의 유효기간과 모델 권한을 확인한다. SSH 로그인만으로 이 권한이 바뀌지 않는다.
- connection_error이면 인터넷과 HTTPS 연결을 확인한다. 일시적인 연결 오류는 한 번 재시도한다.
- insufficient_frames는 6장 부족, queue_full은 대기열 4건 초과, face_detected는 얼굴 감지에 따른 전송 차단이다. 실패 시 감지 시각과 행동은 유지하고 AI 등급은 비운다.
- 포트가 이미 사용 중이면 PowerShell에서 .\\npu_run.bat --port 8766 으로 실행한다.

## QR 담당자 연동

같은 PC에서 구동하는 팀 백엔드에서 GET http://127.0.0.1:8765/events 를 약 0.5초 간격으로 조회한다. 휴대폰 브라우저에서 직접 접속할 수 없다. 휴대폰에 전달할 때 백엔드가 QR 세션별 접근 권한을 검증하고 해당 session_id의 사건만 선택해야 한다. API 키나 사진을 전달하지 않는다. 화면에는 모델 응답을 일반 텍스트로 표시한다.

- 최상위 session_id와 view가 현재 보호 세션과 관찰 상태다. 보호 종료 시 session_id는 null이다. view는 clear, partial, lost 중 하나다.
- events의 항목을 (session_id, event_id)로 갱신한다. detected_at은 UTC 시각, source는 SIMULATED 또는 카메라 이름, local_actions는 최초 감지 행동이다.
- pending은 즉시 알림, done은 판독 완료, failed는 판독 실패다. pending과 failed의 level은 null이다. 실패 원인은 error로 구분한다.
- done의 level은 L0, L1, L2, UNKNOWN이다. message는 고정 문구, action은 행동 코드, reason은 모델 관찰 근거, evidence_frames는 1~6번 사진 번호, limitation은 관찰 한계다. latency_ms는 사진 수집 후 대기열과 추론 시간을 합친 값이다.
- 최신 컵 상태와 과거 사건 등급은 독립적이다. 늦은 응답으로 현재 상태를 덮어쓰지 않는다. L2는 우선 확인이 필요한 동작을 뜻한다. 어떤 등급도 실제 투입, 성분, 의도 또는 음료의 안전을 증명하지 않는다.

## 검증 범위

2026-12-28 실제 서버에서 도형 6장 두 순서 검사에 통과했다. 합성 시연은 기존 데모 좌표에 손 그림과 기울어지는 병을 추가했다. 프롬프트 v4.2로 한 번에 연속 제출한 4건에서 손끝 접근 두 건은 L1, 놓기와 붓기는 L2였다. 이 그림은 프롬프트 조정에도 사용했으므로 실측 정확도를 나타내지 않는다. 실제 테이블에서 옆 통과, 가림, 집어 놓기, 붓기, 이동, 이탈을 별도로 시험하고 오탐, 누락, 근거 일치, 실패율과 지연을 기록해야 한다.

자동 시험은 .\\launch.bat unittest discover -s tests 로 실행한다. 자동 시험은 실제 API를 사용하지 않는다.

