"""C4의 고정 홉 확장: C1 상위 passage가 속한 노드에서 1홉 또는 2홉 안의 노드를 모은다.

C3처럼 후보를 C1 점수 순서 그대로 쓴다. C1과의 차이가 "후보를 링크로 좁히는 것" 하나가 되게 하기 위해서다.
관계의 방향은 보지 않는다(결정 문서의 투영 규칙).
"""
from __future__ import annotations

from collections import defaultdict

SEEDS = 5  # 결과를 보기 전에 정한 값. 예산에 들어가는 20개를 모두 쓰면 작은 그래프가 거의 다 덮인다
NO_SEED = "seed passage가 그래프의 어느 노드에도 속하지 않음"


def visible(node: dict, tk: str) -> bool:
    """Tk 뒤에 공개된 노드는 확장 전에 뺀다. 지나가는 길로도 쓰면 안 된다."""
    at = node.get("published_at") or node.get("observed_at")
    return at is None or at <= tk


class Projection:
    def __init__(self, graph: dict, tk: str):
        self.sources = {n["uid"]: n.get("source_ids", [])
                        for rows in graph["nodes"].values() for n in rows if visible(n, tk)}
        self.neighbors: dict[str, set] = defaultdict(set)
        for e in graph["edges"]:
            if e["from"] in self.sources and e["to"] in self.sources:
                self.neighbors[e["from"]].add(e["to"])
                self.neighbors[e["to"]].add(e["from"])
        self.owners: dict[str, set] = defaultdict(set)
        for uid, passages in self.sources.items():
            for passage in passages:
                self.owners[passage].add(uid)

    def nodes_within(self, seeds: list[str], hops: int) -> set:
        reached = set().union(*(self.owners.get(s, set()) for s in seeds))
        frontier = reached
        for _ in range(hops):
            frontier = set().union(*(self.neighbors.get(uid, set()) for uid in frontier)) - reached
            reached = reached | frontier
        return reached

    def candidates(self, seeds: list[str], hops: int) -> set:
        """seed 자체는 그래프에 없어도 남긴다(확장이 C1의 상위 결과를 버리면 안 된다)."""
        return set(seeds).union(*(self.sources[uid] for uid in self.nodes_within(seeds, hops)))


def c4(results: list[tuple[dict, float]], projection: Projection, hops: int) -> tuple[list, str | None]:
    """(결과, 대체 사유)."""
    seeds = [p["passage_id"] for p, _ in results[:SEEDS]]
    if not projection.nodes_within(seeds, 0):
        return results, NO_SEED
    candidates = projection.candidates(seeds, hops)
    return [(p, score) for p, score in results if p["passage_id"] in candidates], None
