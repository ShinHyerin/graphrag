"""V7: 검증기가 오류를 실제로 잡는지 시험한다. 오류는 메모리의 복사본이나 임시 폴더의 복사본에만 넣는다."""
from __future__ import annotations

import copy
import hashlib
import shutil
import tempfile
from pathlib import Path

from experiments.e2.independent import recompute as R
from experiments.e2.independent.compare import compare


def clone(D: dict) -> dict:
    """passage 원문은 바꾸지 않으므로 복사하지 않는다(크기가 커서)."""
    return {**{k: copy.deepcopy(v) for k, v in D.items() if k != "passages"}, "passages": D["passages"]}


def record(D, m, q, budget=4000, name="main"):
    return next(r for r in D["runs"][name][m]["records"] if r["query_id"] == q and r["budget"] == budget)


def element(S, m, q, n, budget=4000, name="main"):
    row = next(r for r in S[name]["report"]["rows"] if (r["method"], r["query_id"], r["budget"]) == (m, q, budget))
    return row["elements"][n]


def mutations() -> list[tuple]:
    """(이름, 반드시 잡아야 하는 단계, 바꾸는 함수). 검색 입력 오류와 채점 보고서 오류를 모두 넣는다."""
    def drop_reached(D, S):  # 판정을 가르는 근거 하나를 C4-2 후보에서 뺀다
        q, name = "M1", S["main"]["verdict"]["reached_by_c4"]["C4-2"][0]
        gold = next(e for e in D["gold"][q] if e["element_id"] == name)
        ids = {p for g in gold["evidence_groups"] for s in g for p in s["passage_ids"]}
        c = D["runs"]["main"]["C4-2"]["cands"]
        c[q] = [p for p in c[q] if p not in ids]

    def swap(D, S):
        c = D["runs"]["main"]["C4-2"]["cands"]["M6"]
        c[300], c[301] = c[301], c[300]

    def foreign(D, S):
        c = D["runs"]["main"]["C4-1"]["cands"]["M10"]
        c.append(next(p for p in D["runs"]["main"]["C1"]["cands"]["M10"] if p not in set(c)))

    def cut_edge(kind):
        def run(D, S):
            D["graph"]["edges"] = [e for e in D["graph"]["edges"] if e["type"] != kind]
        return run

    def future(D, S):  # 모든 이슈가 Tk 뒤에 공개된 것으로
        for n in D["graph"]["nodes"]["Issue"]:
            n["published_at"] = "2099-01-01T00:00:00Z"

    def letter(D, S):
        i = record(D, "C1", "M3")["items"][3]
        i["text"] = i["text"][:50] + "#" + i["text"][51:]

    def extra(D, S):
        items = record(D, "C2", "M10")["items"]
        items.append(copy.deepcopy(items[0]))

    def flip_fact(D, S):
        for b in (4000, 2000):
            for i in record(D, "C3", "M10", b)["items"]:
                if not i["contains_source_text"]:
                    i["text"] = i["text"].replace("default off", "default on")

    def c1_loss(D, S):
        D["runs"]["main"]["C1"]["cands"]["M2"].pop()

    def filter_loss(D, S):
        D["runs"]["ref"]["C2"]["cands"]["M1"].pop(500)

    def template_loss(D, S):
        D["runs"]["main"]["C3"]["cands"]["M6"].pop(200)

    def fallback(D, S):
        record(D, "C4-2", "M10")["fallback_used"] = True

    def put(path):
        def run(D, S):
            path(S)
        return run

    def set_(get, key, value):
        return put(lambda S: get(S).__setitem__(key, value(get(S)[key]) if callable(value) else value))

    return [
        ("C4-2 후보에서 도달 근거 제거", {"V2", "V3", "V6"}, drop_reached),
        ("C4-2 후보의 이웃 순위 교체", {"V2"}, swap),
        ("C4-1 후보에 연결 안 된 passage 추가", {"V2"}, foreign),
        ("그래프에서 HAS_STATE 제거", {"V2", "V5"}, cut_edge("HAS_STATE")),
        ("그래프에서 TRACKED_BY 제거", {"V2"}, cut_edge("TRACKED_BY")),
        ("이슈 공개 시각을 Tk 뒤로", {"V2"}, future),
        ("C1 후보에서 1개 제거", {"V1"}, c1_loss),
        ("참고 C2 후보에서 1개 제거", {"V1"}, filter_loss),
        ("C3 후보에서 1개 제거", {"V1"}, template_loss),
        ("컨텍스트 원문 한 글자 변경", {"V1"}, letter),
        ("컨텍스트에 항목 추가(예산 초과)", {"V1"}, extra),
        ("대체 표시 변경", {"V1", "V6"}, fallback),
        ("사실 블록의 기본값 뒤집기", {"V5"}, flip_fact),
        ("보고서: 회수 여부 뒤집기", {"V3"}, set_(lambda S: element(S, "C1", "M3", 0), "recovered", False)),
        ("보고서: 후보 포함 뒤집기", {"V3"}, set_(lambda S: element(S, "C4-2", "M6", 1), "reachable", True)),
        ("보고서: 필요 순위 +1", {"V3"}, set_(lambda S: element(S, "C4-1", "M1", 1, 2000), "needed_rank", lambda v: v + 1)),
        ("보고서: 놓친 원인 변경", {"V4"}, set_(lambda S: element(S, "C4-2", "M10", 2), "cause", "NOLINK")),
        ("보고서: 평균 회수율 변경", {"V3"}, set_(lambda S: S["ref"]["report"]["summary"][1], "mean_element_recall_M1_M3_M6_M10", lambda v: v + 0.01)),
        ("사실 보고서: 충돌을 인정으로", {"V5"}, put(lambda S: next(
            e for r in S["main"]["facts"]["rows"] for e in r["elements"] if e["fact"] == "conflict").__setitem__("fact", "yes"))),
        ("판정 코드 변경", {"V6"}, set_(lambda S: S["main"]["verdict"], "code", "ROOM")),
        ("참고 판정의 도달 목록 변경", {"V6"}, set_(lambda S: S["ref"]["verdict"]["reached_by_c4"], "C4-2", [])),
    ]


def fake_rows(missed: dict, reached: dict, fallback=()) -> list[dict]:
    """문항마다 요소 2개인 지어낸 결과. missed와 reached는 {방법: {"M1a", ...}}."""
    return [{"budget": 4000, "query": q, "element": q + e, "method": m, "recovered": q + e not in missed.get(m, ()),
             "reachable": q + e not in missed.get(m, ()) or q + e in reached.get(m, ()), "fallback": (q, m) in fallback}
            for q in R.JUDGED for e in "ab" for m in R.BASE + R.GRAPH]


def rule_cases() -> list[tuple]:
    """(이름, 지어낸 결과, 6.12의 답, 9.5(all)의 답). 답은 규칙 문장을 읽고 손으로 정했다."""
    two = {"M1a", "M3a"}
    lost = {m: two for m in R.BASE + R.GRAPH}
    only = {"C1": {"M1a", "M3a"}, "C2": {"M1b", "M3b"}, "C3": {"M6a", "M10a"}}
    return [
        ("한 기준선이 모두 회수", fake_rows({**lost, "C2": set()}, {}), "EASY", "EASY"),
        ("한 기준선이 1문항만 놓침", fake_rows({**lost, "C3": {"M1a"}}, {}), "UNDECIDED", "UNDECIDED"),
        ("공통으로 놓친 요소 없음", fake_rows(only, {}), "UNDECIDED", "LINK"),
        ("C4-1이 하나 회수", fake_rows({**lost, "C4-1": {"M3a"}}, {}), "ROOM", "ROOM"),
        ("정확히 절반 도달", fake_rows(lost, {"C4-2": {"M1a"}}), "RANKING", "LINK"),
        ("절반 미만 도달", fake_rows({m: two | {"M6a"} for m in R.BASE + R.GRAPH}, {"C4-2": {"M1a"}}), "LINK", "LINK"),
        ("나눠서 도달해도 합치지 않음", fake_rows({m: two | {"M6a", "M6b", "M10a"} for m in R.BASE + R.GRAPH},
                                     {"C4-1": {"M1a", "M3a"}, "C4-2": {"M6a", "M6b"}}), "LINK", "LINK"),
        ("대체된 문항의 도달은 세지 않음", fake_rows(lost, {"C4-2": {"M1a"}}, {("M1", "C4-2")}), "LINK", "LINK"),
    ]


def run(D: dict, S: dict, tok) -> dict:
    out = {"rules": [], "mutations": []}
    for name, rows, amended, original in rule_cases():
        f = R.facts_for_rules(rows)
        got = (R.amended_rule(f), R.original_rule(f))
        out["rules"].append({"시험": name, "기대": [amended, original], "실제": list(got), "통과": got == (amended, original)})

    before = hashlib.sha256(repr((D["runs"], D["graph"], S)).encode()).hexdigest()
    bad, _ = compare(R.recompute(clone(D), tok), copy.deepcopy(S))
    out["clean_input_mismatches"] = len(bad)
    base = {repr(b) for b in bad}
    for name, expected, change in mutations():
        d, s = clone(D), copy.deepcopy(S)
        change(d, s)
        bad, _ = compare(R.recompute(d, tok), s)
        fired = {b[0] for b in bad if repr(b) not in base}
        out["mutations"].append({"오류": name, "기대": sorted(expected), "실제": sorted(fired), "검출": expected <= fired})
    out["originals_untouched"] = before == hashlib.sha256(repr((D["runs"], D["graph"], S)).encode()).hexdigest()

    # V0의 오류 검출: 임시 폴더의 복사본에서 1바이트를 바꾼다
    from experiments.e2.independent.main import check_list
    with tempfile.TemporaryDirectory() as folder:
        source = R.MAIN / "c4_2.candidates.json"
        listing = [(hashlib.sha256(source.read_bytes()).hexdigest(), source.name)]
        target = Path(folder) / source.name
        shutil.copyfile(source, target)
        clean = check_list(listing, Path(folder))
        data = bytearray(target.read_bytes())
        data[1000] ^= 1
        target.write_bytes(data)
        changed = check_list(listing, Path(folder))
        target.unlink()
        gone = check_list(listing, Path(folder))
    out["file_hash"] = {"정상 복사본 통과": clean == [], "1바이트 변경 검출": len(changed) == 1, "삭제 검출": len(gone) == 1}
    return out
