"""기록에 적힌 값으로 문항과 정답을 만든다(설계 4절, 보완 1). LLM도, 사람의 해석도 쓰지 않는다.

실행: python -m experiments.e3.questions count   (유형별 후보 수만 보여 준다)
      python -m experiments.e3.questions build   (질문 틀과 passage를 고정한 뒤 한 번만)
문항이 그래프에서 나오지 않게 그래프 파일과 src/graph를 읽지 않고, 링크 표기도 여기서 따로 찾는다.
"""
from __future__ import annotations

import json
import random
import re
import sys
from collections import Counter, defaultdict

import yaml

from experiments.e2.corpus import lines
from experiments.e3 import config
from src.chunking import chunker
from src.retrieval import terms

KK_PR = re.compile(r"(?:github\.com/kubernetes/kubernetes/pull/|kubernetes/kubernetes#)(\d+)")
KEP_REF = re.compile(r"(?:github\.com/kubernetes/enhancements/issues/|kubernetes/enhancements#|"
                     r"keps/sig-network/0*|\bKEP[- ]?#?0*)(\d{2,5})\b", re.I)
CITED = re.compile(r"\[#(\d+)\]\(https://github\.com/kubernetes/kubernetes/pull/\1\)")
VERSION = re.compile(r"v?(\d+\.\d+)(?:\.0)?")
RELATIONS = ("see-also", "replaces", "superseded-by")
# kep.yaml의 필드 이름을 질문 문장에 그대로 쓰지 않는다(보완 4절)
PHRASES = {"see-also": "names as related", "replaces": "says it replaces", "superseded-by": "says it was superseded by"}


def squash(text: str) -> str:
    return " ".join(text.split())


# --- 기록 읽기 ------------------------------------------------------------
def milestones(meta: dict, text: str) -> dict:
    """{단계: (버전, kep.yaml의 그 줄)}. 버전 형식이 아니면 넣지 않는다."""
    found = {}
    block = re.search(r"^milestone:[^\n]*\n((?:[ \t]+[^\n]*\n?|\s*\n)+)", text, re.M)
    for stage in config.STAGES:
        value = str((meta.get("milestone") or {}).get(stage) or "").strip()
        version = VERSION.fullmatch(value)
        line = re.search(rf"^[ \t]*({stage}:[ \t]*[\"']?{re.escape(value)}[\"']?)", block[1], re.M) if block else None
        if version and line:
            found[stage] = (version[1], line[1])
    return found


def read_kep(text: str) -> dict:
    meta = yaml.safe_load(text)
    refs = {}
    for relation in RELATIONS:
        values = [str(v) for v in meta.get(relation) or [] if v]
        numbers = {int(m[1]) for v in values for m in [re.search(r"/0*(\d+)-", v) or re.search(r"(\d{2,5})", v)] if m}
        refs[relation] = (values, numbers)
    gates = [g["name"] for g in meta.get("feature-gates") or [] if isinstance(g, dict) and g.get("name")]
    return {"title": str(meta.get("title") or "").strip(), "milestones": milestones(meta, text), "status": meta.get("status"),
            "refs": refs, "gates": gates}


def listed_prs(body: str) -> dict:
    """{단계: {PR: 그 줄}}. 이슈 본문에서 단계 제목이나 단계 항목 아래에 적힌 k/k PR."""
    stage, found = None, defaultdict(dict)
    for line in chunker.clean(body).split("\n"):
        numbers = [int(n) for n in KK_PR.findall(line)]
        head = re.match(r"[\s\-*#\[\]xX:]*(alpha|beta|stable|GA)\b", line, re.I)
        if head:
            stage = {"ga": "stable"}.get(head[1].lower(), head[1].lower())
        for n in numbers:
            found[stage][n] = line.strip()
    return found


def note_text(entry: str) -> str:
    """항목에서 링크·작성자 꼬리표를 뺀 문장."""
    text = re.split(r"\s*\(\[#\d+\]\(", entry, maxsplit=1)[0]
    return squash(re.sub(r"^[-*]\s+", "", text))


def gate_stages(text: str) -> list[dict]:
    """게이트 문서 앞머리의 단계 항목. span은 문서에 적힌 그대로다."""
    front = re.match(r"---\n(.*?)\n---", text, re.S)
    out = []
    for m in re.finditer(r"^[ \t]*- stage:.*?(?=^[ \t]*- stage:|^\S|\Z)", front[1] if front else "", re.M | re.S):
        item = yaml.safe_load(m[0])[0]
        if "fromVersion" in item and "defaultValue" in item:
            name = str(item.get("stage") or "").lower()
            out.append({"stage": {"ga": "stable"}.get(name, name),
                        "from": str(item["fromVersion"]), "to": str(item["toVersion"]) if "toVersion" in item else None,
                        "default": item["defaultValue"], "span": m[0].strip()})
    return out


def order(version: str) -> tuple:
    return tuple(int(x) for x in version.split("."))


def gate_differs(kep: dict, stage: str, gate_docs: dict) -> bool | None:
    """kep.yaml의 단계 버전이 게이트 문서의 같은 단계 시작 버전과 다른가. 비교할 수 없으면 None."""
    if len(kep["gates"]) != 1 or kep["gates"][0] not in gate_docs:
        return None
    started = {s["from"] for s in gate_stages(gate_docs[kep["gates"][0]]) if s["stage"] == stage}
    return kep["milestones"][stage][0] not in started


# --- 후보 -----------------------------------------------------------------
class Index:
    """passage에서 근거 구간을 찾는다. 검색 결과는 보지 않는다."""

    def __init__(self, passages: list[dict]):
        self.by_source = defaultdict(list)
        self.cited = defaultdict(list)  # PR -> [(CHANGELOG 항목 첫 줄, passage)]
        for p in passages:
            self.by_source[p["source_id"]].append(p)
            if p["source_type"] == "changelog" and p["release"]:
                for line in p["text"].split("\n"):
                    if re.match(r"[-*]\s", line):
                        for n in set(CITED.findall(line)):
                            self.cited[int(n)].append((line.strip(), p))

    def evidence(self, source_id: str, span: str) -> dict | None:
        ids = [p["passage_id"] for p in self.by_source[source_id] if squash(span) in squash(p["text"])]
        return {"source_id": source_id, "span": span, "passage_ids": ids} if ids else None

    def minors(self, pr: int) -> list[str]:
        """PR을 적은 릴리스 절들의 마이너 버전. alpha·rc 절은 그 마이너에 든다."""
        return sorted({".".join(p["release"].split("-")[0].lstrip("v").split(".")[:2]) for _, p in self.cited[pr]}, key=order)

    def changelog(self, pr: int) -> list[dict]:
        groups = defaultdict(list)
        for line, p in self.cited[pr]:
            groups[line].append(p)
        return [{"source_id": found[0]["source_id"], "span": line, "passage_ids": sorted(p["passage_id"] for p in found)}
                for line, found in sorted(groups.items())]


def element(name: str, *groups) -> dict | None:
    kept = [g for g in groups if g and all(g)]
    return {"element_id": name, "evidence_groups": kept} if kept else None


def item(kind: str, kep: int, values: dict, answer: dict, elements: list) -> dict | None:
    if not all(elements):
        return None  # 근거 구간이 passage 하나에 글자 그대로 있지 않다
    return {"kind": kind, "kep": kep, "values": values, "answer": answer, "elements": elements}


def candidates(keps: dict, issues: dict, prs: dict, gate_docs: dict, index: Index) -> dict:
    """{유형: {KEP: [문항 후보]}}. keps·issues는 번호로, prs는 {번호: {merged_at, title, body}}."""
    out = {kind: defaultdict(list) for kind in "FRKTS"}
    titles = Counter(terms.norm(k["title"]) for k in keps.values())
    usable = {n for n, k in keps.items() if n not in config.DEV_KEPS and k["title"]
              and titles[terms.norm(k["title"])] == 1 and not re.search(r"\b\d{3,}\b", k["title"])}

    def add(found):
        if found:
            out[found["kind"]][found["kep"]].append(found)

    def milestone(n, stage):
        return index.evidence(f"KEP{n}-kep.yaml", keps[n]["milestones"][stage][1])

    listing = {n: listed_prs(body) for n, body in issues.items()}
    notes = defaultdict(set)
    for n, found in index.cited.items():
        for line, _ in found:
            notes[note_text(line)].add(n)

    for n in sorted(usable):
        kep = keps[n]
        for stage in config.STAGES:
            found = listing.get(n, {}).get(stage, {})
            if len(found) == 1:  # 단계에 PR이 하나일 때만 질문이 하나로 정해진다
                (pr, line), = found.items()
                entries, minors = index.changelog(pr), index.minors(pr)
                if len(minors) == 1:  # 마이너 버전이 여럿이면 답이 하나가 아니다(보완 S1)
                    add(item("F", n, {"title": kep["title"], "stage": stage},
                             {"pr": pr, "minor": minors[0], "entries": [e["span"] for e in entries]},
                             [element("E1", [index.evidence(f"I{n}", line)]), element("E2", *[[e] for e in entries])]))
            if stage in kep["milestones"]:
                version = kep["milestones"][stage][0]
                place = element("E1", [milestone(n, stage)])
                add(item("S", n, {"title": kep["title"], "stage": stage}, {"version": version}, [place]))
                if len(kep["gates"]) == 1 and kep["gates"][0] in gate_docs:
                    gate = kep["gates"][0]
                    covering = [s for s in gate_stages(gate_docs[gate]) if order(s["from"]) <= order(version)
                                and (s["to"] is None or order(version) <= order(s["to"]))]
                    # 계획 버전과 문서의 단계가 어긋나거나 아직 나오지 않은 버전이면 기본값을 묻지 않는다(보완 S3)
                    if len(covering) == 1 and covering[0]["stage"] == stage and order(version) <= order(config.LATEST_STABLE):
                        add(item("T", n, {"title": kep["title"], "stage": stage},
                                 {"version": version, "default": covering[0]["default"]},
                                 [place, element("E2", [index.evidence(f"GATE-{gate}", covering[0]["span"])])]))
        for relation in RELATIONS:
            values, numbers = kep["refs"][relation]
            other = next(iter(numbers), None)
            if len(values) == 1 and len(numbers) == 1 and other in usable - {n}:
                for stage, (version, _) in keps[other]["milestones"].items():
                    add(item("K", n, {"title": kep["title"], "relation": relation, "stage": stage},
                             {"kep": other, "version": version},
                             [element("E1", [index.evidence(f"KEP{n}-kep.yaml", values[0])]),
                              element("E2", [milestone(other, stage)])]))

    for pr, record in sorted(prs.items()):
        body = chunker.clean(record["body"])
        numbers = {int(x) for x in KEP_REF.findall(record["title"] + "\n" + body)}
        kep = next(iter(numbers), None)
        if not record["merged_at"] or len(numbers) != 1 or kep not in usable:
            continue
        reference = next((line.strip() for line in body.split("\n") if KEP_REF.search(line)), None)
        lines_found = {note_text(line) for line, _ in index.cited[pr]}
        for note in sorted(lines_found):
            # 번호나 주소가 든 문장은 답을 알려 주고, 같은 문장을 쓴 PR이 여럿이면 답이 하나가 아니다
            if notes[note] != {pr} or not 40 <= len(note) <= 400 or KEP_REF.search(note) or re.search(r"#\d|https?://", note):
                continue
            listed = [line for found in listing.get(kep, {}).values() for n, line in found.items() if n == pr]
            direct = [index.evidence(f"PR{pr}", reference)] if reference else None
            around = [[e, index.evidence(f"I{kep}", listed[0])] for e in index.changelog(pr)] if listed else []
            for stage, (version, _) in keps[kep]["milestones"].items():
                add(item("R", kep, {"note": note, "stage": stage}, {"kep": kep, "pr": pr, "version": version},
                         [element("E1", direct, *around), element("E2", [milestone(kep, stage)])]))
    return out


# --- 고르기 ---------------------------------------------------------------
def assign(found: dict, rng: random.Random) -> dict:
    """{KEP: 유형}. KEP 하나에 주 분석 문항 하나. 목표 수를 채우는 짝을 찾고, 모자라면 다른 유형으로 채운다."""
    slots = [kind for kind, size in config.TARGET.items() for _ in range(size)]
    keps = sorted({k for kind in config.TARGET for k in found[kind]})
    rng.shuffle(keps)
    owner: dict[int, int] = {}  # 자리 -> KEP

    def place(kep, seen):
        for s, kind in enumerate(slots):
            if s in seen or kep not in found[kind]:
                continue
            seen.add(s)
            if s not in owner or place(owner[s], seen):
                owner[s] = kep
                return True
        return False

    for kep in keps:
        place(kep, set())
    chosen = {kep: slots[s] for s, kep in owner.items()}
    for kep in keps:
        if len(chosen) < config.MAIN_TOTAL and kep not in chosen:
            chosen[kep] = next(kind for kind in config.TARGET if kep in found[kind])
    return chosen


def select(found: dict) -> list[dict]:
    rng = random.Random(config.SEED)
    chosen = assign(found, rng)
    if len(chosen) < config.MAIN_MIN:
        raise config.Stop(f"주 분석 문항이 {len(chosen)}개뿐. {config.MAIN_MIN}개 미만이면 실행하지 않는다(설계 4.1)")
    picked = [rng.choice(found[kind][kep]) for kep, kind in sorted(chosen.items())]
    for kind, size in config.SIDE.items():
        keps = sorted(found[kind])
        picked += [rng.choice(found[kind][k]) for k in sorted(rng.sample(keps, min(size, len(keps))))]
    return picked


def labels(found: dict, keps: dict, gate_docs: dict) -> dict:
    """보고에서 나눠 보는 표시(보완 6절). 고르거나 빼는 데 쓰지 않는다."""
    n = found["answer"].get("kep", found["kep"])  # 정답 값을 가져온 KEP
    stage = found["values"]["stage"]
    differs = None if found["kind"] == "F" else gate_differs(keps[n], stage, gate_docs)
    return {"gate_doc_differs": differs, "not_implemented": keps[n]["status"] != "implemented"}


def rows(picked: list[dict], templates: dict, names: list[str], general: set[str], keps: dict, gate_docs: dict) -> list[dict]:
    """검색 코드는 id와 input만 읽는다. 형식은 기존 문항 파일과 같다."""
    out, count = [], Counter()
    for p in picked:
        count[p["kind"]] += 1
        name = f"{p['kind']}{count[p['kind']]:02d}"
        values = dict(p["values"])
        if "relation" in values:
            values["relation"] = PHRASES[values["relation"]]
        question = templates[p["kind"]].format(**values)
        out.append({"id": name, "kind": p["kind"], "cluster": p["kep"], "labels": labels(p, keps, gate_docs),
                    "input": {"question_en": question, "tk": {"value": config.TK},
                              "template_inputs": terms.template_inputs(question, names, general)},
                    "gold": {"answer": p["answer"],
                             "required_elements": [{**e, "element_id": f"{name}-{e['element_id']}"} for e in p["elements"]]}})
    return out


def problems(row: dict, passages: dict) -> list[str]:
    """만든 문항을 passage와 다시 맞춰 본다. 하나라도 있으면 쓰지 않는다."""
    bad = []
    elements = row["gold"]["required_elements"]
    if len(elements) != (1 if row["kind"] == "S" else 2):
        bad.append("근거 요소 수")
    if len(elements) == 2:
        first, second = ({s["source_id"] for g in e["evidence_groups"] for s in g} for e in elements)
        if first == second:
            bad.append("근거가 한 문서에 있음")
    for e in elements:
        for s in (s for g in e["evidence_groups"] for s in g):
            if not s["passage_ids"] or any(squash(s["span"]) not in squash(passages[i]["text"]) for i in s["passage_ids"]):
                bad.append(f"근거 구간이 passage에 없음: {e['element_id']}")
            if any(passages[i]["published_at"] > config.TK for i in s["passage_ids"]):
                bad.append(f"평가 시점 뒤의 근거: {e['element_id']}")
    question = row["input"]["question_en"]
    if re.search(r"#\d|https?://", question) or KEP_REF.search(question):
        bad.append("질문에 번호나 주소가 있음")
    return bad


# --- 실행 -----------------------------------------------------------------
def read_records() -> tuple[dict, dict, dict, dict]:
    from experiments.e3.corpus import E3Builder

    builder = E3Builder(count=len)
    keps, issues, prs, gate_docs = {}, {}, {}, {}
    for r in builder.records:
        kind, source = r["source_type"], r["source_id"]
        if r["collection_status"] != "collected":
            continue
        if kind == "kep_metadata":
            keps[int(re.match(r"KEP(\d+)", source)[1])] = read_kep(builder.file_text(r))
        elif kind == "issue":
            issues[int(source[1:])] = builder.api_item(r).get("body") or ""
        elif kind == "pull_request":
            found = builder.api_item(r)
            prs[int(source[2:])] = {"merged_at": found.get("merged_at"), "title": found.get("title") or "",
                                    "body": found.get("body") or ""}
        elif kind == "gate_doc":
            gate_docs[source[5:]] = builder.file_text(r)
    return keps, issues, prs, gate_docs


def main(argv: list[str]) -> None:
    if argv not in (["count"], ["build"]):
        raise config.Stop("단계: count, build")
    config.check_fixed(config.DESIGN, "e3_design.sha256")
    config.check_fixed(config.SUPPLEMENT, "e3_supplement_1.sha256")
    passages = lines(config.E3.passages)
    keps, issues, prs, gate_docs = read_records()
    found = candidates(keps, issues, prs, gate_docs, Index(passages))
    if argv == ["count"]:
        print({kind: len(v) for kind, v in found.items()}, "주 분석 KEP", len({k for t in config.TARGET for k in found[t]}))
        return
    config.check_code()
    config.check_fixed(config.E3.passages, "e3_passages.sha256")
    general = {w for w in config.GENERAL_WORDS.read_text(encoding="utf-8").splitlines() if w and not w.startswith("#")}
    result = rows(select(found), json.loads(config.TEMPLATES.read_text(encoding="utf-8")),
                  terms.corpus_names(passages), general, keps, gate_docs)
    by_id = {p["passage_id"]: p for p in passages}
    bad = {r["id"]: found for r in result if (found := problems(r, by_id))}
    if bad:
        raise config.Stop(f"검사를 통과하지 못한 문항: {bad}")
    with config.QUESTIONS.open("x", encoding="utf-8") as f:  # 한 번 만든 문항을 덮어쓰지 않는다
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in result))
    print(Counter(r["kind"] for r in result), "->", config.QUESTIONS.name)


if __name__ == "__main__":
    main(sys.argv[1:])
