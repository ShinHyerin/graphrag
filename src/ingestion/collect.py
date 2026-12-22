"""E1 데이터 수집.

실행 (프로젝트 루트에서):
    python -m src.ingestion.collect                 # 없는 것만 받는다
    python -m src.ingestion.collect --retry-failed  # 지난번에 실패한 대상만
    python -m src.ingestion.collect --no-wait       # 호출 한도에 걸리면 기다리지 않고 멈춘다
    python -m src.ingestion.collect --manifest-only # 요청 없이 manifest만 다시 만든다

토큰(선택): 환경 변수 또는 .env의 GITHUB_TOKEN. 값은 어디에도 기록하지 않는다.
"""
import argparse
import json
import os
import sys
import urllib.parse
from pathlib import Path

from dotenv import dotenv_values

from . import parsers, scope
from .git_source import GitError, GitRepo
from .github_api import API_ROOT, ApiError, GitHubClient, RateLimited, next_link
from .store import RawStore, git_blob_sha1, sha256

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "kubernetes"
MANIFEST = ROOT / "data" / "manifests" / "kubernetes_e1.jsonl"
# Kubernetes의 봇 계정 상당수는 API에서 type이 "User"라서 이름으로도 가려야 한다
BOT_LOGINS = {"k8s-ci-robot", "k8s-triage-robot", "fejta-bot", "k8s-release-robot"}


def is_bot(user) -> bool:
    user = user or {}
    return user.get("type") == "Bot" or user.get("login") in BOT_LOGINS


class Collector:
    def __init__(self, raw_root: Path, client, repos, retry_failed=False):
        self.store = RawStore(raw_root)
        self.client = client
        self.repos = repos
        self.state_path = Path(raw_root) / "_state" / "targets.json"
        self.targets = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        self.retry_failed = retry_failed
        self._only = {k for k, t in self.targets.items() if t["status"] == "failed"}

    # ---- 진행 상태 ----
    def _mark(self, key, status, **info):
        self.targets[key] = {"status": status, **info}
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.targets, ensure_ascii=False, indent=1))
        tmp.replace(self.state_path)  # 진행 기록은 원본이 아니라서 갱신한다

    def _skip(self, key):
        return self.retry_failed and key not in self._only

    # ---- git 파일 ----
    def git_file(self, source_id, source_type, repo_key, rev, path, ref_name, tag=None):
        if self._skip(source_id):
            return None
        rel = f"files/{repo_key}/{ref_name}/{path}"
        repo, full = self.repos[repo_key], scope.REPOS[repo_key]["full"]
        try:
            commit = repo.commit_of(f"refs/tags/{tag}") if tag else rev
            if not self.store.has(rel):
                blob = repo.blob_sha(commit, path)
                if blob is None:
                    self._mark(source_id, "missing", reason="해당 ref에 파일 없음",
                               source_type=source_type, repository=full, ref=ref_name, path=path)
                    return None
                data = repo.read_blob(commit, path)
                if git_blob_sha1(data) != blob:
                    raise GitError("받은 내용이 git blob 해시와 다름")
                if tag:
                    # 태그 코드의 사실은 그 릴리스의 시각을 쓴다 (v2 6.4)
                    published, updated, basis = repo.tag_date(tag), None, "tag_date"
                elif repo_key == "kubernetes":
                    # tree:0 클론에서 파일 이력은 비싸서 API로 따로 채운다 (changelog_dates)
                    published, updated, basis = None, None, "unknown"
                else:
                    published, updated = repo.path_history(commit, path)
                    basis = "git_path_history"
                self.store.save(rel, data, {
                    "source_url": f"https://github.com/{full}/blob/{commit}/{urllib.parse.quote(path)}",
                    "commit_sha": commit, "ref": ref_name, "git_blob_sha1": blob,
                    "published_at": published, "updated_at": updated, "time_basis": basis,
                })
            self._mark(source_id, "collected", source_type=source_type, repository=full,
                       rel=rel, repo_key=repo_key)
            return self.store.read(rel)
        except (GitError, OSError) as e:
            self._mark(source_id, "failed", reason=str(e)[:300], source_type=source_type,
                       repository=full, ref=ref_name, path=path)
            return None

    # ---- API ----
    def api_pages(self, key, source_type, rel_stem, url, meta):
        """페이지를 끝까지 받는다. 이미 받은 페이지는 다시 요청하지 않는다."""
        if self._skip(key):
            return
        rels, page = [], 1
        try:
            while url:
                rel = f"api/{rel_stem}.p{page}.json"
                if not self.store.has(rel):
                    headers, body = self.client.get(url)
                    json.loads(body)  # 깨진 응답은 원본으로 저장하지 않는다
                    self.store.save(rel, body, {"request_url": url,
                                                "next_url": next_link(headers.get("link"))})
                rels.append(rel)
                url = self.store.meta(rel)["next_url"]
                page += 1
            self._mark(key, "collected", source_type=source_type, rels=rels, **meta)
        except ApiError as e:
            self._mark(key, "failed", reason=str(e), source_type=source_type, rels=rels, **meta)

    # ---- 단계 ----
    def collect_files(self):
        enh, web, kk = (self.repos[k] for k in ("enhancements", "website", "kubernetes"))
        pins = {k: v["pin"] for k, v in scope.REPOS.items()}
        print("[git] enhancements / website / kubernetes 메타데이터 받는 중", flush=True)
        enh.fetch(commits=[pins["enhancements"]])
        web.fetch(commits=[pins["website"]])
        minor_tags = [f"v1.{m}.0" for m in scope.RELEASE_MINORS]
        kk.fetch(commits=[pins["kubernetes"]],
                 tags=sorted(set(minor_tags + scope.GATE_CODE_TAGS + [scope.PROXY_CODE_TAG])))

        for repo_key, repo_info in scope.REPOS.items():
            self.git_file(f"LICENSE-{repo_key}", "license", repo_key, repo_info["pin"],
                          "LICENSE", repo_info["pin"][:10])

        gates = set()
        pin = pins["enhancements"]
        dirs = [p for kind, _, p in enh.list_tree(pin, "keps/sig-network") if kind == "tree"]
        for n in scope.KEPS:
            found = [d for d in dirs if d.rsplit("/", 1)[1].startswith(f"{n}-")]
            if len(found) != 1:
                self._mark(f"KEP{n}", "missing", reason=f"디렉터리 {len(found)}개", source_type="kep_readme")
                continue
            self.git_file(f"KEP{n}-README", "kep_readme", "enhancements", pin,
                          f"{found[0]}/README.md", pin[:10])
            meta = self.git_file(f"KEP{n}-kep.yaml", "kep_metadata", "enhancements", pin,
                                 f"{found[0]}/kep.yaml", pin[:10])
            if meta:
                gates.update(parsers.kep_gates(meta.decode("utf-8", "replace")))
        print(f"[git] kep.yaml에 적힌 게이트 {len(gates)}개", flush=True)

        for gate in sorted(gates):
            self.git_file(f"GATE-{gate}", "gate_doc", "website", pins["website"],
                          f"{scope.GATE_DOC_DIR}/{gate}.md", pins["website"][:10])

        for v in scope.CHANGELOG_VERSIONS:
            self.git_file(f"CL-{v}", "changelog", "kubernetes", pins["kubernetes"],
                          f"CHANGELOG/CHANGELOG-{v}.md", pins["kubernetes"][:10])

        for tag in scope.GATE_CODE_TAGS:
            for path in scope.GATE_CODE_PATHS:
                self.git_file(f"CODE-{tag}-{Path(path).name}", "gate_code", "kubernetes",
                              None, path, tag, tag=tag)
        for path in scope.PROXY_CODE_PATHS:
            self.git_file(f"CODE-{scope.PROXY_CODE_TAG}-{Path(path).name}", "proxy_code",
                          "kubernetes", None, path, scope.PROXY_CODE_TAG, tag=scope.PROXY_CODE_TAG)

    def collect_api(self):
        kk, enh = "kubernetes/kubernetes", "kubernetes/enhancements"
        for n in scope.KEPS:
            base = f"{API_ROOT}repos/{enh}/issues/{n}"
            meta = {"repository": enh, "number": n}
            self.api_pages(f"I{n}", "issue", f"enhancements/issues/{n}/issue", base, meta)
            self.api_pages(f"I{n}-comments", "issue_comment", f"enhancements/issues/{n}/comments",
                           f"{base}/comments?per_page=100", meta)
        for n in scope.PRS:
            meta = {"repository": kk, "number": n}
            stem = f"kubernetes/pulls/{n}"
            self.api_pages(f"PR{n}", "pull_request", f"{stem}/pull",
                           f"{API_ROOT}repos/{kk}/pulls/{n}", meta)
            self.api_pages(f"PR{n}-comments", "pr_comment", f"{stem}/comments",
                           f"{API_ROOT}repos/{kk}/issues/{n}/comments?per_page=100", meta)
            self.api_pages(f"PR{n}-reviews", "pr_review", f"{stem}/reviews",
                           f"{API_ROOT}repos/{kk}/pulls/{n}/reviews?per_page=100", meta)
            self.api_pages(f"PR{n}-review_comments", "pr_review_comment", f"{stem}/review_comments",
                           f"{API_ROOT}repos/{kk}/pulls/{n}/comments?per_page=100", meta)

    def changelog_dates(self):
        """CHANGELOG 파일의 마지막 변경 시각. 파일이 처음 공개된 시각은 확인하지 않아 null로 둔다."""
        kk = scope.REPOS["kubernetes"]
        for v in scope.CHANGELOG_VERSIONS:
            query = urllib.parse.urlencode({"path": f"CHANGELOG/CHANGELOG-{v}.md",
                                            "sha": kk["pin"], "per_page": 1})
            # per_page=1이라 next 링크는 지난 commit들이다. 따라가지 않도록 직접 저장한다
            key, rel = f"CL-{v}-lastcommit", f"api/kubernetes/commits/CHANGELOG-{v}.json"
            if self._skip(key):
                continue
            url = f"{API_ROOT}repos/{kk['full']}/commits?{query}"
            try:
                if not self.store.has(rel):
                    _, body = self.client.get(url)
                    self.store.save(rel, body, {"request_url": url, "next_url": None})
                self._mark(key, "collected", source_type="commit_info", rels=[rel],
                           repository=kk["full"])
            except ApiError as e:
                self._mark(key, "failed", reason=str(e), source_type="commit_info", rels=[],
                           repository=kk["full"])


# ---- manifest ----
def _record(**kw):
    base = dict.fromkeys(["source_id", "source_type", "repository", "source_url", "commit_sha",
                          "ref", "published_at", "updated_at", "collected_at", "content_hash",
                          "license", "collection_status"])
    base.update(kw)
    return base


def _license_of(store, targets):
    """LICENSE 원문 첫 부분으로 판별한다. 확인되지 않으면 null."""
    result = {}
    for repo_key, info in scope.REPOS.items():
        t = targets.get(f"LICENSE-{repo_key}")
        if not t or t["status"] != "collected":
            continue
        head = store.read(t["rel"])[:600].decode("utf-8", "replace")
        if "Apache License" in head:
            result[info["full"]] = "Apache-2.0"
        elif "Attribution 4.0 International" in head:
            result[info["full"]] = "CC-BY-4.0"
    return result


def build_manifest(store: RawStore, targets: dict):
    """본문과 계정 이름은 넣지 않는다: manifest는 git에 올라가고 댓글 재배포 조건은 미확인이다."""
    licenses = _license_of(store, targets)
    changelog_updated = {}
    for key, t in targets.items():
        if t.get("source_type") == "commit_info" and t["status"] == "collected":
            commits = json.loads(store.read(t["rels"][0]))
            if commits:
                changelog_updated[key.removesuffix("-lastcommit")] = commits[0]["commit"]["committer"]["date"]

    records = []
    for key, t in sorted(targets.items()):
        kind = t.get("source_type")
        if kind == "commit_info":
            continue
        repo = t.get("repository")
        common = {"source_type": kind, "repository": repo}
        if "rels" not in t:  # git 파일
            if t["status"] != "collected":
                records.append(_record(source_id=key, ref=t.get("ref"),
                                       collection_status=t["status"], reason=t.get("reason"), **common))
                continue
            m = store.meta(t["rel"])
            updated, basis = m["updated_at"], m["time_basis"]
            if key in changelog_updated:
                updated, basis = changelog_updated[key], "api_last_commit"
            records.append(_record(
                source_id=key, source_url=m["source_url"], commit_sha=m["commit_sha"], ref=m["ref"],
                published_at=m["published_at"], updated_at=updated, collected_at=m["collected_at"],
                content_hash=m["sha256"], license=licenses.get(repo), collection_status="collected",
                time_basis=basis, raw_path=t["rel"], bytes=m["bytes"], **common))
            continue

        if t["status"] != "collected":
            records.append(_record(source_id=key, collection_status=t["status"],
                                   reason=t.get("reason"), **common))
        for rel in t["rels"]:
            m = store.meta(rel)
            payload = json.loads(store.read(rel))
            for item in payload if isinstance(payload, list) else [payload]:
                body = item.get("body")
                if kind == "issue":
                    sid = f"I{t['number']}"
                elif kind == "pull_request":
                    sid = f"PR{t['number']}"
                else:
                    tag = {"issue_comment": f"I{t['number']}-C", "pr_comment": f"PR{t['number']}-IC",
                           "pr_review": f"PR{t['number']}-R", "pr_review_comment": f"PR{t['number']}-RC"}[kind]
                    sid = f"{tag}{item['id']}"
                extra = {}
                if kind == "pull_request":
                    extra = {"commit_sha": item.get("merge_commit_sha"), "ref": item["base"]["ref"],
                             "merged_at": item.get("merged_at")}
                if kind == "pr_review":
                    extra = {"commit_sha": item.get("commit_id")}
                records.append(_record(
                    source_id=sid, source_url=item.get("html_url"),
                    published_at=item.get("created_at") or item.get("submitted_at"),
                    updated_at=item.get("updated_at"), collected_at=m["collected_at"],
                    content_hash=sha256(body.encode()) if body else None,
                    collection_status="collected", raw_path=rel, raw_sha256=m["sha256"],
                    body_chars=len(body or ""),
                    author_is_bot=is_bot(item.get("user")),
                    **common, **extra))
    return records


def write_manifest(records, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    tmp.replace(path)  # manifest는 원본에서 다시 만드는 파생물이다


def make_repos(raw_root: Path):
    git_root = Path(raw_root) / "_git"
    # kubernetes는 커서 tree까지 늦게 받는다. 나머지는 파일 이력(시각)을 봐야 해서 tree를 받는다
    return {key: GitRepo(git_root / f"{key}.git", info["full"],
                         "tree:0" if key == "kubernetes" else "blob:none")
            for key, info in scope.REPOS.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Kubernetes E1 데이터 수집")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--manifest-only", action="store_true")
    args = ap.parse_args(argv)

    # .env 전체를 환경 변수로 올리지 않고 필요한 값 하나만 읽는다
    token = os.getenv("GITHUB_TOKEN") or dotenv_values(ROOT / ".env").get("GITHUB_TOKEN")
    client = GitHubClient(RAW / "_state" / "requests.jsonl", token=token, wait=not args.no_wait)
    collector = Collector(RAW, client, make_repos(RAW), retry_failed=args.retry_failed)

    exit_code = 0
    if not args.manifest_only:
        print(f"[api] 인증: {'토큰 사용' if client.authenticated else '비인증 (시간당 60회)'}", flush=True)
        try:
            collector.collect_files()
            collector.collect_api()
            collector.changelog_dates()
        except RateLimited as e:
            print(f"[api] 한도로 중단 (reset {e.reset_at}). 다시 실행하면 이어서 받습니다.")
            exit_code = 2

    records = build_manifest(collector.store, collector.targets)
    write_manifest(records, MANIFEST)
    failed = [k for k, t in collector.targets.items() if t["status"] == "failed"]
    missing = [k for k, t in collector.targets.items() if t["status"] == "missing"]
    print(f"[완료] manifest {len(records)}건, 실패 {len(failed)}, 없음 {len(missing)}")
    for k in failed + missing:
        print(f"  {k}: {collector.targets[k]['status']} - {collector.targets[k].get('reason')}")
    return exit_code or (1 if failed else 0)


if __name__ == "__main__":
    sys.exit(main())
