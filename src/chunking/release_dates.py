"""CHANGELOG 절의 공개 시각(릴리스 태그 시각)을 모은다.

실행: python -m src.chunking.release_dates  (git으로 태그 객체만 받는다. API 호출 없음)
수집 원본(data/raw)은 건드리지 않는다. 임시 저장소가 기존 git 객체를 빌려 읽고, 새 객체는 임시 폴더에만 생긴다.
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from src.ingestion import scope
from src.ingestion.collect import RAW, make_repos
from src.ingestion.git_source import GitRepo

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "processed" / "e1" / "release_dates.json"
SECTION = re.compile(r"^# (v\d+\.\d+\.\d+)(-[a-z]+\.\d+)?\s*$", re.M)


def section_tag(heading_version: str) -> str:
    """alpha·beta·rc 절은 그 마이너의 .0 태그 시각을 쓴다(평가 기준 2절)."""
    base, _, suffix = heading_version.partition("-")
    return f"{base.rsplit('.', 1)[0]}.0" if suffix else base


def changelog_tags() -> list[str]:
    repo = make_repos(RAW)["kubernetes"]
    pin = scope.REPOS["kubernetes"]["pin"]
    tags = set()
    for v in scope.CHANGELOG_VERSIONS:
        text = repo.read_blob(pin, f"CHANGELOG/CHANGELOG-{v}.md").decode("utf-8", "replace")
        tags |= {section_tag(a + b) for a, b in SECTION.findall(text)}
    return sorted(tags, key=lambda t: [int(x) for x in t[1:].split(".")])


def main() -> None:
    source = make_repos(RAW)["kubernetes"]
    tags = changelog_tags()
    with tempfile.TemporaryDirectory() as tmp:
        repo = GitRepo(Path(tmp) / "tags.git", scope.REPOS["kubernetes"]["full"], "tree:0")
        repo.init()
        alternates = repo.path / "objects" / "info" / "alternates"
        alternates.write_text(str(source.path.resolve() / "objects") + "\n")
        # 이미 가진 태그를 알려 주면 그 뒤의 이력만 받는다
        have = source.run("for-each-ref", "--format=%(refname) %(objectname)", "refs/tags").stdout.decode()
        for line in have.splitlines():
            ref, sha = line.split()
            repo.run("update-ref", ref, sha)
        repo.fetch(tags=tags)
        dates = {t: repo.tag_date(t) for t in tags}
    missing = [t for t, d in dates.items() if not d]
    if missing:
        raise SystemExit(f"태그 시각이 없음: {missing}")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(dates, indent=1) + "\n", encoding="utf-8")
    print(len(dates), "tags ->", OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
