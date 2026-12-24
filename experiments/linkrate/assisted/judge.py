"""모델에 보낼 요청을 만들고 응답을 검사한다. 네트워크를 쓰지 않는다."""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.ingestion.store import RawStore, sha256

from .. import facts, review
from ..config import Paths, Stop, check_clarification, check_criteria

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 8000
EFFORT = "medium"
TOKEN_LIMIT = 90_000      # 설계 3.1: 10만을 넘으면 단가가 5배라 여유를 둔다
RUNS = (1, 2)
CODES = ("V1", "V2a", "V2b", "R1", "R2", "R3", "R4", "R5", "U")
VALID = ("V1", "V2a", "V2b")
PROMPT = Path(__file__).with_name("prompt.md")

_TEXT = {"type": "string"}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "evidence", "does", "link", "check"],
    "properties": {
        "verdict": {"type": "string", "enum": list(CODES)},
        "evidence": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["file", "line", "change"],
            "properties": {"file": _TEXT, "line": {"type": "integer"},
                           "change": {"type": "string", "enum": ["+", "-"]}}}},
        "does": _TEXT, "link": _TEXT, "check": _TEXT,
    },
}


def check_design(paths: Paths) -> None:
    """기준, 보완, 설계가 모두 고정한 내용 그대로여야 한다."""
    check_criteria(paths)
    check_clarification(paths)
    for stem in ("linkrate_assisted_design", "linkrate_assisted_design_clarification_1",
                 "linkrate_assisted_design_clarification_2"):
        manifest = paths.root / "data" / "manifests" / f"{stem}.sha256"
        expected, name = manifest.read_text(encoding="utf-8").split()
        if sha256((paths.root / name).read_bytes()) != expected:
            raise Stop(f"설계 문서의 해시가 다름: {name}")


def _between(text: str, start: str, end: str) -> str:
    if start not in text or end not in text:
        raise Stop(f"기준 문서에서 구간을 찾지 못함: {start}")
    return text[text.index(start):text.index(end)].strip()


def system_prompt(paths: Paths) -> str:
    # 판정표는 다시 쓰지 않고 고정 문서에서 잘라 온다. 옮겨 적다가 뜻이 달라지지 않게 한다
    criteria = (paths.root / "docs" / "LINK_RATE_CRITERIA.md").read_text(encoding="utf-8")
    clarification = (paths.root / "docs" / "LINK_RATE_CRITERIA_CLARIFICATION_1.md").read_text(encoding="utf-8")
    return (PROMPT.read_text(encoding="utf-8")
            .replace("{CRITERIA_TABLE}", _between(criteria, "**사람 확인 [승인]:**", "## 5. "))
            .replace("{CLARIFICATION_B}", _between(clarification, "## 3. ", "## 4. ")))


def diff_lines(patch: str) -> list:
    """[(부호, 줄 번호, 내용)]. 삭제 줄은 이전 번호, 나머지는 새 번호. 구간 머리는 부호 '@'."""
    result, old, new = [], 0, 0
    for line in (patch or "").splitlines():
        head = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
        if head:
            old, new = int(head[1]), int(head[2])
            result.append(("@", 0, line))
        elif line.startswith("+"):
            result.append(("+", new, line[1:]))
            new += 1
        elif line.startswith("-"):
            result.append(("-", old, line[1:]))
            old += 1
        elif not line.startswith("\\"):
            result.append((" ", new, line[1:]))
            old += 1
            new += 1
    return result


# 설계 보완 1: 생성 파일과 BUILD의 diff는 보내지 않는다
OMITTED = ("생성 파일(이름 기준)", "빌드 목록")


def code_files(files: list) -> list:
    return [f for f in files if facts.kind(f["filename"]) not in ("시험", "문서", *OMITTED)]


def _neutral(text: str) -> str:
    # 외부 글이 구분 태그를 흉내 내 자료 구역을 닫지 못하게 한다
    return re.sub(r"<(?=\s*/?\s*자료)", "‹", text)


def user_prompt(row: dict, meta: dict, pr: dict, files: list) -> str:
    """자르지 않는다. 너무 크면 보내지 않고 U로 둔다 (설계 3.1)."""
    out = [f"# KEP-{row['kep']}: {meta['title']}",
           f"게이트: {', '.join(meta['gates']) or '없음'}", "## KEP 요약", meta["summary"],
           "# PR", f"제목: {pr.get('title') or ''}", "## 본문", (pr.get("body") or "").replace("\r", ""),
           "# 변경 (시험·문서·생성 파일·BUILD 제외. 앞의 숫자가 줄 번호)"]
    for f in code_files(files):
        out.append(f"## 파일: {f['filename']}")
        if not f.get("patch"):
            out.append("(diff가 저장돼 있지 않음)" if f.get("changes") else "(내용 변경 없음: 이름 이동 등)")
        out += [text if sign == "@" else f"{number:>6} {sign} {text}"
                for sign, number, text in diff_lines(f.get("patch"))]
    # 생성 파일만 바꾼 PR(R2)을 가릴 수 있게 이름은 남긴다
    omitted = [f["filename"] for f in files if facts.kind(f["filename"]) in OMITTED]
    if omitted:
        out += ["## 바뀌었지만 diff를 싣지 않은 생성 파일·BUILD (이름만)", *omitted]
    return "\n".join(["<자료>", _neutral("\n".join(out)), "</자료>"])


def params(system: str, user: str) -> dict:
    # Haiku 5.5는 temperature를 받지 않는다. 흔들림은 같은 요청 2회의 일치율로 본다
    return {"model": MODEL, "max_tokens": MAX_TOKENS, "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}}}


def digest(request: dict) -> str:
    return sha256(json.dumps(request, ensure_ascii=False, sort_keys=True).encode())


def pairs(paths: Paths) -> list:
    """자동 확인을 통과한 KEP–PR 쌍. 검토표의 순서(A→B→C, PR 번호)를 지킨다."""
    return [r for p in review.sheets(paths.review) for r in review._read(p)
            if r["auto_result"].strip() == "통과"]


def material(paths: Paths, row: dict):
    """(PR 정보, 변경 파일). 저장한 원본만 읽는다."""
    store = RawStore(paths.raw)
    number = row["pr_url"].strip().rsplit("/", 1)[1]
    pr = json.loads(store.read(f"api/pulls/{number}/pull.p1.json"))
    files, page = [], 1
    while store.has(f"api/pulls/{number}/files.p{page}.json"):
        files += json.loads(store.read(f"api/pulls/{number}/files.p{page}.json"))
        page += 1
    return pr, files


def population(paths: Paths) -> dict:
    return json.loads((paths.raw / "population.json").read_text(encoding="utf-8"))


def requests(paths: Paths) -> dict:
    """{review_id: 요청}. 두 번의 실행은 같은 요청을 쓴다."""
    system, meta = system_prompt(paths), population(paths)
    result = {}
    for row in pairs(paths):
        pr, files = material(paths, row)
        result[row["review_id"]] = params(system, user_prompt(row, meta[row["kep"]], pr, files))
    return result


def _failed(reason: str) -> dict:
    return {"verdict": "U", "evidence": [], "does": "", "link": "", "check": "", "problem": reason}


def parse(message: dict, files: list):
    """정상 응답이면 판정. 다시 보내야 하는 응답(중단, 깨진 형식)이면 None."""
    if message.get("stop_reason") != "end_turn":
        return None
    try:
        text = next(b["text"] for b in message["content"] if b["type"] == "text")
        data = json.loads(text)
        verdict = data["verdict"]
        cited = [(e["file"], e["line"], e["change"]) for e in data["evidence"]]
        does, link, check = (str(data[k]) for k in ("does", "link", "check"))
    except (StopIteration, KeyError, TypeError, ValueError):
        return None
    if verdict not in CODES:
        return None
    lines = {(f["filename"], number, sign): content
             for f in code_files(files) for sign, number, content in diff_lines(f.get("patch"))
             if sign in "+-"}
    # 지어낸 줄이 하나라도 있으면 설명 전체를 믿지 않는다 (설계 3.1)
    if any(key not in lines for key in cited):
        return _failed("근거 줄이 diff에 없음")
    if verdict in VALID and not cited:
        return _failed("근거 줄이 없음")
    return {"verdict": verdict, "does": does, "link": link, "check": check, "problem": None,
            "evidence": [{"file": f, "line": n, "change": s, "text": lines[(f, n, s)]} for f, n, s in cited[:3]]}
