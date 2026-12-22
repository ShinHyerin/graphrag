"""새 KEP 문서에 정답 근거와 같은 내용이 있는지 검색 실행 전에 찾는다(정오표 E-14).

실행: python -m experiments.e2.overlap               (E2의 새 passage에서 후보를 찾아 검토표를 만든다)
      python -m experiments.e2.overlap --calibrate   (E1의 확정 정답으로 이 방법이 얼마나 찾는지 잰다)
질문과 검색 순위는 쓰지 않는다. 정답 근거의 문장과 passage만 비교하고, 판단은 사람이 한다.
검토표에는 정답이 들어 있어 research/(git 제외)에 쓴다.
"""
from __future__ import annotations

import argparse
import math
import re
from collections import Counter

from experiments.e2.corpus import E1, E2, ROOT, lines

QUESTIONS = ROOT / "research" / "evaluation" / "PILOT_QUESTIONS_v7.jsonl"
REVIEW = ROOT / "research" / "evaluation" / "E2_GOLD_OVERLAP_REVIEW.md"
TOP = 10  # 요소마다 방법별로 사람이 읽을 passage 수. 점수 기준선은 두지 않는다(정하면 근거가 필요하다)


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9.]*[a-z0-9]", text.lower())}


def rarity(texts: list[set]) -> dict[str, float]:
    count = Counter(w for t in texts for w in t)
    return {w: math.log(1 + len(texts) / n) for w, n in count.items()}


def coverage(span: set, passage: set, weight: dict) -> float:
    """근거 문장의 낱말 중 passage에도 있는 몫. 드문 낱말일수록 크게 센다."""
    total = sum(weight.get(w, 0.0) for w in span)
    return sum(weight.get(w, 0.0) for w in span & passage) / total if total else 0.0


def sources(element: dict) -> list[dict]:
    return [s for group in element["evidence_groups"] for s in group]


def best(scores: dict[str, float], top: int = TOP) -> list[str]:
    return sorted(scores, key=lambda i: (-scores[i], i))[:top]


def candidates(spans: list[set], gold_ids: list[str], pool: list[str], bags: dict, weight: dict, dense: dict) -> list[str]:
    """낱말이 겹치는 것과 뜻이 가까운 것(정답 passage 벡터와의 유사도)을 함께 모은다. 바꿔 쓴 문장도 찾기 위해서다."""
    by_words = {i: max(coverage(s, bags[i], weight) for s in spans) for i in pool}
    by_meaning = {i: max(float(dense[g] @ dense[i]) for g in gold_ids) for i in pool}
    return list(dict.fromkeys(best(by_words) + best(by_meaning)))


def load(corpus):
    import numpy as np

    passages = {p["passage_id"]: p for p in lines(corpus.passages)}
    with np.load(corpus.vectors, allow_pickle=False) as z:
        dense = dict(zip(z["ids"].tolist(), z["dense"]))
    bags = {i: words(p["header"] + "\n" + p["text"]) for i, p in passages.items()}
    return passages, bags, rarity(list(bags.values())), dense


def calibrate() -> None:
    """근거가 여럿인 요소에서 근거 하나만 주고 같은 요소의 다른 근거를 찾는지 본다."""
    passages, bags, weight, dense = load(E1)
    found = total = 0
    for row in lines(QUESTIONS):
        for e in row["gold"]["required_elements"]:
            single = [g[0] for g in e["evidence_groups"] if len(g) == 1]
            ids = {p for s in single for p in s["passage_ids"]}
            for s in single:
                others = ids - set(s["passage_ids"])
                pool = [i for i in passages if i not in s["passage_ids"]]
                if others:
                    hits = others & set(candidates([words(s["span"])], s["passage_ids"], pool, bags, weight, dense))
                    found, total = found + len(hits), total + len(others)
    print(f"다른 근거 {total}건 중 {found}건을 후보로 찾음 ({found / total:.0%}), passage {len(passages)}개 중 근거마다 최대 {2 * TOP}개")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calibrate", action="store_true")
    if parser.parse_args().calibrate:
        return calibrate()
    passages, bags, weight, dense = load(E2)
    known = {p["passage_id"] for p in lines(E1.passages)}
    pool = [i for i in passages if i not in known]
    out = ["# E2 새 문서의 같은 내용 근거 후보 (검색 실행 전)", "", f"새 passage {len(pool)}개. 점수가 아니라 읽고 판단한다.", ""]
    for row in lines(QUESTIONS):
        for e in row["gold"]["required_elements"]:
            gold = sources(e)
            ids = [p for s in gold for p in s["passage_ids"]]
            out += [f"## {e['element_id']}", "", f"주장: {e['claim_en']}", ""]
            for i in candidates([words(s["span"]) for s in gold], ids, pool, bags, weight, dense):
                quoted = "\n".join("> " + line for line in passages[i]["text"].split("\n"))
                out += [f"### {i}", "", passages[i]["header"], "", quoted, ""]
    with REVIEW.open("x", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"-> {REVIEW.name}")


if __name__ == "__main__":
    main()
