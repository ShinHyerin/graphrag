"""E3에 없는 자료를 git으로 받는다: 게이트 문서와 CHANGELOG 절의 릴리스 태그 시각(설계 D1).

실행: python -m experiments.e3.fetch         (받을 목록만 보여 준다. 네트워크를 쓰지 않는다)
      python -m experiments.e3.fetch --run   (승인받은 뒤에만)
REST API는 부르지 않는다. 기존 원본은 덮어쓰지 않고 새 파일만 더한다.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from experiments.e2.corpus import E2_MANIFEST, lines
from experiments.e3 import config, corpus
from src.chunking import release_dates
from src.ingestion import collect, parsers, scope
from src.ingestion.git_source import GitRepo
from src.ingestion.store import RawStore

PIN = scope.REPOS["website"]["pin"]


def wanted_gates(repo) -> list[str]:
    """kep.yaml에 적힌 게이트 중 문서가 있고 아직 받지 않은 것."""
    records = [r for r in lines(E2_MANIFEST) if r["collection_status"] == "collected"]
    store = RawStore(config.RAW)
    named = {g for r in records if r["source_type"] == "kep_metadata"
             for g in parsers.kep_gates(store.read(r["raw_path"]).decode("utf-8", "replace"))}
    documented = {Path(path).stem for kind, _, path in repo.list_tree(PIN, scope.GATE_DOC_DIR) if kind == "blob"}
    return sorted((named & documented) - {r["source_id"][5:] for r in records if r["source_type"] == "gate_doc"})


def wanted_tags() -> tuple[dict, list[str]]:
    """(이미 아는 시각, 새로 받을 태그)."""
    known = json.loads(release_dates.OUTPUT.read_text(encoding="utf-8"))
    store = RawStore(config.LINKRATE_RAW)
    tags = {release_dates.section_tag(a + b) for path in store.root.glob("files/CHANGELOG/*.md")
            for a, b in release_dates.SECTION.findall(store.read(path.relative_to(store.root).as_posix()).decode("utf-8", "replace"))}
    return known, sorted(tags - set(known), key=lambda t: [int(x) for x in t[1:].split(".")])


def tag_dates(tags: list[str]) -> dict:
    """태그 객체만 임시 저장소로 받는다. 이미 가진 객체를 빌려 써서 내려받는 양을 줄인다(E1과 같은 방법)."""
    source = collect.make_repos(collect.RAW)["kubernetes"]
    with tempfile.TemporaryDirectory() as tmp:
        repo = GitRepo(Path(tmp) / "tags.git", scope.REPOS["kubernetes"]["full"], "tree:0")
        repo.init()
        (repo.path / "objects" / "info" / "alternates").write_text(str(source.path.resolve() / "objects") + "\n")
        for line in source.run("for-each-ref", "--format=%(refname) %(objectname)", "refs/tags").stdout.decode().splitlines():
            repo.run("update-ref", *line.split())
        repo.fetch(tags=tags)
        dates = {t: repo.tag_date(t) for t in tags}
    missing = [t for t, d in dates.items() if not d]
    if missing:
        raise config.Stop(f"태그 시각이 없음: {missing}")
    return dates


def main(argv: list[str]) -> None:
    config.check_fixed(config.DESIGN, "e3_design.sha256")
    website = collect.make_repos(collect.RAW)["website"]
    gates, (known, tags) = wanted_gates(website), wanted_tags()
    print(f"게이트 문서 {len(gates)}개, 릴리스 태그 {len(tags)}개")
    if argv != ["--run"]:
        print("\n".join(gates + tags))
        return
    if config.E3.manifest.exists() or config.DATES.exists():
        raise config.Stop("이미 받음 (덮어쓰지 않는다)")
    collector = collect.Collector(collect.RAW, None, {"website": website})  # client가 없어 API를 부를 수 없다
    license_target = {k: v for k, v in collector.targets.items() if k == "LICENSE-website"}
    collector.state_path = collector.state_path.with_name("targets_e3.json")  # E1·E2의 진행 기록을 건드리지 않게
    collector.targets = license_target
    for gate in gates:
        collector.git_file(f"GATE-{gate}", "gate_doc", "website", PIN, f"{scope.GATE_DOC_DIR}/{gate}.md", PIN[:10])
    bad = {k: t.get("reason") for k, t in collector.targets.items() if t["status"] != "collected"}
    if bad:
        raise config.Stop(f"받지 못한 파일이 있음: {bad}")
    dates = {**known, **tag_dates(tags)}
    config.OUT.mkdir(parents=True, exist_ok=True)
    with config.DATES.open("x", encoding="utf-8") as f:
        f.write(json.dumps(dates, indent=1) + "\n")
    corpus.write_manifest([r for r in collect.build_manifest(collector.store, collector.targets)
                           if r["source_type"] == "gate_doc"])


if __name__ == "__main__":
    main(sys.argv[1:])
