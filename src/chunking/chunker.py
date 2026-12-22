"""문서를 passage로 나누는 규칙. 파일이나 모델을 읽지 않는 순수 함수만 둔다.

원칙: 제목 경계를 넘어 합치지 않고, 문단·목록 항목 단위로 채우며, 겹침은 두지 않는다.
겹치면 토큰 예산 안에 같은 문장이 두 번 들어가 방법 비교가 흐려진다.
"""
from __future__ import annotations

import re
from typing import Callable, NamedTuple

Counter = Callable[[str], int]


class Span(NamedTuple):
    start: int
    end: int
    headings: tuple[str, ...]


def clean(text: str) -> str:
    """줄 번호는 그대로 두고, 화면에 보이지 않는 것만 지운다.

    - HTML 주석: GitHub에서 렌더링되지 않는 이슈·PR·KEP 템플릿 안내문
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)


def drop_download_sections(text: str) -> str:
    """CHANGELOG의 "Downloads for …" 절을 통째로 비운다. 줄 번호는 유지한다.

    파일 해시와 이미지 링크 표뿐이고 자연어 문장이 없다. 해시 행만 지우면 머리글만 남은 빈 표가
    passage가 되므로 절 단위로 뺀다. 절은 같은 수준이나 더 높은 수준의 다음 제목에서 끝난다.
    """
    lines = text.split("\n")
    level = None  # 지우는 중인 절의 제목 수준
    for i, line in enumerate(lines):
        heading = re.match(r"(#{1,6})\s+(.*)", line)
        if heading:
            depth = len(heading.group(1))
            if level is not None and depth <= level:
                level = None
            if level is None and heading.group(2).startswith("Downloads for"):
                level = depth
        if level is not None:
            lines[i] = ""
    return "\n".join(lines)


def is_boilerplate(body: str) -> bool:
    """내용이 없는 조각: 제목 줄뿐이거나 CHANGELOG의 "변경 없음" 자리표시.

    제목은 머리말의 경로에 이미 들어 있다.
    """
    lines = [line.strip() for line in body.split("\n") if line.strip()]
    return all(re.match(r"#{1,6}(\s|$)", line) or line == "_Nothing has changed._" for line in lines)


def markdown_blocks(text: str) -> list[Span]:
    """빈 줄, 제목, 최상위 목록 항목에서 끊는다. 코드 블록 안에서는 끊지 않는다."""
    blocks: list[Span] = []
    headings: list[tuple[int, str]] = []
    path: tuple[str, ...] = ()
    start = offset = 0
    fenced = False

    def close(end: int):
        nonlocal start
        if text[start:end].strip():
            blocks.append(Span(start, end, path))
        start = end

    previous_blank = False
    for line in text.splitlines(keepends=True):
        is_fence = line.lstrip().startswith(("```", "~~~"))
        heading = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if heading:
            close(offset)
            level = len(heading.group(1))
            headings = [h for h in headings if h[0] < level] + [(level, heading.group(2))]
            path = tuple(h[1] for h in headings)
        elif not fenced and (previous_blank or re.match(r"([-*+]|\d+\.)\s", line)):
            close(offset)
        if is_fence:
            fenced = not fenced
        previous_blank = not fenced and not line.strip()
        offset += len(line)
    close(offset)
    return blocks


CODE_DECLARATION = re.compile(r"^(func|type|var|const|import)\b")


def code_blocks(text: str) -> list[Span]:
    """Go 최상위 선언마다 끊는다. 선언 바로 위의 주석은 선언에 붙인다."""
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    cuts = {0, len(lines)}
    for i, line in enumerate(lines):
        if CODE_DECLARATION.match(line):
            while i and lines[i - 1].startswith("//"):
                i -= 1
            cuts.add(i)
    ordered = sorted(cuts)
    return [Span(offsets[a], offsets[b], ()) for a, b in zip(ordered, ordered[1:]) if "".join(lines[a:b]).strip()]


def _pieces(text: str, span: Span, fits: Callable[[int, int], bool]) -> list[Span]:
    """한도를 넘는 블록을 줄 → 문장 → 낱말 → 글자 순으로 더 잘게 나눈다."""
    if fits(span.start, span.end):
        return [span]
    body = text[span.start:span.end]
    for pattern in (r"\n", r"(?<=[.!?。])\s+", r"\s+"):
        cuts = [span.start + m.end() for m in re.finditer(pattern, body) if 0 < m.end() < len(body)]
        if cuts:
            bounds = [span.start, *cuts, span.end]
            out: list[Span] = []
            for a, b in zip(bounds, bounds[1:]):
                out += _pieces(text, Span(a, b, span.headings), fits)
            return out
    middle = (span.start + span.end) // 2
    return (_pieces(text, Span(span.start, middle, span.headings), fits)
            + _pieces(text, Span(middle, span.end, span.headings), fits))


def pack(text: str, blocks: list[Span], count: Counter, max_tokens: int,
         header_for: Callable[[tuple[str, ...]], str]) -> list[Span]:
    """같은 제목 아래의 블록을 한도까지 이어 붙인다. 한도는 머리말을 포함한 값이다."""
    def fits_under(headings):
        header = header_for(headings)
        return lambda a, b: count(header + "\n" + text[a:b].strip()) <= max_tokens

    units: list[Span] = []
    for block in blocks:
        units += _pieces(text, block, fits_under(block.headings))

    out: list[Span] = []
    for unit in units:
        if not text[unit.start:unit.end].strip():
            continue
        if out and out[-1].headings == unit.headings and fits_under(unit.headings)(out[-1].start, unit.end):
            out[-1] = Span(out[-1].start, unit.end, unit.headings)
        else:
            out.append(unit)
    return out


def line_range(text: str, start: int, end: int) -> tuple[int, int]:
    """앞뒤 공백을 뺀 내용이 걸치는 줄 번호(1부터)."""
    body = text[start:end]
    first = start + len(body) - len(body.lstrip())
    last = start + len(body.rstrip())
    return text.count("\n", 0, first) + 1, text.count("\n", 0, last) + 1
