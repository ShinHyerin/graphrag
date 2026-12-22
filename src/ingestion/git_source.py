"""고정 commit·태그의 파일을 git 프로토콜로 읽는다 (HTML 크롤링, API 호출 없음).

부분 클론(--filter)을 쓰는 이유: 저장소 전체를 받지 않고 필요한 파일만 그때그때 받기 위해.
"""
import os
import subprocess
from pathlib import Path


class GitError(Exception):
    pass


class GitRepo:
    def __init__(self, path: Path, full_name: str, filter_spec: str):
        self.path = Path(path)
        self.url = f"https://github.com/{full_name}.git"
        self.filter_spec = filter_spec

    def run(self, *args, check=True, timeout=1800):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        p = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True,
                           env=env, timeout=timeout)
        if check and p.returncode != 0:
            raise GitError(f"git {args[0]} 실패: {p.stderr.decode(errors='replace')[-500:]}")
        return p

    def init(self):
        if (self.path / "HEAD").exists():
            return
        self.path.mkdir(parents=True, exist_ok=True)
        self.run("init", "--bare", "--quiet")
        self.run("remote", "add", "origin", self.url)
        self.run("config", "remote.origin.promisor", "true")
        self.run("config", "remote.origin.partialclonefilter", self.filter_spec)

    def has_ref(self, ref: str) -> bool:
        return self.run("rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0

    def fetch(self, commits=(), tags=()):
        """아직 없는 것만 받는다."""
        self.init()
        specs = [f"+{c}:refs/pinned/{c}" for c in commits if not self.has_ref(f"refs/pinned/{c}")]
        specs += [f"+refs/tags/{t}:refs/tags/{t}" for t in tags if not self.has_ref(f"refs/tags/{t}")]
        if specs:
            self.run("fetch", "--quiet", "--no-tags", f"--filter={self.filter_spec}", "origin", *specs)

    def list_tree(self, rev: str, directory: str):
        """directory 바로 아래의 [(type, blob_sha, path)]."""
        out = self.run("ls-tree", "-z", rev, "--", directory.rstrip("/") + "/").stdout.decode()
        items = []
        for row in filter(None, out.split("\0")):
            info, path = row.split("\t", 1)
            _, kind, sha = info.split()
            items.append((kind, sha, path))
        return items

    def blob_sha(self, rev: str, path: str):
        out = self.run("ls-tree", rev, "--", path).stdout.decode().split()
        return out[2] if len(out) >= 3 and out[1] == "blob" else None

    def read_blob(self, rev: str, path: str) -> bytes:
        return self.run("cat-file", "blob", f"{rev}:{path}").stdout

    def commit_of(self, ref: str) -> str:
        return self.run("rev-parse", f"{ref}^{{commit}}").stdout.decode().strip()

    def tag_date(self, tag: str):
        out = self.run("for-each-ref", "--format=%(taggerdate:iso-strict)",
                       f"refs/tags/{tag}").stdout.decode().strip()
        return out or None

    def path_history(self, rev: str, path: str):
        """(이 경로가 처음 나타난 commit 시각, 마지막으로 바뀐 commit 시각).

        이름 변경은 따라가지 않는다: 옮겨진 파일은 '처음 시각'이 옮긴 시각이 된다.
        """
        out = self.run("log", "--no-renames", "--format=%cI", rev, "--", path).stdout.decode().split()
        return (out[-1], out[0]) if out else (None, None)

    def is_ancestor(self, commit: str, ref: str) -> bool:
        p = self.run("merge-base", "--is-ancestor", commit, ref, check=False)
        if p.returncode in (0, 1):
            return p.returncode == 0
        raise GitError(p.stderr.decode(errors="replace")[-300:])
