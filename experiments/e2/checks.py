"""E2 단계별 완료 기준 확인(E2 계획 8절). 문제가 하나라도 있으면 목록을 보여 주고 실패한다.

실행: python -m experiments.e2.checks e1 | sources | passages | vectors | graph
      python -m experiments.e2.checks configs <E1 실행 폴더> <E2 실행 폴더>
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from experiments.e2.corpus import E1, E1_MANIFEST, E2, E2_MANIFEST, ROOT, TK, lines
from src.chunking.build import MAX_TOKENS, utc

HASHES = ROOT / "data" / "manifests" / "e1_files.sha256"
NEW_FILES = 100
KEP_TYPES = {"kep_readme", "kep_metadata"}
ALLOWED_NODES = {"KEP", "FeatureGate"}
ALLOWED_EDGES = {"HAS_GATE", "SEE_ALSO", "REPLACES"}
MAY_DIFFER = {"passages_sha256", "dense_sha256", "graph_version"}


def e1_files(listing: str, root: Path) -> list[str]:
    problems = []
    for line in filter(None, listing.split("\n")):
        digest, path = line.split("  ", 1)
        file = root / path
        if not file.exists():
            problems.append(f"없어짐: {path}")
        elif hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            problems.append(f"바뀜: {path}")
    return problems


def sources(e1_text: str, e2_text: str, expected: int = NEW_FILES) -> list[str]:
    if not e2_text.startswith(e1_text):
        return ["E1 manifest의 기록이 그대로 있지 않음"]
    new = [json.loads(line) for line in e2_text[len(e1_text):].split("\n") if line]
    problems = [] if len(new) == expected else [f"새 기록 {len(new)}건 (계획 {expected}건)"]
    for r in new:
        if r["source_type"] not in KEP_TYPES or r["collection_status"] != "collected":
            problems.append(f"범위 밖이거나 받지 못함: {r['source_id']}")
        elif not r["published_at"] or utc(r["published_at"]) > TK:
            problems.append(f"공개 시각이 없거나 Tk 뒤: {r['source_id']}")
    return problems


def passages(e1: list[dict], e2: list[dict]) -> list[str]:
    after = {p["passage_id"]: p for p in e2}
    problems = [] if len(after) == len(e2) else ["passage ID 중복"]
    problems += [f"E1 passage가 없거나 바뀜: {p['passage_id']}" for p in e1 if after.get(p["passage_id"]) != p]
    known = {p["passage_id"] for p in e1}
    for p in e2:
        if p["tokens"] > MAX_TOKENS:
            problems.append(f"토큰 초과: {p['passage_id']}")
        if p["passage_id"] not in known and (p["source_type"] not in KEP_TYPES or not p["kep_title"]):
            problems.append(f"새 passage의 종류나 KEP 제목이 이상함: {p['passage_id']}")
    return problems


def vectors(e1_ids, e1_dense, e2_ids, e2_dense, least: float = 0.999) -> list[str]:
    """배치 구성이 달라 바이트까지 같지는 않다. 정규화된 벡터의 내적이 코사인 유사도다."""
    place = {i: n for n, i in enumerate(e2_ids)}
    if set(e1_ids) - set(place):
        return ["E1 passage의 벡터가 없음"]
    similar = (e1_dense * e2_dense[[place[i] for i in e1_ids]]).sum(axis=1)
    print(f"E1 passage 벡터의 코사인 유사도 최소 {similar.min():.6f}")
    return [] if similar.min() >= least else [f"유사도 최소 {similar.min():.6f} < {least}"]


def graph(e1: dict, e2: dict) -> list[str]:
    problems = []
    for label, rows in e2["nodes"].items():
        old, new = ({n["uid"]: n for n in g["nodes"][label]} for g in (e1, e2))
        problems += [f"E1 노드가 없거나 바뀜: {uid}" for uid, n in old.items() if new.get(uid) != n]
        if len(new) > len(old) and label not in ALLOWED_NODES:
            problems.append(f"늘면 안 되는 노드: {label}")
    old, new = ({json.dumps(e, sort_keys=True) for e in g["edges"]} for g in (e1, e2))
    problems += [f"E1 관계가 없거나 바뀜: {e}" for e in sorted(old - new)]
    added = sorted({json.loads(e)["type"] for e in new - old} - ALLOWED_EDGES)
    return problems + [f"늘면 안 되는 관계: {kind}" for kind in added]


def configs(e1: dict[str, dict], e2: dict[str, dict]) -> list[str]:
    """{파일 이름: 설정}. 코퍼스와 그래프의 해시 말고는 모두 같아야 같은 검색 방법이다."""
    problems = [] if e1 and set(e1) == set(e2) else [f"방법이 다름: {sorted(e1)} / {sorted(e2)}"]
    for name in sorted(set(e1) & set(e2)):
        differ = {k for k in e1[name].keys() | e2[name].keys() if e1[name].get(k) != e2[name].get(k)}
        if differ - MAY_DIFFER:
            problems.append(f"{name}: {sorted(differ - MAY_DIFFER)}")
    return problems


def run(stage: str, rest: list[str]) -> list[str]:
    read = lambda path: json.loads(Path(path).read_text(encoding="utf-8"))
    if stage == "e1":
        return e1_files(HASHES.read_text(encoding="utf-8"), ROOT)
    if stage == "sources":
        return sources(E1_MANIFEST.read_text(encoding="utf-8"), E2_MANIFEST.read_text(encoding="utf-8"))
    if stage == "passages":
        return passages(lines(E1.passages), lines(E2.passages))
    if stage == "vectors":
        import numpy as np

        with np.load(E1.vectors, allow_pickle=False) as a, np.load(E2.vectors, allow_pickle=False) as b:
            return vectors(list(a["ids"]), a["dense"], list(b["ids"]), b["dense"])
    if stage == "graph":
        return graph(read(E1.graph), read(E2.graph))
    if stage == "configs":
        return configs(*({p.name: read(p) for p in Path(folder).glob("*.config.json")} for folder in rest))
    raise SystemExit("단계: e1, sources, passages, vectors, graph, configs")


if __name__ == "__main__":
    found = run(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:])
    if found:
        raise SystemExit("\n".join([f"문제 {len(found)}건"] + found[:20]))
    print("문제 없음:", " ".join(sys.argv[1:]))
