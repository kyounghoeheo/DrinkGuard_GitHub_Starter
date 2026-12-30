"""저장소 루트에서 실행한다. 작업 파일의 이름과 팀 문서의 상대 링크를 검사한다."""

from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
from urllib.parse import unquote, urlsplit


def local_file(name: str) -> bool:
    path = PurePosixPath(name.lower())
    file = path.name
    return (
        (file == ".env" or file.startswith(".env.") and file != ".env.example")
        or file in {"id_rsa", "id_ed25519", ".envrc"}
        or "donotcommit" in file or "api_key" in file
        or file.endswith((".pem", ".key", ".log", ".sqlite", ".sqlite3", ".pyc", ".pfx", ".p12", ".db", ".zip", ".mp4", ".mov", ".avi"))
        or any(part.startswith(".venv") or part in {"__pycache__", ".index", "secrets", "recordings", "captures"} for part in path.parts)
        or path.parts[0] in {"outputs", "models", "data", "logs"}
    )


def broken_links(doc: str, tracked: set[str]):
    in_code = False
    for line_no, line in enumerate(Path(doc).read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        if in_code:
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", line):
            link = urlsplit(target)
            if link.scheme or link.netloc or not link.path:
                continue
            relative = posixpath.normpath(posixpath.join(posixpath.dirname(doc), unquote(link.path)))
            if relative not in tracked and not any(p.startswith(relative + "/") for p in tracked):
                yield f"{doc}({line_no}) 연결할 파일이 없음 → {target}"


def main():
    names = subprocess.check_output(["git", "ls-files", "-z"]).decode("utf-8")
    tracked = set(names.split("\0")) - {""}
    docs = {"README.md", "CONTRIBUTING.md", "docs/contracts.md", "docs/decisions.md",
            "vision/README.md", "ai/README.md", "web/README.md"}
    docs.update(f"tasks/{name}.md" for name in ("create-prd", "generate-tasks", "process-task-list"))
    for role in ("vision-npu", "rag", "server-web"):
        docs.update((f"tasks/prd-{role}.md", f"tasks/tasks-prd-{role}.md"))
    errors = [f"로컬 전용 파일이 포함됨 → {p}" for p in sorted(tracked) if local_file(p)]
    errors.extend(f"필수 문서 없음 → {doc}" for doc in sorted(docs - tracked))
    for doc in sorted(docs & tracked):
        errors.extend(broken_links(doc, tracked))
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"저장소 파일명 {len(tracked)}개와 팀 문서 {len(docs)}개 확인 완료")


if __name__ == "__main__":
    main()
