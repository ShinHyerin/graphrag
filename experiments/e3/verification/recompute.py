"""E3 독립 재계산. 기존 채점 코드를 import하지 않는다(표준 라이브러리만).

실행: python experiments/e3/verification/recompute.py --questions <문항> --runs <결과 폴더> --detail <상세 저장 파일>
회수 여부는 저장된 검색 결과와 문항 파일만으로 다시 계산한다. report.json은 마지막에 대조할 때만 읽는다.
화면에는 집계만 낸다. 문항, 정답, passage ID가 든 상세는 --detail 파일(git 제외 경로)에만 쓴다.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

MAIN = ("F", "R", "K")


def read(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").split("\n") if x]


def flat(text):
    return " ".join(text.split())


def recovered(element, items):
    """근거 묶음 하나의 모든 구간이, 그 passage에서 온 원문 항목에 글자 그대로 있으면 회수."""
    for group in element["evidence_groups"]:
        ok = True
        for source in group:
            wanted, span = set(source["passage_ids"]), flat(source["span"])
            ok = ok and any(i["contains_source_text"] and wanted.intersection(i["source_chunk_uids"]) and span in flat(i["text"])
                            for i in items)
        if ok:
            return True
    return False


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", required=True)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--detail", type=Path, required=True)
    args = parser.parse_args()
    questions = {q["id"]: q for q in read(args.questions)}
    main_ids = [i for i, q in questions.items() if q["kind"] in MAIN]
    found, candidates = {}, {}
    for path in sorted(args.runs.glob("*.jsonl")):
        if path.name == "knockout.jsonl":
            continue
        for r in read(path):
            found[r["method"], r["budget"], r["query_id"]] = [
                recovered(e, r["items"]) for e in questions[r["query_id"]]["gold"]["required_elements"]]
        method = read(path)[0]["method"]
        candidates[method] = json.loads(path.with_suffix(".candidates.json").read_text(encoding="utf-8"))
    methods = sorted({k[0] for k in found})
    recall = {k: mean(v) for k, v in found.items()}

    print("재계산: 주 분석 평균 회수율 (문항", len(main_ids), "개)")
    for budget in (4000, 2000):
        print(" ", budget, {m: round(mean(recall[m, budget, i] for i in main_ids), 4) for m in methods})

    # C2·C2J가 C1과 같게 움직인 문항과 버전 필터가 걸린 문항 (개수와 평균만)
    flagged = {
        "R 검색 용어 없음": [i for i, q in questions.items() if q["kind"] == "R" and not q["input"]["template_inputs"]["terms"]],
        "R 버전 필터 걸림": [i for i, q in questions.items() if q["kind"] == "R" and q["input"]["template_inputs"]["ver_from"] is not None],
    }
    for name, ids in flagged.items():
        print(name, len(ids), "문항")
        for m in ("C2", "C2J"):
            print(f"  {m}: 후보가 C1과 같은 문항 {sum(candidates[m][i] == candidates['C1'][i] for i in ids)}개")
        print("  4000토큰 평균 회수율", {m: round(mean(recall[m, 4000, i] for i in ids), 2) for m in methods} if ids else {})

    report = json.loads((args.runs / "report.json").read_text(encoding="utf-8"))
    theirs = {(r["method"], r["budget"], r["query_id"]): [e["recovered"] for e in r["elements"]] for r in report["rows"]}
    keys = [k for k in set(found) | set(theirs) if k[2] in main_ids]
    elements = sum(len(found.get(k, theirs.get(k))) for k in keys)
    wrong = sum(a != b for k in keys for a, b in zip(found.get(k, []), theirs.get(k, []))) + \
        sum(len(found.get(k, theirs.get(k))) for k in keys if k not in found or k not in theirs)
    print(f"채점 코드와 대조: 주 분석 요소 {elements}개 중 불일치 {wrong}개")
    for v in report["verdict"]:
        mine = mean(recall[v["a"], 4000, i] - recall[v["b"], 4000, i] for i in main_ids)
        print(f"  {v['a']} − {v['b']}: 재계산 {mine:+.4f}, 보고 {v['difference']:+.4f}, {'일치' if abs(mine - v['difference']) < 1e-9 else '불일치'}")

    ranks = {(r["method"], r["budget"], r["query_id"]): [(e["cause"], e["needed_rank"]) for e in r["elements"]] for r in report["rows"]}
    detail = [{"id": i, "kind": q["kind"], "question": q["input"]["question_en"], "answer": q["gold"]["answer"],
               "required_elements": q["gold"]["required_elements"], "flags": [n for n, ids in flagged.items() if i in ids],
               "results": [{"method": m, "budget": b, "recovered": found[m, b, i], "cause_and_rank": ranks.get((m, b, i))}
                           for m in methods for b in (4000, 2000)]} for i, q in questions.items()]
    args.detail.parent.mkdir(parents=True, exist_ok=True)
    with args.detail.open("x", encoding="utf-8") as f:
        f.write(json.dumps(detail, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
