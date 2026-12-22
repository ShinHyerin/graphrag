"""BM25 라이브러리가 이 환경에서 동작하는지만 확인한다. 문장은 시험용으로 지은 것이다."""
import bm25s


def test_bm25_ranks_matching_document_first():
    corpus = ["the proxy writes forwarding rules on each node",
              "release notes describe what changed in this version",
              "the scheduler assigns pods to nodes"]
    index = bm25s.BM25()
    index.index(bm25s.tokenize(corpus, stopwords="en", show_progress=False), show_progress=False)
    docs, scores = index.retrieve(bm25s.tokenize("forwarding rules", stopwords="en", show_progress=False),
                                  k=1, show_progress=False)
    assert docs[0][0] == 0 and scores[0][0] > 0
