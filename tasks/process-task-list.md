# 3단계: 작업을 하나씩 하기

이 파일은 AI에게 주는 지시문이다. 2단계에서 만든 작업 목록과 함께 준다.

> tasks/process-task-list.md 방식으로 tasks/tasks-prd-server-web.md의 1.1을 해 줘.

## 목표

한 번에 작은 작업 하나만 하고, 사람이 확인한 뒤 다음으로 넘어간다.

## 작은 작업 하나를 할 때

1. 목록에서 다음 작은 작업을 찾고, PRD에서 관련된 요구사항을 읽는다.
2. 그 작업 하나만 한다. 다음 작업에 필요한 것을 미리 만들지 않는다.
3. 관련된 시험을 돌린다.
4. 끝나면 바로 `[ ]`를 `[x]`로 바꾸고 ‘관련 파일’을 실제와 맞춘다. 새로 필요해진 작업은 목록에 더한다.
5. 무엇을 바꿨는지, 사용자가 어디서 확인할 수 있는지 쉬운 말로 알리고 **멈춘다.**
6. 사용자가 “다음”이라고 하면 다음 작은 작업을 한다.

사용자가 “2.0 끝까지 이어서 해 줘”처럼 범위를 정하면 그 안에서는 멈추지 않는다. 범위가 끝나면 멈춘다.

## 큰 작업 하나가 끝났을 때

작은 작업이 모두 `[x]`가 되면 이 순서로 마무리한다.

1. `uv run pytest`로 전체 시험을 돌린다. 실패하면 고친다. 시험을 지우거나 건너뛰게 만들어서 통과시키지 않는다.
2. 확인하려고 만든 임시 파일과 임시 코드를 지운다.
3. 사용자에게 시험 결과와 ‘확인 방법’을 알리고, 승인을 받는다.
4. 승인을 받으면 큰 작업도 `[x]`로 바꾸고 커밋한다.

```powershell
git add -- edge/signals.py tests/test_signals.py tasks/tasks-prd-server-web.md
git diff --cached
git commit -m "feat: 비전 신호를 서버 형식으로 바꾸기" -m "- 신호 6종을 서버 형식으로 변환" -m "- 시험 추가" -m "PRD 서버 구현, 작업 2.0"
```

커밋 제목 앞에는 새 기능이면 `feat:`, 고친 것이면 `fix:`, 문서면 `docs:`를 붙인다.

## 지킬 것

- [브랜치와 PR 절차](../CONTRIBUTING.md)에 따라 변경할 경로만 올린다.
- PRD의 ‘하지 않는 것’은 만들지 않는다. 필요해 보이면 먼저 묻는다.
- `.env`의 키는 커밋, 기록, 대화에 남기지 않는다.
- 막혔다가 고친 일은 `docs/문제해결_기록.md`에 문제, 바꾼 것, 결과로 남긴다. 평가표의 ‘시행착오 및 개선’ 증빙이 된다.
- 시험하지 못한 것은 못 했다고 적는다.

---

원본: [snarktank/ai-dev-tasks](https://github.com/snarktank/ai-dev-tasks)의 `process-task-list.md` (Ryan Carson, Apache License 2.0). 지금 저장소에는 없는 파일이라 [2025년 10월에 지워지기 전 판](https://github.com/snarktank/ai-dev-tasks/blob/62ecb347c2ef5103d3a5b88dd7437b124b1c5241/process-task-list.md)을 썼다. 한국어로 옮기고 이 프로젝트에 맞게 고쳤다. 라이선스 전문은 [LICENSE-ai-dev-tasks.txt](LICENSE-ai-dev-tasks.txt)에 있다.
