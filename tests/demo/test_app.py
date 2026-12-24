"""화면 시험. 검색과 LLM을 가짜로 바꾸고 streamlit의 시험 도구로 실행한다."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from demo import llm, retrieve  # noqa: E402
from tests.demo.test_demo import FakeLLM, FakeRetriever, source  # noqa: E402

APP = str(Path(__file__).resolve().parents[2] / "demo" / "app.py")


@pytest.fixture
def page(monkeypatch):
    import streamlit as st

    def build(sources, reply):
        st.cache_resource.clear()  # 앞 시험의 가짜 검색기가 남지 않게
        monkeypatch.setattr(retrieve, "Retriever", lambda: FakeRetriever(sources))
        monkeypatch.setitem(llm.PROVIDERS, "ollama", reply if callable(reply) else lambda: FakeLLM(reply))
        return AppTest.from_file(APP, default_timeout=30).run()
    yield build
    st.cache_resource.clear()


def send(app, question):
    app.text_area[0].set_value(question)
    return app.button[0].click().run()


def text(app):
    return "\n".join(e.value for kind in ("markdown", "caption", "info", "warning", "error") for e in getattr(app, kind)).replace("\\", "")


def test_shows_answer_sources_and_path(page):
    sources = [source(1, seed=1), source(2, rank_before=40, path=["KEP-1", "<-REFERENCES_KEP-", "PR9"]), source(3)]
    app = send(page(sources, "A is B [1]. C is D [2]."), "q")
    assert not app.exception
    shown = text(app)
    assert "A is B [1]. C is D [2]." in shown and "KEP-1 <-REFERENCES_KEP- PR9" in shown
    assert [e.label.replace("\\", "") for e in app.expander] == ["[1] 문서 1", "[2] 문서 2"]
    app.toggle[0].set_value(True).run()  # 다시 그려도 답이 남아 있고 나머지 근거가 열린다
    assert len(app.expander) == 3 and "A is B [1]." in text(app)


def test_warns_about_missing_citations_and_escapes_markdown(page):
    app = send(page([source(1)], "See ![x](http://example.com/a.png)."), "q")
    shown = text(app)
    assert "출처 번호가 없는 문장 1개" in shown and "See ![x]" in app.warning[0].value.replace("\\", "")
    assert "번호가 있어도 내용이 틀릴 수 있으니" in shown and "그대로 믿지" not in shown
    assert not any("![x](" in e.value for e in app.markdown)


def test_empty_question_and_llm_failure(page):
    def broken():
        raise llm.LLMError("꺼져 있음")

    app = page([source(1)], "A [1].")
    assert "질문을 입력하세요" in text(send(app, "  "))
    failed = send(page([source(1)], broken), "q")
    assert "꺼져 있음" in text(failed) and not failed.subheader


def test_example_fills_the_question(page):
    app = page([source(1)], "A [1].")
    app.selectbox[0].select_index(1).run()
    assert app.text_area[0].value.startswith("In the NodeLocal DNS Cache proposal")


def test_asking_before_the_box_updates_still_uses_the_picked_example(page):
    """예시를 고른 직후에는 브라우저의 질문 칸이 아직 앞 질문이다. 그때 묻기를 눌러도 고른 질문이 가야 한다."""
    app = page([source(1)], "A [1].")
    app.selectbox[0].select_index(1).run()
    first = app.text_area[0].value
    app.selectbox[0].select_index(2)
    app.button[0].click()
    stale = app._tree.get_widget_states()  # 선택은 새 것, 질문 칸은 옛 것인 묻기 요청
    app.button[0].set_value(False)
    app.run()  # 먼저 도착하는 선택 변경
    picked = app.text_area[0].value
    assert picked != first
    app._run(stale)
    assert not app.exception
    assert app.text_area[0].value == picked and app.session_state["done"][0] == picked
