"""KEP의 상태, 연결률, 공식 판정 (기준 6~8절). 네트워크를 쓰지 않는다."""
from __future__ import annotations

from .config import GA_TAG, Stop

CONFIRMED, FAILED, UNCERTAIN, NONE = "확인", "조회 실패", "불확실", "없음"
DENOMINATOR = 47          # 어떤 경우에도 줄이지 않는다
PASS_MIN = 33
FAIL_MAX = 23
BASE_CODES = ("V1", "V2a", "V2b")
STRICT_CODES = ("V1",)


def kep_status(rows: list, incomplete: list, codes: tuple) -> str:
    """위에서부터 처음 해당하는 것: 확인, 조회 실패, 불확실, 없음."""
    if any(r.get("verdict") in codes for r in rows):
        return CONFIRMED
    if incomplete or any(r["state"] == "failed" for r in rows):
        return FAILED
    if any(r.get("verdict") == "U" for r in rows):
        return UNCERTAIN
    return NONE


def attach(states: dict, verdicts: dict) -> dict:
    """후보에 사람의 판정을 붙인다. V1이 없는데 볼 후보가 남았으면 계산하지 않는다."""
    result, waiting = {}, []
    for n, kep in states.items():
        rows = [{**c, "verdict": verdicts.get((n, c["pr"]), {}).get("verdict", ""),
                 "exclude_reason": verdicts.get((n, c["pr"]), {}).get("exclude_reason", "")}
                for c in kep["candidates"]]
        # V2만 있는 상태에서 남은 후보를 안 보면 '게이트 변경만'인지 알 수 없다
        if not any(r["verdict"] == "V1" for r in rows):
            pending = [r["pr"] for r in rows if r["state"] == "pending"]
            unread = [r["pr"] for r in rows if r["state"] == "pass" and not r["verdict"]]
            if pending or unread:
                waiting.append(f"KEP-{n}: 받지 않은 후보 {pending}, 검토하지 않은 후보 {unread}")
        result[n] = {**kep, "candidates": rows}
    if waiting:
        raise Stop("아직 볼 후보가 남음:\n" + "\n".join(waiting))
    return result


def official_verdict(confirmed: int, upper: int) -> str:
    """기본 연결률에만 적용한다."""
    if confirmed >= PASS_MIN:
        return "통과"
    if upper <= FAIL_MAX:
        return "탈락"
    if upper < PASS_MIN:
        return "미충족"
    return "보류"


def ratio(count: int) -> str:
    return f"{count}/{DENOMINATOR} = {100 * count / DENOMINATOR:.1f}%"


def _rates(statuses: dict) -> dict:
    counts = {s: sum(1 for v in statuses.values() if v == s) for s in (CONFIRMED, FAILED, UNCERTAIN, NONE)}
    if sum(counts.values()) != DENOMINATOR:
        raise Stop(f"상태의 합이 {DENOMINATOR}이 아님: {counts}")
    upper = counts[CONFIRMED] + counts[FAILED] + counts[UNCERTAIN]
    return {"counts": counts, "confirmed": counts[CONFIRMED], "upper": upper,
            "rate": ratio(counts[CONFIRMED]), "upper_rate": ratio(upper)}


def _kind(codes: set) -> str:
    gates = codes & {"V2a", "V2b"}
    return "V2a와 V2b" if len(gates) == 2 else f"{next(iter(gates))}만"


def alternative_a(states: dict, verdicts: dict) -> dict:
    """A안 병기 (기준 보완 1의 5절). 표시한 줄을 V1로 세는 민감도 값이며 공식 판정을 바꾸지 않는다."""
    tagged = {key for key, row in verdicts.items()
              if row.get("note", "").startswith(GA_TAG) and row["verdict"] in ("V2b", "U")}
    changed = {key: {**row, "verdict": "V1", "exclude_reason": ""} if key in tagged else row
               for key, row in verdicts.items()}
    keps = attach(states, changed)
    result = {"tagged_rows": len(tagged)}
    for name, codes in (("base", BASE_CODES), ("strict", STRICT_CODES)):
        result[name] = _rates({n: kep_status(k["candidates"], k["incomplete_sources"], codes)
                               for n, k in keps.items()})
    return result


def compute(states: dict, verdicts: dict, population: set) -> dict:
    if len(population) != DENOMINATOR or set(states) != population:
        raise Stop(f"계산하는 KEP가 모집단 {DENOMINATOR}개와 다름")
    keps = attach(states, verdicts)
    base = {n: kep_status(k["candidates"], k["incomplete_sources"], BASE_CODES) for n, k in keps.items()}
    strict = {n: kep_status(k["candidates"], k["incomplete_sources"], STRICT_CODES) for n, k in keps.items()}
    basic, narrow = _rates(base), _rates(strict)

    # 엄격에서 빠졌다고 모두 '게이트 변경만'은 아니다. 조회를 끝내지 못했거나 U가 남으면 기능 코드는 미확인이다
    gate_only, unverified = {}, {}
    for n in keps:
        if base[n] != CONFIRMED or strict[n] == CONFIRMED:
            continue
        kind = _kind({r["verdict"] for r in keps[n]["candidates"]})
        target = gate_only if strict[n] == NONE else unverified
        target.setdefault(kind, []).append(n)

    real = {n: [r for r in k["candidates"] if r["state"] != "not_pr"] for n, k in keps.items()}
    ab = c_only = 0
    for n, rows in real.items():
        if base[n] == CONFIRMED:
            if any(set(r["paths"]) & {"A", "B"} for r in rows if r["verdict"] in BASE_CODES):
                ab += 1
            else:
                c_only += 1
    human, auto = {}, {}
    for rows in real.values():
        for r in rows:
            if r["verdict"] == "R":
                human[r["exclude_reason"]] = human.get(r["exclude_reason"], 0) + 1
            if r["state"] == "excluded":
                for reason in r.get("reasons", []):
                    auto[reason] = auto.get(reason, 0) + 1

    return {
        "official_verdict": official_verdict(basic["confirmed"], basic["upper"]),
        "base": basic,
        "strict_sensitivity": narrow,
        "alternative_a_sensitivity": alternative_a(states, verdicts),
        "base_minus_strict": basic["confirmed"] - narrow["confirmed"],
        "gate_only_confirmed": gate_only,
        "feature_code_unverified": unverified,
        "auto_pass_only_ratio": ratio(sum(any(r["state"] == "pass" for r in v) for v in real.values())),
        "any_link_ratio": ratio(sum(bool(v) for v in real.values())),
        "issue_body_link_ratio": ratio(sum(any("A" in r["paths"] for r in v) for v in real.values())),
        "previous_issue_body_values": ["24/47", "37/62"],
        "path_contribution": {"A 또는 B": ab, "C만": c_only},
        "exclude_reasons_human": human,
        "exclude_reasons_auto": auto,
        # V1이 먼저 나와 받지 않은 후보가 있으면 자동 제외 사유의 수는 일부만 센 값이다
        "pending_candidates": sum(r["state"] == "pending" for v in real.values() for r in v),
        "changelog_number_only": sum(len(k.get("changelog_number_only", [])) for k in keps.values()),
        "kep_status": {n: {"base": base[n], "strict": strict[n]} for n in sorted(keps, key=int)},
    }
