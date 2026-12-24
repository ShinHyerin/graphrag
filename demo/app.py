"""답변 생성 데모 화면 1장: 질문, 답변, 출처, 그래프 경로.

실행: streamlit run demo/app.py
검색과 답변은 CLI(ask.py)와 같은 코드를 쓴다. 여기서는 보여 주기만 한다.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # streamlit은 demo/만 import 경로에 넣는다
    sys.path.insert(0, str(ROOT))

from demo import ask  # noqa: E402
from demo.llm import PROVIDERS, LLMError  # noqa: E402

PICK = "직접 입력"


@st.cache_resource(show_spinner="자료를 읽는 중")
def load():
    from demo.retrieve import Retriever

    # GPU가 하나라 창을 여러 개 열어도 질문은 차례로 처리한다
    return Retriever(), threading.Lock()


def plain(text: str) -> str:
    """원문과 답변에 든 마크다운을 글자 그대로 보인다. 원문의 이미지 주소가 외부 요청을 만들지 않게 하기 위해서다."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>$~:&])", r"\\\1", text)


def diagram(sources) -> str | None:
    """인용한 근거의 경로를 합친 그림(DOT). 관계가 하나도 없으면 그리지 않는다."""
    def quote(text):
        return json.dumps(text, ensure_ascii=False)

    edges, ends = {}, {}
    for s in sources:
        if len(s.path) > 1:
            ends.setdefault(s.path[-1], []).append(s.number)
        for left, relation, right in zip(s.path[::2], s.path[1::2], s.path[2::2]):
            a, b = (right, left) if relation.startswith("<") else (left, right)
            edges[a, relation.strip("<->"), b] = None
    if not edges:
        return None
    lines = ["digraph {", "rankdir=LR", 'node [shape=box, style=rounded, fontname="sans-serif"]', "edge [fontsize=10]"]
    lines += [f"{quote(uid)} [label={quote(uid + ' ' + ''.join(f'[{n}]' for n in numbers))}]" for uid, numbers in ends.items()]
    lines += [f"{quote(a)} -> {quote(b)} [label={quote(kind)}]" for a, kind, b in edges]
    return "\n".join([*lines, "}"])


def show_source(source, opened: bool = False) -> None:
    with st.expander(plain(f"[{source.number}] {source.title}"), expanded=opened):
        st.caption(plain(ask.describe(source)))
        st.link_button("원문 열기", source.url)
        st.code(source.text, language=None, wrap_lines=True)


def show(found, result, seconds: dict) -> None:
    st.subheader("답변")
    st.markdown(plain(result.text or "(빈 답변)").replace("\n", "  \n"))
    body = plain(ask.note(result))
    if result.uncited:
        body += "\n\n" + "\n".join(f"- {plain(s)}" for s in result.uncited)
    box = st.warning if result.status == "unverified" else st.info
    box(body)
    st.caption(ask.HINT)

    cited = [s for s in found.sources if s.number in result.cited]
    st.subheader("출처")
    if not cited:
        st.write("인용한 출처가 없습니다.")
    for source in cited:
        show_source(source)

    st.subheader("그래프 경로")
    if found.fallback:
        st.info(plain(f"그래프 순위를 쓰지 못함: {found.fallback}"))
    drawing = diagram(cited)
    if drawing:
        st.graphviz_chart(drawing)
    for source in cited:
        st.markdown(plain(f"[{source.number}] {ask.describe(source)}"))
    st.caption("시작점은 기존 RAG의 상위 5개입니다. 경로는 가장 짧은 연결 하나이며, 순위는 모든 경로의 점수를 합쳐 정합니다.")

    rest = [s for s in found.sources if s.number not in result.cited]
    if rest and st.toggle(f"인용하지 않은 근거 {len(rest)}개 보기"):
        for source in rest:
            show_source(source)
    st.divider()
    used = [f"근거 {found.tokens:,}토큰", *(f"{name} {value:.1f}초" for name, value in seconds.items())]
    if result.reply:
        used.append(result.reply.model)
    st.caption(plain(" · ".join(used)))


def main() -> None:
    st.set_page_config(page_title="GraphRAG 데모", layout="centered")
    st.title("Kubernetes 기록에 묻기")
    st.write("Kubernetes SIG Network의 공개 기록에서 그래프 순위 검색으로 근거를 찾고, 로컬 LLM이 그 근거만으로 답합니다. 평가가 아닌 데모입니다.")
    examples = json.loads((ROOT / "demo" / "examples.json").read_text(encoding="utf-8"))
    names = {f"{e['kind']}: {e['ko']}": e["question"] for e in examples}
    # 선택 칸은 폼 밖에 둔다. 폼 안에서는 고르는 즉시 질문 칸에 반영되지 않는다
    pick = st.selectbox("예시 질문", [PICK, *names], key="pick")
    with st.form("ask"):
        # 예시마다 다른 칸을 만든다. 고른 직후 브라우저가 아직 앞 질문을 보여 줄 때 묻기를 눌러도, 그 옛 값은 새 칸에 적용되지 않는다
        question = st.text_area("질문 (영어)", value=names.get(pick, ""), key=f"question_{pick}", max_chars=1000)
        sent = st.form_submit_button("묻기", type="primary")
    area = st.empty()
    if sent:
        st.session_state.pop("done", None)  # 실패했을 때 앞 질문의 답이 남아 보이지 않게
        # 처리하는 동안 앞 답변이 새 질문의 답처럼 보이지 않게 먼저 지운다. 잠깐 쉬어야 브라우저에 반영된다
        area.empty()
        time.sleep(0.1)
        if not question.strip():
            st.warning("질문을 입력하세요.")
            return
        try:
            retriever, lock = load()
            with area, st.spinner("근거를 찾고 답을 쓰는 중 (30초 넘게 걸릴 수 있음)"), lock:
                st.session_state.done = (question.strip(), *ask.solve(question.strip(), retriever, PROVIDERS["ollama"]()))
        except (LLMError, SystemExit) as error:  # 고정한 해시가 다르면 검색 코드가 SystemExit로 멈춘다
            st.error(plain(f"답변을 만들지 못함: {error}"))
            return
    if "done" in st.session_state:
        asked, *shown = st.session_state.done
        with area.container():
            st.caption(plain(f"질문: {asked}"))
            show(*shown)


main()
