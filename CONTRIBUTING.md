# 세 명이 함께 작업하는 방법

**저장소는 하나, 기본 브랜치는 `main` 하나.** 작업마다 짧은 브랜치를 만든다. 아래는 팀이 첫 회의에서 바꿀 수 있는 제안이다. GitHub에서 병합을 강제하는 설정은 없다.

## 처음 한 번

- 저장소를 만든 사람은 처음 게시한 폴더를 계속 쓴다.
- 초대받은 팀원은 초대를 수락하고 저장소의 **Code → HTTPS**에서 주소를 복사한다. VS Code에서 **Ctrl+Shift+P → Git: Clone**으로 받아 새 창에서 연다. ZIP을 각각 올리면 서로 다른 저장소가 만들어진다.
- 세 명 모두 **Issues → New issue**에서 첫 작업 양식 하나씩을 골라 등록한다. 담당자(Assignees)는 본인으로 설정한다. 첫 세 건은 한 번씩만 만든다.

| 첫 작업 | 브랜치 예시 | 수정할 파일 |
| --- | --- | --- |
| A · 시야 실험 | `exp/camera-angle` | [vision/README.md](vision/README.md) |
| B · 판독 실험 | `exp/scene-review` | [ai/README.md](ai/README.md) |
| C · 화면 흐름 | `design/alert-flow` | [web/README.md](web/README.md) |

## 작업할 때마다

### 1. 브랜치 만들기

세 사람 중 A의 예시다. B와 C는 마지막 줄의 브랜치 이름을 표에 맞게 바꾼다. 저장하지 않은 변경이 있으면 먼저 현재 브랜치에서 마무리한다.

```powershell
git switch main
git pull --ff-only origin main
git switch -c exp/camera-angle
```

이미 만든 브랜치로 돌아갈 때는 `git switch exp/camera-angle`을 쓴다.

### 2. 변경한 파일 확인 후 올리기

A의 예시에서 담당 경로와 커밋 문구를 각자 바꾼다. `HEAD`는 현재 브랜치를 가리킨다.

```powershell
git status --short
git add -- vision/README.md
git diff --cached
git commit -m "docs: 컵 입구 시야 비교 결과 기록"
git push -u origin HEAD
```

차이 화면이 터미널을 채우면 `q`로 닫는다. 민감한 파일이 포함되면 커밋하기 전 `git restore --staged -- 파일경로`로 대상에서 뺀다.

### 3. 검토와 병합

1. GitHub에서 **Compare & pull request**를 선택한다. 대상은 `main`, 출발은 본인의 작업 브랜치다.
2. PR 양식에 실제 이슈 번호를 넣는다. 예를 들어 `Closes #7`은 7번 이슈를 연결한다.
3. 다른 한 명은 변경 파일과 실험 조건을 확인한다. 수정이 필요하면 같은 브랜치에서 커밋하고 다시 `git push`한다.
4. 합의 후 병합하고 다음 작업 때 다시 1단계부터 시작한다. 공통 예시 변경은 세 명이 먼저 내용에 합의한다.

## 자주 생기는 문제

- **Author identity unknown**이 보이면 현재 폴더에서 `git config user.name "내 이름"` 및 `git config user.email "내 GitHub 등록 이메일"`을 실제 값으로 설정한다. GitHub의 비공개 커밋 이메일도 사용할 수 있다. 실패한 커밋만 다시 실행한다.
- **Repository not found**가 보이면 초대 수락 여부, 로그인 계정, HTTPS 주소를 확인한다.
- **rejected**가 보이면 강제 푸시하지 않는다. `git status`, `git branch --show-current`, `git remote -v`로 위치를 확인하고 팀원과 변경사항을 맞춘다.
- **실험 기록**은 수치와 비식별 관찰만 남긴다. 키는 로컬 `.env`에만 둔다. 공유할 노트북은 셀 출력과 하드코딩된 키를 먼저 지운다.
