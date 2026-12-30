# C · 웹, QR과 알림

이준혁이 서버와 카메라 통신을 함께 담당한다. [요구사항](../tasks/prd-server-web.md) · [검증 목록](../tasks/tasks-prd-server-web.md) · [실행 방법](../README.md#서버-켜기)

| 경로 | 화면 | 코드 |
|---|---|---|
| `/table/T1` | 휴대폰에서 접속할 QR | [table.html](table.html), [table.js](table.js) |
| `/t/T1` | 감시 시작과 종료, 개인 알림, 도움 버튼과 직접 질문 | [guest.html](guest.html), [guest.js](guest.js) |
| `/dev` | 서버 컴퓨터의 시험 조작판 | [dev.html](dev.html), [dev.js](dev.js) |

감시를 시작한 휴대폰만 해당 알림을 읽는다. 알림과 도움 요청의 데이터 형식은 [연결 규격](../docs/contracts.md), 화면 및 접근 범위는 [화면 시험](../tests/test_web.py)과 [세션 시험](../tests/test_guest.py)에서 확인한다. 배포 자료에는 [글꼴과 이미지 이용 조건](LICENSES.txt)을 함께 둔다.
