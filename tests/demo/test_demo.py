"""데모의 흐름 시험. LLM은 가짜 응답으로, 검색은 지어낸 근거로 대신한다."""
import json
import re
from pathlib import Path

import pytest

from demo import answer, ask
from demo.answer import UNKNOWN
from demo.llm import LLMError, Ollama, Reply
from demo.paths import Paths

ROOT = Path(__file__).resolve().parents[2]
TK = "2026-01-01T00:00:00Z"


class FakeLLM:
    def __init__(self, text):
        self.text, self.calls = text, []

    def generate(self, system, user):
        self.calls.append((system, user))
        return Reply(self.text, "fake", 10, 5)


def source(number, **given):
    from demo.retrieve import Source

    values = {"text": f"본문 {number}", "title": f"문서 {number}", "url": f"https://example.com/{number}",
              "rank_before": number, "seed": None, "path": []}
    return Source(number, **{**values, **given})


class FakeRetriever:
    def __init__(self, sources):
        self.sources = sources

    def search(self, question):
        from demo.retrieve import Found

        return Found(self.sources, 100, "abc", None, 0.1)


def test_answer_shows_only_cited_sources_with_their_paths():
    sources = [source(1, seed=1), source(2, rank_before=40, path=["KEP-1", "<-REFERENCES_KEP-", "PR9"]), source(3)]
    llm = FakeLLM("The cache keeps entries [1]. The fix came later [2].")
    out = ask.answer_question("What happened?", FakeRetriever(sources), llm)
    cited, rest = out.split("[인용하지 않은 근거 1개]")
    assert "https://example.com/1" in cited and "https://example.com/2" in cited
    assert "KEP-1 <-REFERENCES_KEP- PR9" in cited and "기존 RAG 40위 -> 2위" in cited
    assert "문서 3" in rest and "문서 3" not in cited
    system, user = llm.calls[0]
    assert UNKNOWN in system and "[2] 본문 2" in user and user.endswith("Question: What happened?")


def test_no_evidence_never_reaches_the_llm():
    llm = FakeLLM("110 [1]")
    result = answer.ask("q", [], llm)
    assert result.status == "unknown" and result.text == UNKNOWN and not llm.calls


@pytest.mark.parametrize("text", [UNKNOWN, "I don’t know.", "모르겠습니다. 근거에 없습니다."])
def test_a_plain_dont_know_is_unknown(text):
    result = answer.check(text, 3)
    assert result.status == "unknown" and not result.uncited


def test_dont_know_followed_by_a_claim_is_flagged():
    text = "I don't know. The sources do not say. However, the default is usually 110."
    result = answer.check(text, 3)
    assert result.status == "unknown_more" and "However, the default is usually 110." in result.uncited
    assert answer.check("I don't know. The default is 110 [9].", 3).invalid == [9]
    out = ask.answer_question("q", FakeRetriever([source(1)]), FakeLLM(text))
    assert "덧붙인 말은 확인이 필요함" in out and "- However" in out


@pytest.mark.parametrize("text, cited, invalid, uncited", [
    ("A is B [1]. C is D [2][3].", [1, 2, 3], [], 0),
    ("A is B [1, 3].", [1, 3], [], 0),
    ("A is B. [1] C is D. [2]", [1, 2], [], 0),
    ("It shipped in v1.30 and later [2].", [2], [], 0),
    ("A is B [9].", [], [9], 0),
    ("A is B [0].", [], [0], 0),
    ("A is B [1]. C is D.", [1], [], 1),
    ("A is B.", [], [], 1),
])
def test_citations(text, cited, invalid, uncited):
    result = answer.check(text, 3)
    assert (result.cited, result.invalid, len(result.uncited)) == (cited, invalid, uncited)
    assert result.status == ("answered" if cited and not invalid and not uncited else "unverified")


def test_unverified_answers_are_marked_on_screen():
    out = ask.answer_question("q", FakeRetriever([source(1)]), FakeLLM("A is B [7]. C is D."))
    assert "상태: 출처 번호가 없는 문장 1개, 목록에 없는 출처 번호 [7]" in out and "- C is D." in out and ask.HINT in out
    assert "그대로 믿지" not in out
    empty = ask.answer_question("q", FakeRetriever([source(1)]), FakeLLM(""))
    assert "(빈 답변)" in empty and "상태: 답변이 비어 있음" in empty


def graph():
    return {"nodes": {"KEP": [{"uid": "KEP-1", "source_ids": ["k#0", "k#1"]}],
                      "PullRequest": [{"uid": "PR9", "source_ids": ["p#0"]}, {"uid": "PR8", "source_ids": ["late#0"], "published_at": "2027-01-01T00:00:00Z"}],
                      "Release": [{"uid": "v1"}]},
            "edges": [{"from": "PR9", "to": "KEP-1", "type": "REFERENCES_KEP"}, {"from": "PR9", "to": "v1", "type": "INCLUDED_IN"},
                      {"from": "PR8", "to": "KEP-1", "type": "REFERENCES_KEP"}]}


def test_paths_keep_direction_and_hide_the_future():
    paths = Paths(graph(), TK)
    assert paths.find(["k#0"], "p#0") == ("k#0", ["KEP-1", "<-REFERENCES_KEP-", "PR9"])
    assert paths.find(["p#0"], "k#1") == ("p#0", ["PR9", "-REFERENCES_KEP->", "KEP-1"])
    assert paths.find(["k#0"], "k#1") == ("k#0", ["KEP-1"])
    assert paths.find(["k#0"], "late#0") == (None, []) and paths.find(["none"], "p#0") == (None, [])


def test_ollama_reply_is_rejected_when_cut():
    good = {"message": {"content": " ok [1] "}, "prompt_eval_count": 5000, "eval_count": 9, "done_reason": "stop"}
    assert Ollama().read(good).text == "ok [1]"
    with pytest.raises(LLMError, match="잘렸을"):
        Ollama().read({**good, "prompt_eval_count": Ollama.CONTEXT - 10})
    with pytest.raises(LLMError, match="끊김"):
        Ollama().read({**good, "done_reason": "length"})


def test_ollama_not_running_is_explained():
    with pytest.raises(LLMError, match="연결하지 못함"):
        Ollama(url="http://127.0.0.1:9", timeout=2).generate("s", "u")


def test_config_hash_is_the_one_from_e3():
    """검색 설정이 평가한 C5와 같은지. 임베딩 정보 파일이 없는 저장소에서는 건너뛴다."""
    import hashlib

    from demo import retrieve
    from experiments.e3 import config, run
    from src.retrieval import run_c1

    meta = config.E3.vectors.with_suffix(".json")
    if not meta.exists():
        pytest.skip("임베딩 정보가 없음")
    settings = {**run_c1.config(json.loads(meta.read_text(encoding="utf-8")), "C5"), **run.settings("C5", run.load_graph()[1])}
    assert hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest() == retrieve.CONFIG_HASH


def test_demo_never_names_evaluation_files():
    for path in (ROOT / "demo").glob("*.py"):
        assert not re.search(r"QUESTIONS|PILOT|GOLD|research/|load_queries", path.read_text(encoding="utf-8")), path.name


def test_example_questions_avoid_evaluation_types():
    """E3의 문항은 모두 릴리스나 단계 버전을 묻는다. 시연 질문은 그것을 묻지 않는다."""
    rows = json.loads((ROOT / "demo" / "examples.json").read_text(encoding="utf-8"))
    assert len(rows) == 3
    assert not any(re.search(r"release|alpha|beta|stable|stage|version", r["question"], re.IGNORECASE) for r in rows)
