"""판정에 넣지 않는 확인: C4 도달 경로, 공유 근거, C1과 C4의 후보 비교, 벡터 차이, 정답 ID 노출, decide() 의존."""
from __future__ import annotations

import ast
import os
import re
import subprocess

from experiments.e2.independent import recompute as R


def source_supports(edge: dict, db: R.GraphDB, passages: dict) -> bool | None:
    """관계가 출처 passage의 내용과 맞는지. 규칙은 src/graph/RULES.md. 확인할 출처가 없으면 None."""
    text = "\n".join(R.body(passages[p]) for p in edge["source_ids"] if p in passages)
    if not text:
        return None
    number = lambda uid: re.sub(r"\D", "", uid)
    a, b, kind = edge["from"], edge["to"], edge["type"]
    if kind == "TRACKED_BY":
        return number(a) == number(b)
    if kind == "HAS_GATE":
        return re.search(rf"\b{re.escape(db.node[b]['name'])}\b", text) is not None
    if kind == "HAS_STATE":
        owner = {passages[p].get("gate") for p in edge["source_ids"]}
        return owner == {db.node[a]["name"]} and set(edge["source_ids"]) <= set(db.node[b]["source_ids"])
    if kind in ("LISTS_PR", "BACKPORT_OF", "REFERENCES_KEP", "REPLACES", "SEE_ALSO"):
        return re.search(rf"(?<!\d)0*{number(b)}(?!\d)", text) is not None
    return None


def paths(D: dict, tok=None) -> tuple[list, list]:
    """공통으로 놓쳤고 C4-2 후보에 있는 요소마다 seed -> 노드 -> 관계 -> passage의 가장 짧은 경로. (요약, 상세)."""
    rows = R.elements_table(D, "main")
    f, P = R.facts_for_rules(rows), D["passages"]
    short, full = [], []
    for q, name in sorted(f["shared"]):
        db = R.GraphDB(D["graph"], D["tk"][q])
        c1, cands = (D["runs"]["main"][m]["cands"][q] for m in ("C1", "C4-2"))
        seeds = c1[:R.SEEDS]
        element = next(e for e in D["gold"][q] if e["element_id"] == name)
        gold = {p for g in element["evidence_groups"] for s in g for p in s["passage_ids"]}
        inside = [p for p in cands if p in gold]
        line = {"요소": name, "C4-2 후보 안의 정답 passage 수": len(inside), "그래프 노드에 속한 정답 passage 수": sum(bool(db.owners(p)) for p in gold),
                "정답 passage 수": len(gold)}
        if not inside:
            short.append({**line, "경로": None})
            continue
        first = inside[0]  # 순위가 가장 높은 정답 passage. 필요 순위를 정하는 근거다
        marks, owners = ",".join("?" * len(seeds)), db.owners(first)
        walks = db.db.execute(f"""
            WITH RECURSIVE walk(seed, uid, d, trail) AS (
              SELECT passage, uid, 0, uid FROM owner WHERE passage IN ({marks})
              UNION ALL SELECT seed, edge.b, d + 1, trail || '|' || edge.type || '|' || edge.forward || '|' || edge.b
                        FROM walk JOIN edge ON edge.a = walk.uid WHERE d < 2)
            SELECT DISTINCT seed, d, trail FROM walk WHERE uid IN ({",".join("?" * len(owners))}) ORDER BY d, seed, trail""",
                                  (*seeds, *owners)).fetchall()
        least = walks[0][1]
        checked = []
        for seed, d, trail in (w for w in walks if w[1] == least):
            cells = trail.split("|")
            nodes, steps = cells[0::3], list(zip(cells[1::3], cells[2::3]))
            ok, shape = seed in db.node[nodes[0]].get("source_ids", []) and first in db.node[nodes[-1]].get("source_ids", []), [db.kind[nodes[0]]]
            support = []
            for (kind, forward), a, b in zip(steps, nodes, nodes[1:]):
                start, end = (a, b) if forward == "1" else (b, a)
                edge = [e for e in db.edges if (e["from"], e["to"], e["type"]) == (start, end, kind)]
                ok = ok and len(edge) >= 1
                support.append(source_supports(edge[0], db, P) if edge else False)
                shape += [f"-{kind}->" if forward == "1" else f"<-{kind}-", db.kind[b]]
            checked.append({"seed": seed, "nodes": nodes, "shape": " ".join(shape), "ok": ok, "support": support, "passage": first})
        short.append({**line, "가장 짧은 홉": least, "가장 짧은 경로 수": len(checked), "경로 모양": sorted({c["shape"] for c in checked}),
                      "seed와 passage가 노드에 속하고 관계가 존재": all(c["ok"] for c in checked),
                      "관계가 출처 내용과 맞음": None if least == 0 else all(s for c in checked for s in c["support"]),
                      "seed 종류": sorted({P[c["seed"]]["source_type"] for c in checked}), "정답 passage 종류": P[first]["source_type"]})
        full.append({"요소": name, "정답 passage": first, "소유 노드": owners, "경로": checked})
    # 공유 근거: 같은 passage나 같은 노드로 닿은 요소를 하나로 묶는다
    groups = {kind: {} for kind in ("passage", "노드")}
    for x in full:
        groups["passage"].setdefault(x["정답 passage"], []).append(x["요소"])
        groups["노드"].setdefault(tuple(x["소유 노드"]), []).append(x["요소"])
    short.append({"공유 근거로 묶은 도달": {k: sorted(v.values()) for k, v in groups.items()}})
    return short, full


def pools(D: dict) -> list[dict]:
    """같은 후보 수로 견주면 C1과 C4-2가 공통으로 놓친 요소를 얼마나 담는가(탐색적)."""
    rows = R.elements_table(D, "main")
    shared = sorted(R.facts_for_rules(rows)["shared"])
    at = {(r["method"], r["query"], r["element"]): r["rank"] for r in rows if r["budget"] == 4000}
    out = []
    for q, e in shared:
        size = len(D["runs"]["main"]["C4-2"]["cands"][q])
        r1, r4 = at["C1", q, e], at["C4-2", q, e]
        out.append({"요소": e, "C1 필요 순위": r1, "C1 상위 121 안": r1 is not None and r1 <= 121, "C4-2 필요 순위": r4,
                    "C4-2 후보 수": size, "C4-2 후보 안": r4 is not None, "C1 상위 (C4-2 후보 수) 안": r1 is not None and r1 <= size})
    return out


def vectors() -> dict:
    import numpy as np

    old, new = (np.load(R.ROOT / f"data/processed/{e}/embeddings_v2_bge-m3.npz", allow_pickle=False) for e in ("e1", "e2"))
    place = {p: n for n, p in enumerate(new["ids"].tolist())}
    a, b = old["dense"], new["dense"][[place[p] for p in old["ids"].tolist()]]
    differ = np.array([x.tobytes() != y.tobytes() for x, y in zip(a, b)])
    x, y = a.astype("float64"), b.astype("float64")
    cosine = (x * y).sum(1) / np.linalg.norm(x, axis=1) / np.linalg.norm(y, axis=1)
    low = cosine[differ]
    return {"E1 벡터": len(a), "바이트가 다른 벡터": int(differ.sum()), "형식": [str(a.dtype), str(b.dtype)],
            "코사인 최소": float(low.min()), "코사인 중앙값(다른 것만)": float(np.median(low)),
            "0.9999 미만": int((low < 0.9999).sum()), "차이 벡터의 최대 길이": float(np.linalg.norm(x - y, axis=1).max())}


def git(*args) -> str:
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}  # 빠진 객체를 받으려고 네트워크를 쓰지 않게 한다
    return subprocess.run(["git", *args], cwd=R.ROOT, capture_output=True, text=True, check=True, env=env).stdout


def exposure(D: dict) -> tuple[dict, dict]:
    """추적 중이거나 새로 만든 파일에 정답 passage ID나 정답 구간이 있는지. 상세에만 ID를 적는다."""
    sources = [s for es in D["gold"].values() for e in es for g in e["evidence_groups"] for s in g]
    ids, spans = {p for s in sources for p in s["passage_ids"]}, {R.flat(s["span"]) for s in sources}
    found, data_only = {}, []
    new = [p for p in git("ls-files", "--others", "--exclude-standard").split("\n") if p]
    for path in [p for p in git("ls-files").split("\n") if p] + new:
        file = R.ROOT / path
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="ignore")
        hit, quoted = sorted(i for i in ids if i in text), sum(s in R.flat(text) for s in spans)
        if path.startswith("data/processed/") and (hit or quoted):
            data_only.append(path)  # 그래프는 모든 passage ID를 담는다. 어느 것이 정답인지는 드러나지 않는다
        elif hit or quoted:
            found[path] = {"ids": hit, "spans": quoted, "committed": path not in new}
    detail, brief = {}, []
    for path, x in found.items():
        commits = {i: git("log", "--all", "--format=%h", "-S", i, "--", path).split() for i in x["ids"]}
        remote = {c: sorted(b.strip() for b in git("branch", "-r", "--contains", c).split("\n") if b.strip())
                  for cs in commits.values() for c in cs}
        detail[path] = {**x, "commits": commits, "remote": remote}
        lines = [n for n, t in enumerate((R.ROOT / path).read_text(encoding="utf-8").split("\n"), 1) if any(i in t for i in x["ids"])]
        brief.append({"파일": path, "정답 ID 수": len(x["ids"]), "정답 구간 수": x["spans"], "줄": lines, "커밋됨": x["committed"],
                      "커밋": sorted(remote), "원격 추적 브랜치": sorted({b for bs in remote.values() for b in bs})})
    return {"정답 ID 전체": len(ids), "노출": brief, "ID 목록만 있는 데이터 파일": data_only}, detail


def old_script_dependency() -> dict:
    """기존 분석 스크립트가 무엇을 가져다 쓰는지 구문 트리로 확인한다. 실행하지 않는다."""
    out = {}
    for path in sorted((R.ROOT / "experiments/e2/verification").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names]
        calls = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "decide"]
        out[path.name] = {"프로젝트 import": [n for n in names if n.startswith(("experiments", "src"))], "decide() 호출 줄": calls,
                          "report.json을 읽음": "report.json" in path.read_text(encoding="utf-8")}
    return out


def run(D: dict) -> tuple[dict, dict]:
    short, full = paths(D)
    brief, detail = exposure(D)
    return ({"paths": short, "pools": pools(D), "vectors": vectors(), "exposure": brief, "old_scripts": old_script_dependency()},
            {"paths": full, "exposure": detail})
