"""검토 대상 선정, 사람 카드, 사람 검토표, 신규 지표 계산 (설계 2~3절). 네트워크를 쓰지 않는다."""
from __future__ import annotations

import csv
import json
import random
import re

from src.ingestion.store import sha256

from .. import metrics, population, review
from ..config import GA_TAG, KK_REPO, Paths, Stop
from . import batch, judge

SEED = 20261223           # 설계 3.3: 실행 전에 고정
PER_KEP = 3
CONTROLS = 10
MISSED_KEPS = 5
CAP = 80
COLUMNS = ["review_id", "kep", "kep_url", "pr_url", "pr_title", "card_file"]
# 설계 4절: 판정 전에 모델 의견(K504-1)이나 사실 카드를 본 줄은 결과에 표시한다
SEEN_BEFORE = {"K504-1": "모델 의견", "K563-1": "사실 카드", "K580-1": "사실 카드",
               "K614-1": "사실 카드", "K752-1": "사실 카드"}


def plan(rows: list, judged: dict) -> dict:
    """모델 판정에서 볼 순서와 점검용 후보를 정한다. 같은 입력이면 항상 같다."""
    by_kep = {}
    for index, row in enumerate(rows):
        by_kep.setdefault(row["kep"], []).append((index, row["review_id"]))

    def rank(review_id):
        verdicts = [j["verdict"] for j in judged[review_id]]
        if not set(verdicts) & set(judge.VALID):
            return None
        return {2: 0, 1: 1, 0: 2}[verdicts.count("V1")]

    candidates, empty = {}, []
    for kep in sorted(by_kep, key=int):
        ranked = sorted((rank(i), index, i) for index, i in by_kep[kep] if rank(i) is not None)
        if ranked:
            candidates[kep] = [i for _, _, i in ranked[:PER_KEP]]
        else:
            empty.append(kep)
    rng = random.Random(SEED)
    missed = {kep: rng.choice([i for _, i in by_kep[kep]])
              for kep in rng.sample(empty, min(MISSED_KEPS, len(empty)))}
    rejected = {}
    for kep in sorted(by_kep, key=int):
        ids = [i for _, i in by_kep[kep]
               if kep not in missed and all(j["verdict"].startswith("R") for j in judged[i])]
        if ids:
            rejected[kep] = ids
    controls = [rng.choice(rejected[kep]) for kep in rng.sample(list(rejected), min(CONTROLS, len(rejected)))]
    return {"candidates": candidates, "controls": controls, "missed": sorted(missed.values())}


def load_plan(paths: Paths) -> dict:
    """처음 정한 계획을 저장하고 다시 만들지 않는다. 사람 판정을 본 뒤 바뀌지 않게 한다."""
    path = batch.folder(paths) / "plan.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    result = plan(judge.pairs(paths), batch.judgments(paths))
    with path.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return result


def sheets(paths: Paths) -> list:
    found = [p for p in paths.review.glob("assisted_sheet*.csv")
             if re.fullmatch(r"assisted_sheet_\d+\.csv", p.name)]
    return sorted(found, key=lambda p: int(p.stem.rsplit("_", 1)[1]))


def _digest(row: dict) -> str:
    return sha256(json.dumps([row[c].strip() for c in COLUMNS], ensure_ascii=False).encode())


def read_sheets(paths: Paths) -> list:
    """지금까지 낸 검토표의 줄. 빈칸, 형식 오류, 자동 칸의 변경이 있으면 멈춘다."""
    rows, problems = [], []
    for path in sheets(paths):
        hashes = json.loads(path.with_suffix(".auto.json").read_text(encoding="utf-8"))
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            current = list(reader)
        if reader.fieldnames != COLUMNS + review.HUMAN or any(None in r or None in r.values() for r in current):
            raise review.ReviewError([f"{path.name}: 열이나 칸 수가 바뀜"])
        current = [r for r in current if any(v.strip() for v in r.values())]
        if sorted(r["review_id"].strip() for r in current) != sorted(hashes):
            problems.append(f"{path.name}: 줄이 빠지거나 늘었음")
        for r in current:
            if hashes.get(r["review_id"].strip()) not in (None, _digest(r)):
                problems.append(f"{r['review_id']}: 자동 칸이 바뀜")
            if not r["verdict"].strip():
                problems.append(f"{r['review_id']}: 아직 검토하지 않음")
            problems += review.check_human(r)
        rows += current
    if problems:
        raise review.ReviewError(problems)
    return rows


def next_ids(selected: dict, rows: list) -> list:
    """다음에 보일 review_id. 확인된 KEP는 더 보지 않는다."""
    shown = {r["review_id"].strip() for r in rows}
    done = {r["kep"].strip() for r in rows if r["verdict"].strip() in judge.VALID}
    wanted = []
    for kep in sorted(selected["candidates"], key=int):
        rest = [i for i in selected["candidates"][kep] if i not in shown]
        if kep not in done and rest:
            wanted.append(rest[0])
    if not rows:
        wanted = list(dict.fromkeys(wanted + selected["controls"] + selected["missed"]))
    random.Random(SEED + len(shown)).shuffle(wanted)  # 점검용이 자리로 드러나지 않게 섞는다
    return wanted[:max(CAP - len(shown), 0)]


def _line(text: str, limit: int = 220) -> str:
    # 설명에 판정 코드가 섞이면 사람이 따라갈 수 있으므로 가린다
    text = re.sub(r"<[^>]*>|\]\([^)]*\)|https?://\S+", " ", str(text))  # 모델 글의 링크와 HTML은 싣지 않는다
    text = re.sub(r"(?<![A-Za-z0-9])(V1|V2[ab]?|R[1-5]|U)(?![A-Za-z0-9])", "(가림)", " ".join(str(text).split()))
    return text[:limit] + ("…" if len(text) > limit else "")


def _code(text: str) -> str:
    """한 줄 코드 표시. 내용에 `가 있어도 깨지지 않게 더 긴 구분자를 쓴다."""
    fence = "`" * (max(map(len, re.findall("`+", text)), default=0) + 1)
    return f"{fence} {text} {fence}"


def card(row: dict, meta: dict, runs: list, files: list) -> str:
    usable = [j for j in runs if not j["problem"]]
    order = {"V1": 0, "V2a": 1, "V2b": 1}
    chosen = min(usable, key=lambda j: order.get(j["verdict"], 2), default=None)
    number = row["pr_url"].strip().rsplit("/", 1)[1]
    evidence = chosen["evidence"] if chosen else []
    if not evidence:  # 근거 줄이 없어도 카드 모양이 달라지지 않게 첫 변경 줄을 보인다
        evidence = [{"file": f["filename"], "line": n, "change": s, "text": t}
                    for f in judge.code_files(files)
                    for s, n, t in judge.diff_lines(f.get("patch")) if s in "+-"][:2]
    out = [f"## {row['review_id']}  KEP {row['kep']} · {meta['title']}",
           f"- PR: https://github.com/{KK_REPO}/pull/{number}/files",
           f"- 하는 일: {_line(chosen['does']) if chosen else '설명 없음'}", "- 핵심 코드:"]
    # 원문 코드는 가리지 않는다. 줄마다 하위 목록으로 두어 한 문단으로 뭉치지 않게 한다
    out += ["  - " + _code(f"{e['file']}:{e['line']}  {e['change']} {e['text'].strip()[:160]}") for e in evidence]
    out += [f"- KEP와 이어지는 근거: {_line(chosen['link']) if chosen else '설명 없음'}",
            f"- 직접 확인: {_line(chosen['check']) if chosen else 'PR의 변경 화면'}",
            "- 판정: V1 / V2a / V2b / R(R1~R5) / U"]
    return "\n".join(out)


HEADER = """# 검토 카드 {round}

설명은 모델이 쓴 것이라 틀릴 수 있다. 코드와 PR 화면을 보고 직접 정한다. 어려우면 U를 고른다.
판정은 `{sheet}`의 verdict 칸에 적고, note·reviewer·reviewed_on(YYYY-MM-DD)도 채운다.

| 코드 | 쉬운 뜻 |
|---|---|
| V1 | 그 KEP의 기능 코드나 API(설정 항목)를 더하거나 바꿈 |
| V2a | 기능 스위치(게이트)를 새로 더하기만 함 |
| V2b | 게이트 단계(alpha, beta, GA)만 바꿈. GA가 되며 확인 조건을 지우고 동작은 그대로 둔 것 포함 |
| R | 유효하지 않음. exclude_reason에 R1(언급만) R2(생성 파일·소유자·의존성만) R3(번호·이름 우연) R4(되돌림·제거만) R5(버그 수정만) |
| U | 정하지 못함 |

V2b나 U를 'GA가 되며 확인 조건을 지운 것' 때문에 골랐다면 note 맨 앞에 [GA조건제거]를 적는다.
"""


def export_round(paths: Paths):
    """다음 카드 묶음과 검토표를 만든다. 더 볼 것이 없으면 None."""
    selected = load_plan(paths)
    wanted = next_ids(selected, read_sheets(paths))
    if not wanted:
        return None
    judged, meta = batch.judgments(paths), judge.population(paths)
    rows = {r["review_id"]: r for r in judge.pairs(paths)}
    index = len(sheets(paths)) + 1
    sheet = paths.review / f"assisted_sheet_{index}.csv"
    cards = paths.review / f"assisted_cards_{index}.md"
    out, texts = [], [HEADER.format(round=index, sheet=sheet.name)]
    for review_id in wanted:
        row = rows[review_id]
        texts.append(card(row, meta[row["kep"]], judged[review_id], judge.material(paths, row)[1]))
        values = [review_id, row["kep"], row["kep_url"], row["pr_url"], row["pr_title"], cards.name]
        out.append({**dict(zip(COLUMNS, values)), **{k: "" for k in review.HUMAN}})
    cards.write_text("\n\n".join(texts) + "\n", encoding="utf-8")
    with sheet.with_suffix(".auto.json").open("w", encoding="utf-8") as f:
        json.dump({r["review_id"]: _digest(r) for r in out}, f)
    with sheet.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS + review.HUMAN)
        writer.writeheader()
        writer.writerows(out)
    return sheet


def compute(paths: Paths) -> dict:
    """신규 지표. 검토가 끝나기 전에는 어떤 개수도 계산하지 않는다."""
    selected, rows = load_plan(paths), read_sheets(paths)
    if not rows or next_ids(selected, rows):
        raise Stop("아직 볼 카드가 남음")
    numbers = {str(n) for n in population.EXPECTED}
    pairs, judged = judge.pairs(paths), batch.judgments(paths)
    if {r["kep"].strip() for r in rows} - numbers or len(numbers) != metrics.DENOMINATOR:
        raise Stop("모집단에 없는 KEP가 있음")

    def keps(chosen):
        return sorted({r["kep"].strip() for r in chosen}, key=int)

    valid = [r for r in rows if r["verdict"].strip() in judge.VALID]
    confirmed = keps(valid)
    alternative = keps(valid + [r for r in rows if r["verdict"].strip() == "U"
                                and r["note"].strip().startswith(GA_TAG)])
    model_keps = [{p["kep"] for p in pairs if judged[p["review_id"]][i]["verdict"] in judge.VALID}
                  for i in range(len(judge.RUNS))]
    layers = {}
    for name in ("controls", "missed"):
        group = [r for r in rows if r["review_id"].strip() in selected[name]]
        layers[name] = {"reviewed": len(group), "human_valid": sum(r in valid for r in group)}
    same = sum(len({j["verdict"] for j in judged[p["review_id"]]}) == 1 for p in pairs)
    return {
        "metric": "모델 선별·사람 확인 연결률 (공식 사람 확인 연결률은 미측정)",
        "conclusion": "모델 보조 방식에서 70% 조건 충족" if len(confirmed) >= metrics.PASS_MIN
        else "이 방식으로는 판정 불가",
        "confirmed": len(confirmed), "rate": metrics.ratio(len(confirmed)), "confirmed_keps": confirmed,
        "unconfirmed_keps": sorted(numbers - set(confirmed), key=int),
        "alternative_a_rate": metrics.ratio(len(alternative)),
        "model_estimate_by_run": [metrics.ratio(len(k)) for k in model_keps],
        "model_estimate_either_run": metrics.ratio(len(set().union(*model_keps))),
        "run_agreement": f"{same}/{len(pairs)}",
        "control_layers": layers,
        "reviewed_rows": len(rows), "cap_reached": len(rows) >= CAP,
        "seen_before_verdict": {r["review_id"]: SEEN_BEFORE[r["review_id"].strip()]
                                for r in rows if r["review_id"].strip() in SEEN_BEFORE},
    }
