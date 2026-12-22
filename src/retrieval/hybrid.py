"""C1: BM25 + dense 순위를 RRF로 합친다.

값은 검색 결과를 보기 전에 널리 쓰는 기본값으로 정했고 문항에 맞춰 조정하지 않는다.
후보 깊이를 두지 않고 전체 순위를 합친다(정할 값이 하나 줄고, 코퍼스가 작아 비용이 없다).
"""
from __future__ import annotations

RRF_K = 60  # Cormack et al. 2009의 값
BM25_K1, BM25_B, BM25_METHOD = 1.5, 0.75, "lucene"  # bm25s 기본값
BM25_STOPWORDS = "en"  # 어간 추출은 하지 않는다(추가 패키지가 필요하고 식별자를 바꾼다)


def document_text(passage: dict) -> str:
    """BM25와 dense가 같은 문자열을 본다. 임베딩을 만들 때의 형식과 같다."""
    return passage["header"] + "\n" + passage["text"]


def bm25_tokens(texts: list[str]) -> list[list[str]]:
    import bm25s

    return bm25s.tokenize(texts, stopwords=BM25_STOPWORDS, return_ids=False, show_progress=False)


def ranking(scores, keep) -> list[int]:
    """점수 내림차순의 위치 목록. 동점은 코퍼스 순서로 정해 다시 실행해도 같게 한다."""
    return [i for i in sorted(range(len(scores)), key=lambda i: (-float(scores[i]), i)) if keep(scores[i])]


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """각 순위의 1/(k + 순위)를 더한다. 한쪽에만 있는 문서는 그 몫만 받는다."""
    scores: dict[int, float] = {}
    for order in rankings:
        for rank, i in enumerate(order, 1):
            scores[i] = scores.get(i, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


class Hybrid:
    def __init__(self, passages: list[dict], vectors, encode_query, tk: str):
        import bm25s

        # 시점 필터는 순위를 매기기 전에 건다. 모든 방법에 같은 규칙이다
        rows = [i for i, p in enumerate(passages) if p["published_at"] <= tk]
        self.passages = [passages[i] for i in rows]
        self.vectors = vectors[rows]
        self.encode_query = encode_query
        self.bm25 = bm25s.BM25(k1=BM25_K1, b=BM25_B, method=BM25_METHOD)
        self.bm25.index(bm25_tokens([document_text(p) for p in self.passages]), show_progress=False)

    def bm25_scores(self, question: str):
        tokens = [t for t in bm25_tokens([question])[0] if t in self.bm25.vocab_dict]
        if not tokens:
            return [0.0] * len(self.passages)
        return self.bm25.get_scores(tokens)

    def search(self, question: str) -> list[tuple[dict, float]]:
        # 질문 낱말이 하나도 없는 문서는 BM25가 찾은 것이 아니므로 순위를 주지 않는다
        lexical = ranking(self.bm25_scores(question), lambda s: s > 0)
        dense = ranking(self.vectors @ self.encode_query(question), lambda s: True)
        return [(self.passages[i], score) for i, score in rrf([lexical, dense])]
