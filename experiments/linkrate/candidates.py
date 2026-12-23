"""후보 병합(경로 A, B, C)과 자동 확인 (기준 3, 4, 6절). 네트워크를 쓰지 않는다."""
from __future__ import annotations

from datetime import datetime

from src.ingestion import parsers

from .config import MERGE_CUTOFF
from .details import Details

PATH_ORDER = "ABC"


def _line_with(body: str, number: int) -> str:
    for line in body.splitlines():
        if number in parsers.kk_pr_refs(line):
            return line.strip()
    return ""


def merge(kep: int, issue_body: str | None, search_items: list, changelog_hits: dict) -> list:
    """[{pr, paths, evidence}] 순서: 가장 앞선 경로, 그 안에서 PR 번호. 같은 PR은 한 번만."""
    found: dict[int, dict] = {}

    def add(pr, path, evidence):
        entry = found.setdefault(pr, {"pr": pr, "paths": set(), "evidence": []})
        entry["paths"].add(path)
        text = f"{path} {evidence}"
        if text not in entry["evidence"]:
            entry["evidence"].append(text)

    for pr in parsers.kk_pr_refs(issue_body or ""):
        add(pr, "A", f"이슈 본문: {_line_with(issue_body, pr)}")
    for item in search_items:
        title, body = item.get("title") or "", item.get("body") or ""
        # 검색은 느슨하게 일치하므로 받은 글에 그 KEP가 실제로 있는지 다시 본다
        if kep not in parsers.kep_mentions(f"{title}\n{body}"):
            continue
        lines = [l.strip() for l in f"{title}\n{body}".splitlines() if kep in parsers.kep_mentions(l)]
        add(item["number"], "B", f"PR 본문: {lines[0] if lines else ''}")
    for pr, evidences in changelog_hits.items():
        for evidence in evidences:
            add(pr, "C", evidence)

    ordered = sorted(found.values(), key=lambda c: (min(PATH_ORDER.index(p) for p in c["paths"]), c["pr"]))
    return [{**c, "paths": "".join(sorted(c["paths"]))} for c in ordered]


def is_feature_file(filename: str, details: Details) -> bool:
    """시험, 문서, CHANGELOG 밖의 파일인지 (기준 4절 ③)."""
    parts = filename.split("/")
    directories = parts[:-1] if details.test_dir == "any_segment" else parts[:-1][:1]
    return not (filename.endswith(("_test.go", ".md")) or "test" in directories or parts[0] == "CHANGELOG")


def info_reasons(pr: dict) -> list:
    """PR 정보만으로 알 수 있는 자동 제외 사유. 하나라도 있으면 파일 목록을 받지 않아 호출을 아낀다."""
    reasons = []
    merged = pr.get("merged_at")
    if not merged:
        reasons.append("병합되지 않음")
    elif datetime.fromisoformat(merged.replace("Z", "+00:00")) > MERGE_CUTOFF:
        reasons.append("기준 시각 뒤에 병합됨")
    if parsers.cherry_pick_sources(pr.get("body") or "") or pr["base"]["ref"].startswith("release-"):
        reasons.append("cherry-pick")
    return reasons


def auto_check(pr: dict, files: list | None, details: Details):
    """('통과'|'자동 제외'|'확인 못 함', [사유]). files=None은 파일 목록을 받지 않은 경우."""
    reasons = info_reasons(pr)
    if reasons:
        return "자동 제외", reasons
    if files is None:
        return "확인 못 함", ["파일 목록 없음"]
    if any(is_feature_file(f["filename"], details) for f in files):
        return "통과", []
    # API는 파일 목록을 3,000개까지만 준다. 잘린 목록으로 '기능 코드 없음'이라 말하지 않는다
    if pr.get("changed_files", len(files)) > len(files):
        return "확인 못 함", ["파일 목록이 잘림"]
    return "자동 제외", ["시험·문서·CHANGELOG만 바꿈"]
