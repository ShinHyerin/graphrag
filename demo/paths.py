"""근거 passage가 시작점과 그래프에서 어떻게 이어지는지 보여 준다.

PPR 점수는 모든 경로의 합이라 "이 경로 때문에 올라왔다"고 말할 수 없다. 가장 짧은 연결 하나를 보여 줄 뿐이다.
"""
from __future__ import annotations

from collections import defaultdict, deque

from src.retrieval.hops import visible


class Paths:
    def __init__(self, graph: dict, tk: str):
        # C5의 투영과 같은 노드만 쓴다. 평가 시점 뒤의 노드는 길로도 쓰지 않는다
        nodes = {n["uid"]: n for rows in graph["nodes"].values() for n in rows if visible(n, tk)}
        self.owners: dict[str, list] = defaultdict(list)
        for uid in sorted(nodes):
            for passage in nodes[uid].get("source_ids", []):
                self.owners[passage].append(uid)
        self.near: dict[str, list] = defaultdict(list)
        for e in graph["edges"]:
            if e["from"] in nodes and e["to"] in nodes:
                self.near[e["from"]].append((e["to"], f"-{e['type']}->"))
                self.near[e["to"]].append((e["from"], f"<-{e['type']}-"))
        for uid in self.near:
            self.near[uid].sort()  # 길이가 같은 경로 중 늘 같은 것을 고르게

    def find(self, seeds: list[str], target: str) -> tuple[str | None, list[str]]:
        """(출발한 시작점 passage, [노드, 관계, 노드, ...]). 이어지지 않으면 (None, [])."""
        goals = set(self.owners.get(target, ()))
        queue, came = deque(), {}
        for seed in seeds:
            for uid in self.owners.get(seed, ()):
                if uid not in came:
                    came[uid] = (None, seed)
                    queue.append(uid)
        while queue:
            uid = queue.popleft()
            if uid in goals:
                steps = [uid]
                while came[uid][0] is not None:
                    uid, relation = came[uid]
                    steps += [relation, uid]
                return came[uid][1], steps[::-1]
            for other, relation in self.near[uid]:
                if other not in came:
                    came[other] = (uid, relation)
                    queue.append(other)
        return None, []
