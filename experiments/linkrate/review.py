"""사람 검토 자료(카드, CSV)를 만들고 검토표를 검사한다 (계획 6절).

사람 칸은 항상 빈칸으로 내보낸다. 이 코드는 판정을 채우거나 추천하지 않는다.
이미 만든 검토표는 덮어쓰지 않는다. 사람이 적은 판정이 사라질 수 있기 때문이다.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

from src.ingestion.store import sha256

from .candidates import is_feature_file
from .config import ENH_REPO, GA_TAG, KK_REPO, Stop
from .details import Details

AUTO = ["review_id", "kep", "kep_url", "pr_url", "pr_title", "paths", "evidence", "merge_status",
        "change_summary", "auto_result", "auto_exclude_reason"]
HUMAN = ["verdict", "exclude_reason", "note", "reviewer", "reviewed_on"]
VERDICTS = ("V1", "V2a", "V2b", "R", "U")
EXCLUDE = ("R1", "R2", "R3", "R4", "R5")
GATE_FILES = ("kube_features.go", "versioned_kube_features.go")


class ReviewError(Stop):
    def __init__(self, problems):
        super().__init__("검토표를 고친 뒤 다시 실행:\n" + "\n".join(f"  - {p}" for p in problems))
        self.problems = problems


def safe_cell(value) -> str:
    """Excel이 수식으로 읽거나 줄바꿈을 바꿔 자동 칸의 해시가 어긋나지 않게 한다."""
    text = re.sub(r"[\r\n\t]+", " ", str(value))[:2000]
    return " " + text if text.startswith(("=", "+", "-", "@")) else text


def _digest(row: dict) -> str:
    return sha256(json.dumps([row[c].strip() for c in AUTO], ensure_ascii=False).encode())


def sheets(folder: Path) -> list:
    """review_sheet.csv, review_sheet_2.csv, ... 순서대로."""
    found = [p for p in folder.glob("review_sheet*.csv") if re.fullmatch(r"review_sheet(_\d+)?\.csv", p.name)]
    return sorted(found, key=lambda p: int(re.sub(r"\D", "", p.stem) or 1))


def _read(path: Path) -> list:
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except UnicodeDecodeError:
        raise ReviewError([f"{path.name}: UTF-8이 아님. 'CSV UTF-8' 형식으로 저장"]) from None
    if reader.fieldnames != AUTO + HUMAN:
        raise ReviewError([f"{path.name}: 열 이름이나 순서가 바뀜"])
    if any(None in r or None in r.values() for r in rows):
        raise ReviewError([f"{path.name}: 칸 수가 다른 줄이 있음"])
    return [r for r in rows if any(v.strip() for v in r.values())]


def _summary(files) -> str:
    if files is None:
        return "파일 목록을 받지 않음"
    added = sum(f.get("additions", 0) for f in files)
    deleted = sum(f.get("deletions", 0) for f in files)
    top = sorted(files, key=lambda f: -(f.get("additions", 0) + f.get("deletions", 0)))[:3]
    return f"파일 {len(files)}개 (+{added} -{deleted}): " + ", ".join(f["filename"] for f in top)


def _merge_status(pr: dict) -> str:
    merged = pr.get("merged_at")
    return f"{'병합됨 ' + merged if merged else '병합되지 않음'}, 대상 {pr['base']['ref']}"


def _rows(states: dict, known: dict) -> list:
    """새 줄만. known은 {(KEP, PR 주소): review_id}."""
    rows = []
    for n in sorted(states, key=int):
        sequence = max((int(i.rsplit("-", 1)[1]) for (kep, _), i in known.items() if kep == n), default=0)
        for c in states[n]["candidates"]:
            if c["state"] not in ("pass", "excluded"):
                continue
            url = f"https://github.com/{KK_REPO}/pull/{c['pr']}"
            if (n, url) in known:
                continue
            sequence += 1
            # "3015-1"은 Excel이 날짜로 바꿔 저장하므로 앞에 K를 붙인다
            values = [f"K{n}-{sequence}", n, f"https://github.com/{ENH_REPO}/issues/{n}", url,
                      c["pr_info"].get("title") or "",
                      c["paths"], " | ".join(c["evidence"]), _merge_status(c["pr_info"]),
                      _summary(c["files"]), "통과" if c["state"] == "pass" else "자동 제외",
                      ", ".join(c["reasons"])]
            rows.append({**{k: safe_cell(v) for k, v in zip(AUTO, values)}, **{k: "" for k in HUMAN}})
    return rows


def known_ids(folder: Path) -> dict:
    """{(KEP, PR 주소): review_id}."""
    return {(r["kep"].strip(), r["pr_url"].strip()): r["review_id"].strip()
            for p in sheets(folder) for r in _read(p)}


def export_sheet(folder: Path, states: dict):
    """새 후보만 담은 검토표를 만든다. 만들 줄이 없으면 None."""
    rows = _rows(states, known_ids(folder))
    if not rows:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    index = len(sheets(folder)) + 1
    path = folder / ("review_sheet.csv" if index == 1 else f"review_sheet_{index}.csv")
    with path.with_suffix(".auto.json").open("x", encoding="utf-8") as f:
        json.dump({r["review_id"]: _digest(r) for r in rows}, f)
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=AUTO + HUMAN)
        writer.writeheader()
        writer.writerows(rows)
    return path


def _gate_lines(files, gates) -> list:
    lines = []
    for f in files or []:
        if not f["filename"].endswith(GATE_FILES):
            continue
        for hunk in re.split(r"(?m)^(?=@@)", f.get("patch") or ""):
            if any(g in hunk for g in gates):
                lines += [l for l in hunk.splitlines() if l.startswith(("+", "-"))]
    return lines[:30]


def card(number: str, meta: dict, kep: dict, details: Details, ids: dict) -> str:
    out = [f"# KEP-{number} {meta['title']}", f"- KEP: https://github.com/{ENH_REPO}/issues/{number}",
           f"- 요약: {meta['summary'][:1500]}", f"- 게이트: {', '.join(meta['gates']) or '없음'}",
           "- 순서대로 본다. V1이 나오면 이 KEP는 끝낸다. V2a, V2b, R, U이면 다음 후보를 본다."]
    if kep["incomplete_sources"]:
        out.append(f"- **조회를 끝내지 못한 경로: {', '.join(kep['incomplete_sources'])}**")
    passed = [c for c in kep["candidates"] if c["state"] == "pass"]
    for i, c in enumerate(passed, 1):
        features = [f for f in c["files"] if is_feature_file(f["filename"], details)]
        url = f"https://github.com/{KK_REPO}/pull/{c['pr']}"
        out += ["", f"## 후보 {i} / {len(passed)}   (review_id: {ids.get((number, url), '-')})",
                f"- PR: {url}  \"{c['pr_info'].get('title') or ''}\"",
                "- 연결 근거:"] + [f"    {e[:1000]}" for e in c["evidence"]]
        out += [f"- 병합 상태: {_merge_status(c['pr_info'])}", f"- 변경 내용: {_summary(c['files'])}"]
        out += [f"    {f['filename']}  +{f.get('additions', 0)} -{f.get('deletions', 0)}" for f in features[:30]]
        out.append(f"    시험·문서 등 {len(c['files']) - len(features)}개는 접음")
        gate_lines = _gate_lines(c["files"], meta["gates"])
        if gate_lines:
            out += ["- 게이트 정의의 변경 줄:"] + [f"    {l}" for l in gate_lines]
        body = (c["pr_info"].get("body") or "")[:1500]
        out += ["- PR 설명:"] + [f"    > {l}" for l in body.splitlines()]
    others = [c for c in kep["candidates"] if c["state"] != "pass"]
    if others:
        label = {"excluded": "자동 제외", "failed": "조회 실패", "pending": "아직 받지 않음", "not_pr": "PR이 아님"}
        out += ["", "## 검토하지 않는 후보"]
        out += [f"- #{c['pr']}: {label[c['state']]} {', '.join(c.get('reasons', []))}".rstrip() for c in others]
    return "\n".join(out) + "\n"


def export_cards(folder: Path, keps: dict, states: dict, details: Details) -> None:
    """내용이 달라지면 새 파일(.v2.md)로 만든다. 읽던 카드를 바꾸지 않는다."""
    ids = known_ids(folder)  # 검토표를 먼저 만들어야 카드에 review_id가 적힌다
    cards = folder / "cards"
    cards.mkdir(parents=True, exist_ok=True)
    for n, kep in states.items():
        text = card(n, keps[int(n)], kep, details, ids)
        version = 1
        while True:
            path = cards / (f"KEP-{n}.md" if version == 1 else f"KEP-{n}.v{version}.md")
            if not path.exists():
                path.write_text(text, encoding="utf-8")
                break
            if path.read_text(encoding="utf-8") == text:
                break
            version += 1


def check_human(r: dict) -> list:
    """사람 칸의 형식 문제. 모델 선별 검토표(assisted)도 같은 규칙을 쓴다."""
    problems = []
    rid = r["review_id"]
    verdict, reason, note, reviewer, day = (r[c].strip() for c in HUMAN)
    if not verdict:
        if any((reason, note, reviewer, day)):
            problems.append(f"{rid}: verdict 없이 다른 사람 칸이 채워짐")
        return problems
    # 철자가 다르면 A안 병기에서 조용히 빠지므로 알려 준다
    if re.search(r"GA\s*조건\s*제거", note):
        if not note.startswith(GA_TAG):
            problems.append(f"{rid}: 표시는 note 맨 앞에 {GA_TAG} 그대로")
        elif verdict not in ("V2b", "U"):
            problems.append(f"{rid}: {GA_TAG}는 V2b나 U에만")
    if verdict not in VERDICTS:
        problems.append(f"{rid}: 정해지지 않은 verdict '{verdict}'")
    if verdict == "R" and reason not in EXCLUDE:
        problems.append(f"{rid}: R이면 exclude_reason이 R1~R5")
    if verdict != "R" and reason:
        problems.append(f"{rid}: R이 아니면 exclude_reason은 빈칸")
    if not note or not reviewer:
        problems.append(f"{rid}: note와 reviewer가 필요함")
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise ValueError
        date.fromisoformat(day)
    except ValueError:
        problems.append(f"{rid}: reviewed_on은 YYYY-MM-DD")
    return problems


def read_verdicts(folder: Path) -> dict:
    """검사를 모두 통과하면 {(KEP, PR 번호): 줄}. 걸리면 해당 줄을 알려 주고 고치지 않는다."""
    problems, rows, seen = [], [], set()
    if not sheets(folder):
        raise ReviewError(["검토표가 없음"])
    for path in sheets(folder):
        hashes = json.loads(path.with_suffix(".auto.json").read_text(encoding="utf-8"))
        current = _read(path)
        ids = [r["review_id"].strip() for r in current]
        if sorted(ids) != sorted(hashes):
            problems.append(f"{path.name}: 줄이 빠지거나 늘었거나 review_id가 바뀌거나 겹침")
        for r, review_id in zip(current, ids):
            if review_id in seen:
                problems.append(f"{review_id}: review_id가 겹침")
            seen.add(review_id)
            if hashes.get(review_id) not in (None, _digest(r)):
                problems.append(f"{review_id}: 자동 칸이 바뀜")
            rows.append(r)

    for r in rows:
        rid = r["review_id"]
        if r["auto_result"].strip() == "자동 제외":
            if any(r[c].strip() for c in HUMAN):
                problems.append(f"{rid}: 자동 제외된 줄은 판정하지 않음")
            continue
        problems += check_human(r)

    # KEP마다 위에서부터 본다. V1이 나오기 전의 빈칸은 아직 볼 것이 남았다는 뜻이다
    done = set()
    for r in rows:
        kep, verdict = r["kep"].strip(), r["verdict"].strip()
        if r["auto_result"].strip() == "자동 제외" or kep in done:
            continue
        if verdict == "V1":
            done.add(kep)
        elif not verdict:
            problems.append(f"{r['review_id']}: 아직 검토하지 않음")
    if problems:
        raise ReviewError(problems)
    return {(r["kep"].strip(), int(r["pr_url"].strip().rsplit("/", 1)[1])):
            {c: r[c].strip() for c in AUTO + HUMAN} for r in rows}
