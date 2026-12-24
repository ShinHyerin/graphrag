"""질문 하나에 답한다: C5 검색 -> 4,000토큰 근거 -> LLM 답변 -> 출처와 그래프 경로.

실행: python -m demo.ask "질문"
코퍼스가 영어라 질문도 영어로 쓰는 편이 낫다. 한국어 질문은 낱말 검색(BM25)이 거의 맞지 않는다.
"""
from __future__ import annotations

import argparse
import sys
import time

from demo import answer
from demo.llm import PROVIDERS, LLMError

NOTES = {"answered": "모든 문장에 출처 번호가 있음",
         "unknown": "근거에서 답을 찾지 못함",
         "unknown_more": "근거에서 답을 찾지 못했다고 답함. 덧붙인 말은 확인이 필요함"}
# 검사가 무엇을 보지 못하는지 CLI와 화면에 늘 함께 알린다
HINT = "검사는 출처 번호의 형식만 봅니다. 번호가 있어도 내용이 틀릴 수 있으니 출처를 열어 확인하세요."


def note(result: answer.Answer) -> str:
    """검사에서 확인한 것만 말한다. 번호가 빠졌다고 답 전체가 틀린 것은 아니다."""
    if result.status != "unverified":
        found = [NOTES[result.status]]
    else:
        found = [f"출처 번호가 없는 문장 {len(result.uncited)}개"] if result.uncited else []
    if result.invalid:
        found.append(f"목록에 없는 출처 번호 {result.invalid}")
    return ", ".join(found) or "답변이 비어 있음"


def describe(source) -> str:
    """이 근거가 그래프에서 시작점과 어떻게 이어지는지 한 줄로."""
    if source.seed:
        return f"시작점 {source.seed} (기존 RAG {source.rank_before}위)"
    moved = (f"기존 RAG {source.rank_before}위 그대로" if source.rank_before == source.number
             else f"기존 RAG {source.rank_before}위 -> {source.number}위")
    if not source.path:
        return f"{moved}, 그래프로 이어지지 않음"
    if len(source.path) == 1:
        return f"{moved}, 시작점과 같은 문서({source.path[0]})"
    return f"{moved}, {' '.join(source.path)}"


def render(question: str, found, result: answer.Answer, seconds: dict) -> str:
    lines = [f"질문: {question}", "", "[답변]", result.text or "(빈 답변)", "", f"상태: {note(result)}"]
    lines += [f"- {s}" for s in result.uncited]
    lines += [HINT, "", "[출처와 그래프 경로]"]
    for s in found.sources:
        if s.number in result.cited:
            lines += [f"[{s.number}] {s.title}", f"    {s.url}", f"    {describe(s)}"]
    if not result.cited:
        lines.append("(인용한 출처 없음)")
    rest = [s for s in found.sources if s.number not in result.cited]
    if rest:
        lines += ["", f"[인용하지 않은 근거 {len(rest)}개]"]
        lines += [f"[{s.number}] {s.title} | {describe(s)}" for s in rest]
    if found.fallback:
        lines += ["", f"그래프 순위를 쓰지 못함: {found.fallback}"]
    lines += ["", "경로는 시작점에서 가장 짧은 연결 하나다. 순위는 모든 경로의 점수를 합쳐 정한다.",
              f"근거 {found.tokens}토큰, C5 config_hash {found.config_hash[:12]}"]
    if result.reply:
        lines.append(f"모델 {result.reply.model}, 입력 {result.reply.prompt_tokens}토큰, 출력 {result.reply.output_tokens}토큰")
    lines.append("시간: " + ", ".join(f"{name} {value:.1f}초" for name, value in seconds.items()))
    return "\n".join(lines)


def solve(question: str, retriever, llm):
    """(검색 결과, 답변, 걸린 시간). CLI와 화면(app.py)이 함께 쓴다."""
    started = time.perf_counter()
    found = retriever.search(question)
    searched = time.perf_counter()
    result = answer.ask(question, [s.text for s in found.sources], llm)
    done = time.perf_counter()
    seconds = {"검색": searched - started, "답변": done - searched}
    if result.reply:
        seconds["답변 중 모델 올리기"] = result.reply.load_seconds
    return found, result, seconds


def answer_question(question: str, retriever, llm) -> str:
    return render(question, *solve(question, retriever, llm))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m demo.ask", description="근거와 그래프 경로를 함께 보여 주는 질의응답")
    parser.add_argument("question")
    parser.add_argument("--provider", choices=sorted(PROVIDERS), default="ollama")
    parser.add_argument("--model", help="제공자의 모델 이름")
    args = parser.parse_args(argv)
    if not args.question.strip():
        parser.error("질문이 비어 있음")
    # 모델과 자료를 읽는 데 시간이 걸리므로 인자를 확인한 뒤에 가져온다
    from demo.retrieve import Retriever

    started = time.perf_counter()
    retriever = Retriever()
    print(f"(자료 읽기 {time.perf_counter() - started:.1f}초)", file=sys.stderr)
    try:
        print(answer_question(args.question.strip(), retriever, PROVIDERS[args.provider](args.model)))
    except LLMError as error:
        print(f"답변을 만들지 못함: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
