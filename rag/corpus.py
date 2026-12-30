"""문서 → 문단. rag/docs/*.md에서 '## 제목' 하나가 문단 하나다.

글자 수로 자르지 않고 요령 한 항목을 한 문단으로 둔다.
    ## 제목 | 상황, 상황 | 쪽수
상황은 도움 버튼과 문단을 잇는 이름표다(신고, 조용한신고, 보관, 검사, 응급, 상담).
"""

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    org: str
    title: str
    url: str
    page: str
    heading: str
    tags: tuple
    text: str
    summary: bool

    @property
    def search_text(self):
        return f"{self.heading}\n{self.text}"


def read_doc(path):
    head, *items = path.read_text(encoding="utf-8-sig").split("\n## ")
    meta = dict(
        (part.strip() for part in line.split(":", 1))
        for line in head.splitlines()
        if ":" in line
    )
    missing = {"id", "org", "title", "url", "text"} - meta.keys()
    if missing:
        raise ValueError(f"{path.name}: {', '.join(sorted(missing))} 줄이 없습니다")
    chunks = []
    for n, item in enumerate(items, 1):
        first, _, body = item.partition("\n")
        heading, tags, page = ([p.strip() for p in first.split("|")] + ["", ""])[:3]
        body = " ".join(body.split())
        if not body:
            raise ValueError(f"{path.name}: '{heading}' 문단이 비어 있습니다")
        chunks.append(
            Chunk(
                id=f"{meta['id']}-{n}",
                doc_id=meta["id"],
                org=meta["org"],
                title=meta["title"],
                url=meta["url"],
                page=page,
                heading=heading,
                tags=tuple(t.strip() for t in tags.split(",") if t.strip()),
                text=body,
                summary=meta["text"] != "원문",
            )
        )
    return meta, chunks


def load_chunks(folder):
    chunks = [c for path in sorted(folder.glob("*.md")) for c in read_doc(path)[1]]
    if len({c.id for c in chunks}) != len(chunks):
        raise ValueError("문서 id가 겹칩니다")
    if not chunks:
        raise ValueError(f"{folder}에 문단이 없습니다")
    return chunks


def fingerprint(chunks, model):
    text = model + "".join(c.id + c.search_text for c in chunks)
    return hashlib.sha256(text.encode()).hexdigest()[:16]
