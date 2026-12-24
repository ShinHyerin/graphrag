"""모델 보조 검토용 사실 카드. 저장한 원본만 읽고 네트워크를 쓰지 않는다.

실행: python -m experiments.linkrate.facts --count 5

기준 문서 5절은 모델 의견을 판정 뒤에만 보여 주게 한다. 그래서 모델이 건마다 설명하지 않고,
이 코드가 모든 후보를 같은 양식으로 뽑는다. 원문과 글자 비교 결과만 담고 결론은 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from src.ingestion.store import RawStore, sha256

from . import review
from .config import KK_REPO, Paths, Stop, check_clarification, check_criteria

LINES_PER_FILE = 200
LINES_PER_PR = 600
BODY_LIMIT = 3000
_ENABLED = r"(?:\w+\.)?\w*FeatureGate\.Enabled\((?:\w+\.)?\w+\)"
_WITH_AND = re.compile(rf"{_ENABLED}\s*&&\s*|\s*&&\s*{_ENABLED}")


def kind(filename: str) -> str:
    """파일 이름만으로 나눈다. 내용을 해석하지 않는다."""
    name = filename.rsplit("/", 1)[-1]
    if name in review.GATE_FILES:
        return "게이트 정의 파일"
    if name.endswith("_test.go") or filename.startswith("test/"):
        return "시험"
    if name.endswith(".md") or filename.startswith("CHANGELOG/"):
        return "문서"
    if name == "BUILD":
        return "빌드 목록"
    if name.startswith(("zz_generated", "generated.")) or name == "types_swagger_doc_generated.go" \
            or filename.startswith("api/openapi-spec/"):
        return "생성 파일(이름 기준)"
    return "그 밖의 파일"


def compare(patch: str) -> dict:
    """추가된 줄을 같은 변경 구간의 삭제된 줄과 글자로 비교한다 (앞뒤 공백 무시, 빈 줄 제외)."""
    counts = {"added": 0, "removed": 0, "same": 0, "same_without_gate": 0, "other": 0}
    for hunk in re.split(r"(?m)^(?=@@)", patch):
        lines = hunk.splitlines()
        removed = [l[1:].strip() for l in lines if l.startswith("-") and l[1:].strip()]
        added = [l[1:].strip() for l in lines if l.startswith("+") and l[1:].strip()]
        counts["added"] += len(added)
        counts["removed"] += len(removed)
        stripped = [_WITH_AND.sub("", l) for l in removed if _WITH_AND.search(l)]
        for line in added:
            if line in removed:
                counts["same"] += 1
            elif line in stripped:
                counts["same_without_gate"] += 1
            else:
                counts["other"] += 1
    return counts


def _gate_checks(files: list, sign: str) -> str:
    found: dict[str, int] = {}
    for f in files:
        if kind(f["filename"]) == "시험":
            continue
        for line in (f.get("patch") or "").splitlines():
            if line.startswith(sign):
                for name in re.findall(r"FeatureGate\.Enabled\((?:\w+\.)?(\w+)\)", line):
                    found[name] = found.get(name, 0) + 1
    return ", ".join(f"`{n}` {c}곳" for n, c in sorted(found.items())) or "없음"


def _fenced(text: str, language: str = "") -> list:
    # 원문 안의 ``` 때문에 양식이 깨지지 않게 더 긴 물결표를 쓴다
    return [f"~~~~~~{language}", text, "~~~~~~"]


def section(row: dict, meta: dict, pr: dict, files: list) -> str:
    number = row["pr_url"].rsplit("/", 1)[1]
    body = pr.get("body") or ""
    out = [f"## {row['review_id']}",
           f"- KEP-{row['kep']}: {meta['title']}  ({row['kep_url']})",
           f"- kep.yaml의 게이트: {', '.join(meta['gates']) or '없음'}",
           f"- PR #{number}: {pr.get('title') or ''}  (https://github.com/{KK_REPO}/pull/{number}/files)",
           f"- 병합: {pr.get('merged_at')}, 대상 {pr['base']['ref']}",
           f"- 수집 경로: {row['paths']}", "", "### KEP 요약 (README 원문)"]
    out += _fenced(meta["summary"][:1500])
    out += ["", "### 후보가 된 근거 (원문)"] + _fenced(row["evidence"].strip())
    cut = f" (전체 {len(body)}자 중 앞 {BODY_LIMIT}자)" if len(body) > BODY_LIMIT else ""
    out += ["", f"### PR 본문{cut}"] + _fenced(body[:BODY_LIMIT].replace("\r", ""))

    out += ["", "### 변경 파일", "", "| 파일 | 분류 | + | − |", "|---|---|---|---|"]
    out += [f"| `{f['filename']}` | {kind(f['filename'])} | {f.get('additions', 0)} | {f.get('deletions', 0)} |"
            for f in files]
    out += ["", "### 글자 비교 (시험·문서 제외)",
            f"- 삭제된 줄의 게이트 확인 `Enabled(...)`: {_gate_checks(files, '-')}",
            f"- 추가된 줄의 게이트 확인 `Enabled(...)`: {_gate_checks(files, '+')}", "",
            "| 파일 | 추가 줄 | 삭제 줄 | 추가 줄 중: 삭제 줄과 같음 | 삭제 줄에서 `Enabled(...) &&`만 빼면 같음 | 둘 다 아님 |",
            "|---|---|---|---|---|---|"]
    code = [f for f in files if kind(f["filename"]) not in ("시험", "문서")]
    for f in code:
        if not f.get("patch"):
            out.append(f"| `{f['filename']}` | diff가 저장돼 있지 않음 | | | | |")
            continue
        c = compare(f["patch"])
        out.append(f"| `{f['filename']}` | {c['added']} | {c['removed']} | {c['same']} | "
                   f"{c['same_without_gate']} | {c['other']} |")

    out += ["", "### diff 원문 (시험·문서·빌드 목록·생성 파일 제외)"]
    budget = LINES_PER_PR
    shown = [f for f in code if kind(f["filename"]) in ("게이트 정의 파일", "그 밖의 파일")]
    # 게이트 정의가 잘려 나가지 않게 먼저 보인다
    for f in sorted(shown, key=lambda f: kind(f["filename"]) != "게이트 정의 파일"):
        lines = (f.get("patch") or "").splitlines()
        take = min(len(lines), LINES_PER_FILE, budget)
        budget -= take
        out += ["", f"**`{f['filename']}`**"]
        if take:
            out += _fenced("\n".join(lines[:take]), "diff")
        if take < len(lines):
            out.append(f"(diff {len(lines)}줄 중 {take}줄만 실음. 나머지는 위의 PR 링크에서 본다)")
    out += ["", "### 이 자료로 알 수 없는 것 (모든 건에 같음)",
            "- PR의 댓글과 리뷰 대화", "- diff에 나오지 않는 주변 코드", "- 실제 실행 동작",
            "- 본문이 가리키는 다른 이슈·PR의 내용"]
    return "\n".join(out) + "\n"


def next_rows(folder: Path, count: int) -> list:
    """KEP마다 다음에 볼 줄 하나씩. 기준의 순서를 지키고 V1이 나온 KEP는 건너뛴다."""
    rows = [r for p in review.sheets(folder) for r in review._read(p) if r["auto_result"].strip() == "통과"]
    done = {r["kep"] for r in rows if r["verdict"].strip() == "V1"}
    result, taken = [], set()
    for r in rows:
        if r["kep"] not in done and r["kep"] not in taken and not r["verdict"].strip():
            result.append(r)
            taken.add(r["kep"])
    return result[:count]


def export(paths: Paths, count: int = 5):
    """(파일 경로, review_id 목록). 같은 내용이 이미 있으면 그 파일을 돌려주고 덮어쓰지 않는다."""
    meta = json.loads((paths.raw / "population.json").read_text(encoding="utf-8"))
    rows = next_rows(paths.review, count)
    if not rows:
        raise Stop("더 볼 후보가 없음")
    store = RawStore(paths.raw)
    sections = []
    for row in rows:
        number = row["pr_url"].strip().rsplit("/", 1)[1]
        pr = json.loads(store.read(f"api/pulls/{number}/pull.p1.json"))
        files, page = [], 1
        while store.has(f"api/pulls/{number}/files.p{page}.json"):
            files += json.loads(store.read(f"api/pulls/{number}/files.p{page}.json"))
            page += 1
        sections.append(section(row, meta[row["kep"]], pr, files))
    ids = [r["review_id"] for r in rows]
    text = ("# 사실 카드\n\n저장한 원문과 글자 비교 결과다. 판정이나 해석은 없다. 코드의 뜻은 기준 문서 4절과 "
            "기준 보완 1을 본다.\n\n" + "\n".join(sections))
    folder = paths.review / "facts"
    folder.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        path = folder / f"batch_{number}.md"
        if not path.exists():
            with path.open("x", encoding="utf-8") as f:
                f.write(text)
            return path, ids
        if path.read_text(encoding="utf-8") == text:
            return path, ids
        number += 1


def main(argv=None, paths: Paths = None) -> int:
    parser = argparse.ArgumentParser(description="모델 보조 검토용 사실 카드")
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args(argv)
    paths = paths or Paths()
    try:
        check_criteria(paths)
        check_clarification(paths)
        path, ids = export(paths, args.count)
    except Stop as e:
        print(f"[멈춤] {e}", file=sys.stderr)
        return 2
    print(f"{path}\nreview_id: {', '.join(ids)}\nsha256: {sha256(path.read_bytes())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
