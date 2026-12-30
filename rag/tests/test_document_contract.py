"""새 근거 자료와 시험 질문을 같은 PR에 추가해야 한다."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from rag.corpus import read_doc

ROOT = Path(__file__).resolve().parents[1]
TEAM_GUIDES = {"app": "/web/about.html", "scene": "/web/situations.html"}


def test_documents_and_expected_sources_match():
    documents = {}
    for path in sorted((ROOT / "docs").glob("*.md")):
        meta, chunks = read_doc(path)
        assert all(meta[k].strip() for k in ("id", "org", "title", "url", "text")), path
        assert meta["id"] not in documents, f"중복 id: {path} / {documents[meta['id']]}"
        if meta["id"] in TEAM_GUIDES:
            assert meta["url"] == TEAM_GUIDES[meta["id"]], path
            assert "공식 문서 아님" in meta["org"], path
        else:
            url = urlsplit(meta["url"])
            assert url.scheme in ("http", "https") and url.hostname, path
        # 직접 질문용 문단에는 버튼 태그가 없을 수 있다.
        assert chunks and all(c.heading and c.text for c in chunks), path
        documents[meta["id"]] = path

    assert TEAM_GUIDES.keys() <= documents.keys()
    expected = set()
    for file in sorted((ROOT / "data").glob("questions*.json")):
        rows = json.loads(file.read_text(encoding="utf-8"))
        assert isinstance(rows, list) and rows, file
        for row in rows:
            assert row["q"].strip() and isinstance(row["docs"], list), file
            assert not set(row["docs"]) - documents.keys(), (file, row)
            expected.update(row["docs"])
    assert documents and not documents.keys() - expected, (
        "rag/data/questions_added.json에 새 문서의 출처를 확인할 질문을 추가하세요.",
        documents.keys() - expected,
    )
