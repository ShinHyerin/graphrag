"""E2에 더할 KEP의 README와 kep.yaml만 git으로 받는다. REST API는 쓰지 않는다.

실행: python -m experiments.e2.collect         (받을 목록만 보여 준다. 네트워크를 쓰지 않는다)
      python -m experiments.e2.collect --run   (없는 파일을 받고 E2 manifest를 만든다)
E1의 collect.py는 이슈 API까지 부르고 E1 manifest를 다시 쓰므로 실행하지 않는다. 파일 저장 함수만 빌려 쓴다.
"""
from __future__ import annotations

import argparse
import json

from experiments.e2.corpus import E1, E1_MANIFEST, E2_MANIFEST, lines
from src.ingestion import collect, scope

PIN = scope.REPOS["enhancements"]["pin"]
DIRECTORY = "keps/sig-network"
EXPECTED_KEPS = 62  # 결정 문서 9.2. 다르면 범위가 바뀐 것이므로 멈춘다


def kep_folders(entries) -> dict[int, str]:
    """{KEP 번호: 폴더}. '0752-endpointslices'처럼 0으로 시작하는 이름이 있어 문자열이 아니라 정수로 짝짓는다."""
    folders: dict[int, str] = {}
    for kind, _, path in entries:
        prefix = path.rsplit("/", 1)[1].split("-")[0]
        if kind != "tree" or not prefix.isdigit():
            continue
        if int(prefix) in folders:
            raise SystemExit(f"KEP 번호가 겹침: {folders[int(prefix)]}, {path}")
        folders[int(prefix)] = path
    return folders


def targets(folders: dict[int, str], known) -> list[tuple[str, str, str]]:
    """E1에 없는 KEP의 (source_id, source_type, 경로)."""
    return [row for n, folder in sorted(folders.items()) if n not in known
            for row in ((f"KEP{n}-README", "kep_readme", f"{folder}/README.md"),
                        (f"KEP{n}-kep.yaml", "kep_metadata", f"{folder}/kep.yaml"))]


def combined(e1_text: str, records: list[dict]) -> str:
    """E1 기록은 글자 그대로 두고 뒤에 새 기록만 붙인다."""
    known = {json.loads(line)["source_id"] for line in e1_text.split("\n") if line}
    repeated = known & {r["source_id"] for r in records}
    if repeated:
        raise SystemExit(f"E1에 이미 있는 기록: {sorted(repeated)[:5]}")
    return e1_text + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    repo = collect.make_repos(collect.RAW)["enhancements"]
    folders = kep_folders(repo.list_tree(PIN, DIRECTORY))
    wanted = targets(folders, set(E1.keps()))
    if len(folders) != EXPECTED_KEPS or len(wanted) != 2 * (EXPECTED_KEPS - len(E1.keps())):
        raise SystemExit(f"범위가 계획과 다름: KEP {len(folders)}개, 새 파일 {len(wanted)}개")
    print(f"KEP {len(folders)}개, 새 파일 {len(wanted)}개")
    if not args.run:
        print("\n".join(path for _, _, path in wanted))
        return
    if E2_MANIFEST.exists():
        raise SystemExit(f"이미 있음: {E2_MANIFEST.name} (덮어쓰지 않는다)")

    # 파일마다 따로 받으면 요청이 100번이라, git이 늦은 다운로드에 쓰는 것과 같은 방식으로 한 번에 받는다
    blobs = [repo.blob_sha(PIN, path) for _, _, path in wanted]
    repo.run("-c", "fetch.negotiationAlgorithm=noop", "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
             "--filter=blob:none", "origin", *sorted(set(blobs)))

    collector = collect.Collector(collect.RAW, None, {"enhancements": repo})  # client가 없어 API를 부를 수 없다
    collector.state_path = collector.state_path.with_name("targets_e2.json")  # E1의 진행 기록을 건드리지 않게
    collector.targets = {"LICENSE-enhancements": collector.targets["LICENSE-enhancements"]}
    for source_id, kind, path in wanted:
        collector.git_file(source_id, kind, "enhancements", PIN, path, PIN[:10])
    bad = {k: t.get("reason") for k, t in collector.targets.items() if t["status"] != "collected"}
    if bad:
        raise SystemExit(f"받지 못한 파일이 있음 (manifest를 만들지 않는다): {bad}")
    records = [r for r in collect.build_manifest(collector.store, collector.targets) if r["source_type"] != "license"]
    with E2_MANIFEST.open("x", encoding="utf-8") as f:
        f.write(combined(E1_MANIFEST.read_text(encoding="utf-8"), records))
    print(f"새 기록 {len(records)}건, 전체 {len(lines(E2_MANIFEST))}건 -> {E2_MANIFEST.name}")


if __name__ == "__main__":
    main()
