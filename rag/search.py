"""검색. BM25와 임베딩(Chroma) 순위를 합쳐 10개를 찾는다."""

import math
import re
import threading
from collections import Counter

from .corpus import fingerprint

QUERY_PREFIX = (
    "Instruct: 술자리에서 음료 약물 투입이 의심되는 손님의 질문에 답할 수 있는 "
    "공식 안내 문단을 찾는다\nQuery: "
)


# 부탁하는 말투는 거의 모든 질문과 문단에 있어 검색어에서 뺀다.
POLITE = {"주세", "세요", "해주", "알려", "려주"}


def tokens(text):
    """형태소 분석기 없이 쓰려고 한글은 두 글자씩 자른다. 조사가 달라도 찾을 수 있다."""
    out = []
    for word in re.findall(r"[가-힣]+|[a-z]+|\d+", text.lower()):
        if re.match(r"[가-힣]", word) and len(word) > 1:
            out += [word[i : i + 2] for i in range(len(word) - 1)]
        else:
            out.append(word)
    return out


class Bm25:
    def __init__(self, texts, k1=1.5, b=0.75):
        self.docs = [Counter(tokens(t)) for t in texts]
        self.sizes = [sum(d.values()) for d in self.docs]
        self.mean = sum(self.sizes) / len(self.sizes)
        self.k1, self.b = k1, b
        seen = Counter(w for d in self.docs for w in d)
        n = len(texts)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in seen.items()}

    def scores(self, query):
        words = set(tokens(query)) - POLITE
        result = []
        for doc, size in zip(self.docs, self.sizes):
            norm = self.k1 * (1 - self.b + self.b * size / self.mean)
            result.append(
                sum(
                    # 112, 1366 같은 번호는 정확히 맞으면 두 배로 친다.
                    (2 if w.isdigit() else 1)
                    * self.idf[w]
                    * doc[w] * (self.k1 + 1) / (doc[w] + norm)
                    for w in words
                    if w in doc
                )
            )
        return result


def merge(rankings, k=60):
    """RRF. 점수 단위가 다른 순위를 순서만으로 합친다."""
    score = Counter()
    for ranking in rankings:
        for place, i in enumerate(ranking):
            score[i] += 1 / (k + place + 1)
    return [i for i, _ in score.most_common()]


class Search:
    def __init__(self, chunks, settings):
        self.chunks = chunks
        self.settings = settings
        self.bm25 = Bm25([c.search_text for c in chunks])
        self._collection = None
        self._lock = threading.Lock()

    def keyword(self, query, top=10):
        scores = self.bm25.scores(query)
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [(i, scores[i]) for i in order[:top] if scores[i] > 0]

    def tagged(self, tags):
        return [
            i for tag in tags for i, c in enumerate(self.chunks) if tag in c.tags
        ]

    def collection(self, api):
        """문단이나 모델이 바뀌면 이름이 달라져 새로 만든다."""
        if self._collection is None:
            import chromadb

            client = chromadb.PersistentClient(
                str(self.settings.index),
                settings=chromadb.Settings(anonymized_telemetry=False),
            )
            name = "docs-" + fingerprint(self.chunks, self.settings.embed)
            box = client.get_or_create_collection(
                name, metadata={"hnsw:space": "cosine"}, embedding_function=None
            )
            if box.count() != len(self.chunks):
                box.upsert(
                    ids=[c.id for c in self.chunks],
                    embeddings=api.embed([c.search_text for c in self.chunks]),
                )
            self._collection = box
        return self._collection

    def dense(self, query, api, top=10):
        with self._lock:
            box = self.collection(api)
        found = box.query(
            query_embeddings=api.embed([QUERY_PREFIX + query]),
            n_results=min(top, len(self.chunks)),
            include=["distances"],
        )
        place = {c.id: i for i, c in enumerate(self.chunks)}
        return [place[i] for i in found["ids"][0]]

    def hybrid(self, query, tags, api, top=10):
        rankings = [[i for i, _ in self.keyword(query, top)], self.dense(query, api, top)]
        if tags:
            rankings.append(self.tagged(tags))
        return merge(rankings)[:top]
