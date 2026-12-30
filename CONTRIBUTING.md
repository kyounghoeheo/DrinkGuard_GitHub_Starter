# 세 파트가 같은 버전에서 작업하는 방법

한 작업 브랜치에 실행 코드 전체가 들어간다. 각자 담당한 파일만 변경하고, 다른 파트에서 병합한 결과는 `origin/main`에서 가져온다. 반영 순서는 **이슈 → 작업 브랜치 → 테스트 → PR → 팀원 검토 → main 병합**이다.

| 담당 | 변경 경로 | 작업 예시 | 기준 |
|---|---|---|---|
| 구본준 | `vision/`, `ai/` | `feat/vision-npu` | [비전·NPU](tasks/tasks-prd-vision-npu.md) |
| 허경회 | `rag/` | `feat/rag-docs`, `fix/rag-search` | [RAG](tasks/tasks-prd-rag.md) |
| 이준혁 | `edge/`, `server/`, `web/` | `feat/server-web` | [서버·통신·화면](tasks/tasks-prd-server-web.md) |
| 관련 파트 공동 | `contracts/`, `tests/test_contracts.py` | `fix/event-contract` | [연결 규격](docs/contracts.md) |

## 1. 작업 시작

처음 한 번 저장소를 복제하고, [설치 방법](README.md#가상환경-만들기-처음-한-번)을 따른다. 이미 복제했다면 기존 폴더를 쓴다. GitHub Issues에서 담당 양식을 선택하고 작업 번호를 남긴다. 새 기능은 [요구사항과 작업 목록](README.md#ai에게-일-맡기기-3-file-system)을 먼저 정리한다.

아래 PowerShell 예시는 RAG 문서 추가 작업이다. 작업마다 내용에 맞게 브랜치 이름을 바꾼다. `git status --short`에 작업 중인 파일이 보이면 먼저 현재 브랜치에 필요한 파일만 커밋한다.

```powershell
git status --short
git switch main
git pull --ff-only origin main
git switch -c feat/rag-docs
```

기존 로컬 브랜치로 돌아올 때는 `git switch feat/rag-docs`를 쓴다. 팀원의 원격 브랜치를 처음 확인하려면 `git fetch origin` 후 `git switch --track origin/feat/vision-npu`처럼 실제 브랜치 이름을 쓴다. 내 작업으로 돌아와 최신 공통 변경을 합치는 방법은 다음과 같다.

```powershell
git switch feat/rag-docs
git fetch origin
git merge origin/main
```

충돌이 나면 양쪽 변경을 확인한 뒤 수정한 파일만 추가하고 `git merge --continue`를 실행한다. 병합을 중단하려면 진행 중인 병합에서 `git merge --abort`를 사용한다.

## 2. 변경과 검사

- RAG 문서는 `rag/docs/`에 추가한다. 고유 ID, 원문 링크와 이용 조건을 확인하고 `rag/data/questions_added.json`에 질문과 기대 출처를 넣는다. 같은 질문의 기존 답변과 변경 후 인용을 비교한다.
- 서버와 카메라가 주고받는 형태를 바꿀 때는 보내는 코드, 받는 코드, [연결 규격](docs/contracts.md), 연동 시험을 함께 고친다.
- API 키, 개인 질문, 실제 사진과 영상, 생성한 색인과 캐시는 제외한다. `tools/check_repo.py`는 파일 이름과 문서 링크를 확인한다. 변경 내용에 비밀 값이 섞였는지는 직접 확인한다.

```powershell
git status --short
git add -- rag/docs rag/data/questions_added.json tasks/tasks-prd-rag.md
git diff --cached --stat
git diff --cached
uv run --locked python tools/check_repo.py
uv run --locked python -m vision.handoff.check
uv run --locked python -m pytest -q -rs
```

커밋 대상에서 뺄 때는 `git restore --staged -- 파일경로`를 쓴다. 수정 중인 내용은 유지된다. 시험 실패를 고치고 추가로 변경한 파일이 있다면 다시 확인해 스테이징한다.

## 3. 올리고 검토받기

```powershell
git commit -m "feat(rag): 공식 근거 문서와 검증 질문 추가"
git push -u origin HEAD
```

1. GitHub의 **Compare & pull request**에서 base를 `main`으로 정하고 작업 브랜치와 비교한다. 이슈와 작업 번호, 변경 이유, 시험 결과를 적는다.
2. [자동 검사](.github/workflows/ci.yml)의 `drinkguard-ci`와 다른 팀원 한 명의 검토를 확인한다. 공통 규격이 바뀌면 영향을 받는 파트 담당자에게 검토를 요청한다. 보완할 때는 같은 브랜치에 추가 커밋하고 `git push`한다.
3. 통과한 PR을 병합한 뒤 각자 `git switch main`과 `git pull --ff-only origin main`으로 내려받는다. 진행 중인 브랜치는 1단계의 `git merge origin/main`으로 동기화한다.

검토 인원과 검사 통과를 GitHub에서 강제하려면 저장소 관리자가 main 규칙에 해당 조건을 따로 지정해야 한다. 이 문서는 팀의 협업 절차를 설명한다.

### 자동 검사 범위

Python 3.12에서 `uv sync --locked --no-group vision --group ci`를 실행한다. 이후 `uv run --no-sync python -m vision.handoff.check`와 `uv run --no-sync python -m pytest -q -rs`로 합성 장면, 모의 NPU, 오프라인 검색과 화면을 검사한다. Linux에서는 Xvfb로 Tk 창을 연다. 카메라, 실물 휴대폰, 외부 NPU는 별도 실측 항목이다.

## 4. 문제가 생긴 변경 되돌리기

병합 전에는 해당 브랜치에서 고치거나 PR을 닫는다. 병합 후에는 최신 main에서 복구 브랜치를 만든다. GitHub PR의 **Revert** 버튼을 사용할 수 있으면 복구 PR을 열어도 된다.

```powershell
git switch main
git pull --ff-only origin main
git switch -c revert/rag-docs
git log --first-parent --oneline -10
```

되돌릴 PR의 병합 방식을 확인하고 해당하는 명령 하나만 사용한다. `커밋ID`에는 위에서 확인한 실제 값을 쓴다.

- Squash로 병합한 단일 커밋은 `git revert 커밋ID`로 되돌린다.
- 병합 커밋의 첫 번째 부모가 main이면 `git revert -m 1 커밋ID`를 사용한다.
- Rebase로 여러 커밋이 반영됐다면 해당 PR에 속한 커밋만 최신순으로 하나씩 되돌린다.

시험 후 `git push -u origin HEAD`로 복구 PR을 열고 동일한 검토를 거친다. 공유 브랜치의 이력을 강제로 덮어쓰지 않는다.

## 자주 생기는 문제

- **Author identity unknown**이 보이면 현재 폴더에서 `git config user.name "내 이름"` 및 `git config user.email "내 GitHub 등록 이메일"`을 실제 값으로 설정한다. GitHub의 비공개 커밋 이메일도 사용할 수 있다. 실패한 커밋만 다시 실행한다.
- **Repository not found**가 보이면 초대 수락 여부, 로그인 계정, HTTPS 주소를 확인한다.
- **rejected**가 보이면 강제 푸시하지 않는다. `git status`, `git branch --show-current`, `git remote -v`로 위치를 확인하고 팀원과 변경사항을 맞춘다.
- **실험 기록**은 수치와 비식별 관찰만 남긴다. 키는 로컬 `.env`에만 둔다. 공유할 노트북은 셀 출력과 하드코딩된 키를 먼저 지운다.
