"""화면 파일끼리 이름이 맞는지. 하나라도 어긋나면 그림이 빠지거나 화면이 멈춘다."""

import re

import pytest
from fastapi.testclient import TestClient

from server.main import WEB, app

PAGES = ["guest.html", "table.html", "style.css", "about.html", "situations.html"]


def _read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("page", PAGES)
def test_화면이_쓰는_파일을_손님도_모두_받을_수_있다(server, page):
    guest = TestClient(app, base_url="https://something.trycloudflare.com", client=("203.0.113.7", 50000))
    files = set(re.findall(r"/web/[\w.-]+", _read(page)))
    assert files
    for path in files:
        answer = guest.get(path)
        assert answer.status_code == 200, path
        kind = {"webp": "image/webp", "woff2": "font/woff2"}.get(path.rsplit(".", 1)[1])
        if kind:
            assert answer.headers["content-type"] == kind, path


def test_guest_js가_찾는_자리가_guest_html에_하나씩_있다():
    page = _read("guest.html")
    for name in set(re.findall(r'\$\("([\w-]+)"\)', _read("guest.js"))):
        assert page.count(f'id="{name}"') == 1, name
    for name in set(re.findall(r'<use href="#(i-[\w-]+)"', page)) | set(re.findall(r'icon\("([\w-]+)"\)', _read("guest.js"))):
        assert page.count(f'<symbol id="{name}"') == 1, name


@pytest.mark.parametrize("page", ["guest.html", "table.html", "dev.html", "about.html", "situations.html"])
def test_브라우저가_막는_방법으로_꾸미지_않는다(page):
    """서버가 바깥 파일과 HTML 안에 적은 스타일·스크립트를 막아 두어서(CSP), 쓰면 그 부분만 조용히 빠진다."""
    text = _read(page)
    assert not re.search(r'\sstyle="|<style|<script(?![^>]*\ssrc=)|\son\w+="|(?:src|href)="https?:', text)
    assert "url(data:" not in _read("style.css") and "http" not in _read("style.css")


@pytest.mark.parametrize("doc", ["90_앱안내.md", "91_술집상황안내.md"])
def test_팀_안내_출처가_손님_화면에서_열린다(doc):
    from rag.corpus import read_doc

    meta, chunks = read_doc(WEB.parent / "rag" / "docs" / doc)
    with TestClient(app, base_url="https://something.trycloudflare.com", client=("203.0.113.7", 50000)) as guest:
        response = guest.get(meta["url"])
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert meta["title"] in response.text
        assert "공식 문서가 아닙니다" in response.text
        assert 'href="/web/style.css"' in response.text
        assert all(c.heading in response.text for c in chunks)
