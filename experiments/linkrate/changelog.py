"""경로 C: CHANGELOG에서 게이트 이름이 있는 항목이 링크한 PR."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager

from src.ingestion.git_source import GitRepo
from src.ingestion.store import RawStore, git_blob_sha1

from .config import KK_PIN, KK_REPO, Paths, Stop
from .details import Details

VERSIONS = [f"1.{m}" for m in range(2, 39)]                      # 37개
E1_VERSIONS = ["1.29", "1.31", "1.32", "1.33", "1.35", "1.37"]   # 이미 있는 6개
MISSING_VERSIONS = [v for v in VERSIONS if v not in E1_VERSIONS]  # 받을 31개

_LINK = re.compile(r"github\.com/kubernetes/kubernetes/pull/(\d+)")
# 옛 파일의 "(#123, @user)". 링크 안의 [#123]과 다른 저장소의 repo#123은 세지 않는다
_NUMBER = re.compile(r"(?<![\w/\[])#(\d+)\b")


def entries(text: str, unit: str):
    """[(버전 절, 항목 글)]. top_level_bullet은 맨 바깥 목록 항목과 그 안의 들여쓴 줄."""
    result, section, block = [], "", []

    def flush():
        if block:
            result.append((section, "\n".join(block).rstrip()))
            block.clear()

    for line in text.splitlines():
        head = re.match(r"^#{1,6}[ \t]+(.*?)\s*$", line)
        if head:
            flush()
            if re.match(r"^# ", line):
                section = head.group(1)
            continue
        if unit == "line":
            if line.strip():
                result.append((section, line))
            continue
        if re.match(r"^[-*][ \t]", line):
            flush()
            block.append(line)
        elif block and (not line.strip() or line[0].isspace()):
            block.append(line)
        else:
            flush()
    flush()
    return result


def gate_pattern(gate: str, match: str):
    # \b는 한글 등도 단어 글자로 보므로 영문자·숫자·밑줄을 직접 적는다
    flags = re.I if match == "ascii_word_ignore_case" else 0
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(gate)}(?![A-Za-z0-9_])", flags)


def scan(files: dict, gates: dict, details: Details):
    """({KEP: {PR: [근거]}}, {KEP: [번호만 적힌 PR]}). files는 {버전: 본문}."""
    patterns = {n: [(g, gate_pattern(g, details.gate_match)) for g in names] for n, names in gates.items()}
    hits = {n: {} for n in gates}
    bare = {n: set() for n in gates}
    for version in sorted(files, key=lambda v: tuple(map(int, v.split(".")))):
        for section, entry in entries(files[version], details.changelog_entry_unit):
            for number, pats in patterns.items():
                found = [g for g, p in pats if p.search(entry)]
                if not found:
                    continue
                linked = {int(x) for x in _LINK.findall(entry)}
                numbered = {int(x) for x in _NUMBER.findall(entry)} - linked
                if details.changelog_link == "url_or_number":
                    linked |= numbered
                else:
                    bare[number] |= numbered
                evidence = f"CHANGELOG-{version} {section} [{', '.join(found)}] {entry}"
                for pr in sorted(linked):
                    seen = hits[number].setdefault(pr, [])
                    # 파일 앞부분에 같은 항목이 다시 나오므로 근거를 어떻게 남길지 I5가 정한다
                    if details.changelog_duplicates == "every_occurrence" or not seen:
                        seen.append(evidence)
    # 다른 항목에서 링크로 확인된 번호는 '번호만 적힘'으로 다시 세지 않는다
    return hits, {n: sorted(v - set(hits[n])) for n, v in bare.items()}


def read_files(paths: Paths) -> dict:
    """37개를 모두 읽는다. 하나라도 없으면 경로 C가 빠진 채 계산되므로 멈춘다."""
    e1, own = RawStore(paths.e1_raw), RawStore(paths.raw)
    files = {}
    for version in VERSIONS:
        if version in E1_VERSIONS:
            store, rel = e1, f"files/kubernetes/{KK_PIN[:10]}/CHANGELOG/CHANGELOG-{version}.md"
        else:
            store, rel = own, f"files/CHANGELOG/CHANGELOG-{version}.md"
        if not store.has(rel):
            raise Stop(f"CHANGELOG-{version}.md가 없음")
        files[version] = store.read(rel).decode("utf-8", "replace")
    return files


@contextmanager
def lazy_fetch():
    """시작 확인에서 켜 둔 GIT_NO_LAZY_FETCH가 있으면 새 사본에서 blob을 받지 못한다. 여기서만 끈다."""
    previous = os.environ.pop("GIT_NO_LAZY_FETCH", None)
    try:
        yield
    finally:
        if previous is not None:
            os.environ["GIT_NO_LAZY_FETCH"] = previous


def new_repo(paths: Paths) -> GitRepo:
    # E1의 git 사본을 쓰면 받은 파일이 E1 폴더에 쌓인다
    return GitRepo(paths.raw / "_git" / "kubernetes.git", KK_REPO, "blob:none")


def fetch(paths: Paths, repo: GitRepo) -> int:
    """S2. 없는 31개를 받고 고정 commit의 blob 해시와 대조한다. 네트워크를 쓴다."""
    store, saved = RawStore(paths.raw), 0
    with lazy_fetch():
        repo.init()
        if not repo.has_ref(f"refs/pinned/{KK_PIN}"):
            # GitRepo.fetch()는 이력을 모두 받으므로 --depth 1을 직접 준다
            repo.run("fetch", "--quiet", "--no-tags", "--depth", "1", f"--filter={repo.filter_spec}",
                     "origin", f"+{KK_PIN}:refs/pinned/{KK_PIN}")
        for version in MISSING_VERSIONS:
            path = f"CHANGELOG/CHANGELOG-{version}.md"
            blob = repo.blob_sha(KK_PIN, path)
            if blob is None:
                raise Stop(f"고정 commit에 파일이 없음: {path}")
            rel = f"files/{path}"
            if not store.has(rel):
                data = repo.read_blob(KK_PIN, path)
                if git_blob_sha1(data) != blob:
                    raise Stop(f"blob 해시가 다름: {path}")
                store.save(rel, data, {"source_url": f"https://github.com/{KK_REPO}/blob/{KK_PIN}/{path}",
                                       "commit_sha": KK_PIN, "git_blob_sha1": blob})
                saved += 1
            if git_blob_sha1(store.read(rel)) != blob:
                raise Stop(f"저장한 파일의 blob 해시가 다름: {path}")
    return saved
