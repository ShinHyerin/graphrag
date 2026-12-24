"""E2 결과의 독립 구현 검증: 계산부.

기존 채점·판정·홉 확장 코드(score, verdict, fact_recall, hops)를 import하지 않는다.
기존 채점 보고서(report.json, fact_report.json, verdict.txt)도 여기서는 열지 않는다. 먼저 보면 맞추게 되기 때문이다.
작성자가 기존 코드를 읽은 뒤에 만들었으므로 블라인드 검증이 아니라 "독립 구현 검증"이다.

규칙의 출처: 평가 기준 v2의 2, 4.5, 4.6, 5절, 정오표 E-08·E-09·E-12, 버전 기록 6.3, 6.5~6.9, 6.11, 6.12, 결정 문서 9.5.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
E2 = ROOT / "data/processed/e2"
MAIN, REPEAT, REF = (E2 / "runs" / f"e2_20261222{s}" for s in ("", "_repeat", "_terms_ref"))
QUESTIONS = ROOT / "research/evaluation/PILOT_QUESTIONS_v7.jsonl"
REF_QUESTIONS = ROOT / "research/evaluation/E2_TERMS_REFERENCE.jsonl"
CLAIMS = ROOT / "research/evaluation/FACT_CLAIMS_v1.json"
FILES = {"C1": "c1", "C2": "c2", "C3": "c3", "C4-1": "c4_1", "C4-2": "c4_2"}
BASE, GRAPH = ("C1", "C2", "C3"), ("C4-1", "C4-2")
JUDGED = ("M1", "M3", "M6", "M10")
SEEDS = 5  # 버전 기록 6.8
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"


def jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x]


def load() -> dict:
    """검증 입력만 읽는다. 채점 결과는 들어 있지 않다."""
    def run(folder, methods):
        return {m: {"records": jsonl(folder / f"{FILES[m]}.jsonl"),
                    "cands": json.loads((folder / f"{FILES[m]}.candidates.json").read_text(encoding="utf-8"))}
                for m in methods}

    questions, ref = jsonl(QUESTIONS), jsonl(REF_QUESTIONS)
    main = run(MAIN, FILES)
    return {"passages": {p["passage_id"]: p for p in jsonl(E2 / "passages_v2.jsonl")},
            "graph": json.loads((E2 / "graph_v1.json").read_text(encoding="utf-8")),
            "gold": {q["id"]: q["gold"]["required_elements"] for q in questions},
            "tk": {q["id"]: q["input"]["tk"]["value"] for q in questions},
            "inputs": {"main": {q["id"]: q["input"]["template_inputs"] for q in questions},
                       "ref": {q["id"]: q["input"]["template_inputs"] for q in ref}},
            "claims": json.loads(CLAIMS.read_text(encoding="utf-8"))["claims"],
            # 참고 실행은 C2와 C3만 다시 했으므로 나머지는 본 실행의 것이다(정오표 E-13)
            "runs": {"main": main, "ref": {**main, **run(REF, ("C2", "C3"))}}}


# ---------- 공통 ----------
def when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def alnum(text: str) -> str:
    return "".join(c for c in text.lower() if c in "abcdefghijklmnopqrstuvwxyz0123456789")


def body(p: dict) -> str:
    return p["header"] + "\n" + p["text"]


def tokenizer():
    """토크나이저 파일을 로컬 캐시에서 직접 연다. src의 코드를 거치지 않고, 네트워크도 쓰지 않는다."""
    from tokenizers import Tokenizer

    home = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface"))
    tok = Tokenizer.from_file(str(home / f"hub/models--BAAI--bge-m3/snapshots/{REVISION}/tokenizer.json"))
    tok.no_truncation()
    return tok


# ---------- V2: C4 후보 (SQLite 재귀 질의) ----------
class GraphDB:
    """기존 구현은 집합을 넓혀 가는 파이썬 코드다. 같은 실수를 반복하지 않게 관계형 질의로 다시 푼다."""

    def __init__(self, graph: dict, tk: str):
        limit = when(tk)
        self.kind, self.node = {}, {}
        db = self.db = sqlite3.connect(":memory:")
        db.executescript("CREATE TABLE owner(uid, passage); CREATE TABLE edge(a, b, type, forward);")
        for label, rows in graph["nodes"].items():
            for n in rows:
                stamp = n.get("published_at") or n.get("observed_at")
                if stamp and when(stamp) > limit:
                    continue  # Tk 뒤에 공개된 노드는 확장 전에 뺀다
                self.kind[n["uid"]], self.node[n["uid"]] = label, n
                db.executemany("INSERT INTO owner VALUES (?,?)", [(n["uid"], p) for p in n.get("source_ids", [])])
        self.edges = [e for e in graph["edges"] if e["from"] in self.kind and e["to"] in self.kind]
        for e in self.edges:  # 방향은 무시한다
            db.executemany("INSERT INTO edge VALUES (?,?,?,?)", [(e["from"], e["to"], e["type"], 1),
                                                                 (e["to"], e["from"], e["type"], 0)])
        db.executescript("CREATE INDEX i1 ON owner(passage); CREATE INDEX i2 ON owner(uid); CREATE INDEX i3 ON edge(a);")

    def distances(self, seeds: list[str], hops: int) -> dict[str, int]:
        marks = ",".join("?" * len(seeds))
        return dict(self.db.execute(
            f"""WITH RECURSIVE reach(uid, d) AS (
                  SELECT uid, 0 FROM owner WHERE passage IN ({marks})
                  UNION SELECT edge.b, d + 1 FROM reach JOIN edge ON edge.a = reach.uid WHERE d < ?)
                SELECT uid, MIN(d) FROM reach GROUP BY uid""", (*seeds, hops)))

    def owners(self, passage: str) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT DISTINCT uid FROM owner WHERE passage = ? ORDER BY uid", (passage,))]

    def passages_of(self, uids) -> set[str]:
        return {p for u in uids for (p,) in self.db.execute("SELECT passage FROM owner WHERE uid = ?", (u,))}


def c4_candidates(db: GraphDB, c1: list[str], hops: int) -> tuple[list[str], bool]:
    """(후보, 대체 여부). 후보 = seed + 홉 안 노드의 출처, 순서는 C1."""
    seeds = c1[:SEEDS]
    near = db.distances(seeds, hops)
    if not near:
        return list(c1), True
    allowed = set(seeds) | db.passages_of(near)
    return [p for p in c1 if p in allowed], False


# ---------- V1: C2·C3 후보와 컨텍스트 구성 ----------
_normal: dict[str, list[str]] = {}


def c2_candidates(D: dict, query: str, inputs: dict, c1: list[str]) -> tuple[list[str], bool]:
    """평가 기준 4.6과 버전 기록 6.5."""
    kept = []
    for pid in c1:
        p = D["passages"][pid]
        if pid not in _normal:
            _normal[pid] = [alnum(x) for x in [p.get("kep_title"), p.get("gate"), *(p.get("kep_gates") or []), body(p)] if x]
        if not any(t in field for field in _normal[pid] for t in inputs["terms"]):
            continue
        number = re.match(r"v(\d+)\.(\d+)\.(\d+)", p.get("release") or "")
        if number and inputs["ver_from"] is not None:
            a, b, c = map(int, number.groups())
            value = a * 10**6 + b * 10**3 + c
            if value < inputs["ver_from"] or (inputs["ver_to"] is not None and value > inputs["ver_to"]):
                continue
        kept.append(pid)
    return (kept, False) if kept else (list(c1), True)


def c3_candidates(db: GraphDB, inputs: dict, c1: list[str]) -> tuple[list[str], bool, set]:
    """템플릿 T1~T3을 DB 없이 그래프 파일에서 다시 푼다. (후보, 대체 여부, T2가 말해야 하는 상태들)"""
    terms, low, high = inputs["terms"], inputs["ver_from"], inputs["ver_to"]
    out, into = defaultdict(set), defaultdict(set)
    for e in db.edges:
        out[e["type"], e["from"]].add(e["to"])
        into[e["type"], e["to"]].add(e["from"])
    hit = lambda text: any(t in text for t in terms)
    gates = {u for u, k in db.kind.items() if k == "FeatureGate"}
    named = {g for g in gates if hit(db.node[g]["name_norm"])}
    titled = {u for u, k in db.kind.items() if k == "KEP" and hit(db.node[u]["title_norm"])}
    keps = titled | {k for g in named for k in into["HAS_GATE", g]}
    nodes = set(keps)
    for k in keps:
        issues = out["TRACKED_BY", k]
        listed = {p for i in issues for p in out["LISTS_PR", i]}
        nodes |= issues | listed | into["REFERENCES_KEP", k] | {b for p in listed for b in into["BACKPORT_OF", p]}
        for kind in ("REPLACES", "SEE_ALSO"):
            nodes |= out[kind, k] | into[kind, k]
    states = set()
    for g in named | {g for k in titled for g in out["HAS_GATE", k]}:
        for s in out["HAS_STATE", g]:
            n = db.node[s]
            if (high is None or n["from_ord"] <= high) and (low is None or n["to_ord"] is None or n["to_ord"] >= low):
                nodes.add(s)
                states.add((db.node[g]["name"], n["from_ord"], n["to_ord"], n["stage"], n["default_value"]))
    allowed = db.passages_of(nodes)
    kept = [p for p in c1 if p in allowed]
    return (kept, False, states) if kept else (list(c1), True, set())


def build_context(tok, facts: list[str], cands: list[str], passages: dict, budget: int) -> list[dict]:
    """예산 규칙(버전 기록 6.3): 순서대로 빈 줄로 잇고 budget번째 토큰에서 자른다.

    기존 구현은 passage를 하나 더할 때마다 다시 센다. 여기서는 넉넉히 이어 붙인 전체를 한 번만 토큰화한다.
    """
    parts, ids, size = list(facts), [None] * len(facts), 0
    for pid in cands:
        if size > budget * 2:
            break
        parts.append(body(passages[pid]))
        ids.append(pid)
        size += max(1, passages[pid]["tokens"] - 2)
    full = "\n\n".join(parts)
    offsets = tok.encode(full, add_special_tokens=False).offsets
    offsets = offsets[:budget]
    end = offsets[-1][1] if len(offsets) == budget else len(full)
    items, start, counted = [], 0, 0
    for pid, part in zip(ids, parts):
        if start >= end:
            break
        stop = min(start + len(part), end)
        upto = sum(1 for _, b in offsets if b <= stop)
        items.append({"id": pid, "text": full[start:stop], "tokens": upto - counted})
        counted, start = upto, start + len(part) + 2
    return items


def check_run(D: dict, name: str, db: dict, tok) -> tuple[list, dict]:
    """V1과 V2. (문제 목록, 건수)."""
    bad, count, runs = [], defaultdict(int), D["runs"][name]
    for q, tk in D["tk"].items():
        c1 = runs["C1"]["cands"][q]
        allowed = {i for i, p in D["passages"].items() if when(p["published_at"]) <= when(tk)}
        count["V1 C1 후보 = Tk까지 공개된 전체"] += 1
        if len(c1) != len(set(c1)) or set(c1) != allowed:
            bad.append(("V1", "c1_pool", q))
        inputs = D["inputs"][name][q]
        c3, c3_fallback, states = c3_candidates(db[tk], inputs, c1)
        want = {"C1": (c1, False), "C2": c2_candidates(D, q, inputs, c1), "C3": (c3, c3_fallback),
                "C4-1": c4_candidates(db[tk], c1, 1), "C4-2": c4_candidates(db[tk], c1, 2)}
        for m, (expected, fallback) in want.items():
            check, stored = ("V2" if m in GRAPH else "V1"), runs[m]["cands"][q]
            if m != "C1":
                count[f"{check} {m} 후보 집합"] += 1
                count[f"{check} {m} 후보 순서"] += 1
                if set(stored) != set(expected) or len(stored) != len(expected):
                    bad.append((check, "candidate_set", q, m))
                elif stored != expected:
                    bad.append((check, "candidate_order", q, m))
            records = {r["budget"]: r for r in runs[m]["records"] if r["query_id"] == q}
            if set(records) != {4000, 2000} or sum(r["query_id"] == q for r in runs[m]["records"]) != 2:
                bad.append(("V1", "records", q, m))
                continue
            blocks = [i for i in records[4000]["items"] if not i["contains_source_text"]]
            for budget, r in records.items():
                count["V1 컨텍스트 재구성"] += 1
                if r["fallback_used"] != fallback or r["method"] != m or r["as_of"] != tk:
                    bad.append(("V1", "record_fields", q, m, budget))
                built = build_context(tok, [b["text"] for b in blocks], stored, D["passages"], budget)
                got = [{"id": i["source_chunk_uids"][0] if i["contains_source_text"] else None,
                        "text": i["text"], "tokens": i["tokens"]} for i in r["items"]]
                if [(x["id"], x["text"]) for x in got] != [(x["id"], x["text"]) for x in built]:
                    bad.append(("V1", "context", q, m, budget))
                elif [x["tokens"] for x in got] != [x["tokens"] for x in built]:
                    bad.append(("V1", "tokens", q, m, budget))
                joined = tok.encode("\n\n".join(i["text"] for i in r["items"]), add_special_tokens=False)
                if len(joined.ids) > budget:
                    bad.append(("V1", "over_budget", q, m, budget))
                scores = [i["score"] for i in r["items"] if i["contains_source_text"]]
                if scores != sorted(scores, reverse=True):
                    bad.append(("V1", "score_order", q, m, budget))
            if m == "C3" and not fallback:  # 사실 블록의 게이트 줄이 그래프의 상태와 같은지
                count["V5 C3 게이트 사실 = 그래프 상태"] += 1
                said = {f for f in gate_facts(records[4000]["items"])}
                if said != {(g, a, b, s, d) for g, a, b, s, d in states}:
                    bad.append(("V5", "gate_facts", q, m))
    return bad, dict(count)


# ---------- V3, V4: 회수, 필요 순위, 원인 ----------
def first_rank(element: dict, order: list[str], holds) -> int | None:
    """후보를 앞에서부터 한 개씩 더해 요소가 처음 충족되는 순위(기존 구현은 그룹별 최댓값의 최솟값)."""
    groups = [set(range(len(g))) for g in element["evidence_groups"]]
    for rank, pid in enumerate(order, 1):
        for n, group in enumerate(element["evidence_groups"]):
            groups[n] -= {k for k in groups[n] if pid in group[k]["passage_ids"] and holds(pid, group[k])}
            if not groups[n]:
                return rank
    return None


def present(source: dict, items: list[dict]) -> bool:
    needle = flat(source["span"])
    return any(i["contains_source_text"] and i["source_chunk_uids"][0] in source["passage_ids"]
               and needle in flat(i["text"]) for i in items)


def causes(element: dict, items: list[dict], order: list[str], method: str, passages: dict) -> set[str]:
    """평가 기준 5.3. 가장 높은 순위까지 온 그룹이 여럿이면 원인을 모두 돌려준다(규칙이 모호한 곳을 드러낸다)."""
    place = {p: n for n, p in enumerate(order)}
    far = len(passages) + 1
    rank = lambda s: min((place[p] for p in s["passage_ids"] if p in place), default=far)
    worst = [max(map(rank, g)) for g in element["evidence_groups"]]
    found = set()
    for group, w in zip(element["evidence_groups"], worst):
        if w != min(worst):
            continue
        lacking = [s for s in group if not present(s, items)]
        last = max(map(rank, lacking))
        for s in (s for s in lacking if rank(s) == last):
            if not s["passage_ids"]:
                found.add("NOT_COLLECTED")
            elif not any(flat(s["span"]) in flat(passages[p]["text"]) for p in s["passage_ids"]):
                found.add("CHUNK")
            elif last == far:
                found.add("LEX" if method in ("C1", "C2") else "NOLINK")
            else:
                found.add("BUDGET")
    return found


def elements_table(D: dict, name: str) -> list[dict]:
    runs, P, rows = D["runs"][name], D["passages"], []
    for m, run in runs.items():
        for r in run["records"]:
            q, items, order = r["query_id"], r["items"], run["cands"][r["query_id"]]
            cited = {u for i in items for u in i["source_chunk_uids"]}
            shown = sum(i["contains_source_text"] for i in items)
            for e in D["gold"][q]:
                ok = any(all(present(s, items) for s in g) for g in e["evidence_groups"])
                by_id = first_rank(e, order, lambda p, s: True)
                rows.append({"budget": r["budget"], "query": q, "method": m, "element": e["element_id"], "recovered": ok,
                             "linked": any(all(cited & set(s["passage_ids"]) for s in g) for g in e["evidence_groups"]),
                             "reachable": by_id is not None, "rank": by_id,
                             "rank_by_text": first_rank(e, order, lambda p, s: flat(s["span"]) in flat(body(P[p]))),
                             "c1_rank": first_rank(e, runs["C1"]["cands"][q], lambda p, s: True),
                             "cause": [] if ok else sorted(causes(e, items, order, m, P)), "shown": shown,
                             "fallback": r["fallback_used"]})
    return rows


# ---------- V5: 사실 회수 ----------
def ordinal(text: str, missing: int) -> int:
    parts = [int(x) for x in text.split(".")]
    return parts[0] * 10**6 + parts[1] * 10**3 + (parts[2] if len(parts) == 3 else missing)


def gate_facts(items: list[dict]) -> list[tuple]:
    """사실 블록의 게이트 줄을 (게이트, 시작, 끝, 단계, 기본값)으로. 네 칸이 온전하지 않은 줄(잘린 줄)은 버린다."""
    found = []
    for i in items:
        if i["contains_source_text"]:
            continue
        for line in i["text"].split("\n"):
            cells = line.split(" | ")
            if len(cells) != 4 or cells[3] not in ("default on", "default off"):
                continue
            gate, span, stage, default = cells
            if span.endswith(" onward (end not confirmed)"):
                start, stop = ordinal(span.split(" ")[0], 0), None
            else:
                first, _, last = span.partition(" to ")
                start, stop = ordinal(first, 0), ordinal(last or first, 999)
            found.append((gate, start, stop, stage, default == "default on"))
    return found


def fact_verdict(items: list[dict], claim: dict) -> str:
    """버전 기록 6.11."""
    at = ordinal(claim["version"], 0)
    said = [(s, d) for g, a, b, s, d in gate_facts(items) if g == claim["gate"] and a <= at and (b is None or at <= b)]
    agree = [d == (claim["default"] == "on") and (claim["stage"] is None or s == claim["stage"]) for s, d in said]
    return "no" if not any(agree) else "yes" if all(agree) else "conflict"


def facts_table(D: dict, name: str) -> list[dict]:
    return [{"budget": r["budget"], "query": r["query_id"], "method": m, "element": e["element_id"],
             "fact": fact_verdict(r["items"], D["claims"][e["element_id"]]) if e["element_id"] in D["claims"] else "not_applicable"}
            for m, run in D["runs"][name].items() for r in run["records"] for e in D["gold"][r["query_id"]]]


# ---------- V6: 판정 ----------
def facts_for_rules(rows: list[dict], budget: int = 4000) -> dict:
    """판정에 필요한 집합만 뽑는다. 회수와 도달은 위에서 다시 계산한 값이다."""
    use = [r for r in rows if r["budget"] == budget and r["query"] in JUDGED]
    missed = {m: {(r["query"], r["element"]) for r in use if r["method"] == m and not r["recovered"]} for m in BASE + GRAPH}
    every = {(r["query"], r["element"]) for r in use}
    return {"missed": missed, "shared": missed["C1"] & missed["C2"] & missed["C3"],
            "found": {m: every - missed[m] for m in GRAPH},
            "reached": {m: {(r["query"], r["element"]) for r in use if r["method"] == m and r["reachable"] and not r["fallback"]}
                        for m in GRAPH}}


def original_rule(f: dict, reading: str = "all") -> str:
    """결정 문서 9.5(원래 규칙). "그 요소"의 뜻이 적혀 있지 않아 읽는 법을 인자로 받는다.

    all: 셋이 모두 놓친 요소(평가 기준 5.2의 '링크 도달', E1 실행 전에 고정됨). any: 하나라도 놓친 요소.
    each: 세 방법 각각에 대해, 그 방법이 놓친 요소를 C4가 하나 이상 찾음.
    """
    if any(not f["missed"][m] for m in BASE):
        return "EASY"
    if any(len({q for q, _ in f["missed"][m]}) < 2 for m in BASE):
        return "UNDECIDED"
    found = f["found"]["C4-1"] | f["found"]["C4-2"]
    if reading == "each":
        ok = all(f["missed"][m] & found for m in BASE)
    else:
        ok = bool((f["shared"] if reading == "all" else set().union(*(f["missed"][m] for m in BASE))) & found)
    return "ROOM" if ok else "LINK"


def amended_rule(f: dict) -> str:
    """버전 기록 6.12(공식 판정). C4-1과 C4-2를 합치지 않고 따로 센다."""
    if any(not f["missed"][m] for m in BASE):
        return "EASY"
    if any(len({q for q, _ in f["missed"][m]}) < 2 for m in BASE) or not f["shared"]:
        return "UNDECIDED"
    if any(f["shared"] & f["found"][m] for m in GRAPH):
        return "ROOM"
    if any(len(f["shared"] & f["reached"][m]) / len(f["shared"]) >= 0.5 for m in GRAPH):
        return "RANKING"
    return "LINK"


def verdicts(rows: list[dict]) -> dict:
    f = facts_for_rules(rows)
    names = lambda s: sorted(e for _, e in s)
    return {"original_9.5": {r: original_rule(f, r) for r in ("all", "any", "each")}, "amended_6.12": amended_rule(f),
            "questions_with_misses": {m: sorted({q for q, _ in f["missed"][m]}, key=JUDGED.index) for m in BASE},
            "missed_by_all_baselines": names(f["shared"]),
            "recovered_by_c4": {m: names(f["shared"] & f["found"][m]) for m in GRAPH},
            "reached_by_c4": {m: names(f["shared"] & f["reached"][m]) for m in GRAPH},
            "control_missed": sorted({r["method"] for r in rows if r["query"] == "M2" and r["budget"] == 4000 and not r["recovered"]})}


def recompute(D: dict, tok) -> dict:
    db = {tk: GraphDB(D["graph"], tk) for tk in set(D["tk"].values())}
    out = {}
    for name in D["runs"]:
        problems, counts = check_run(D, name, db, tok)
        rows = elements_table(D, name)
        out[name] = {"problems": problems, "counts": counts, "elements": rows, "facts": facts_table(D, name),
                     "verdict": verdicts(rows)}
    return out
