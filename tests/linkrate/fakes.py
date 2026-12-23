"""지어낸 GitHub 응답. 번호, 이름, 본문은 모두 가짜다."""
import json
import re
import urllib.error
import urllib.parse

from experiments.linkrate.api import Budget, Fetcher
from experiments.linkrate.config import Paths


class Response:
    def __init__(self, body, headers=None):
        self.body, self.headers = body, headers or {}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def pr(number, title="Add example", body="", merged="2099-01-01T00:00:00Z", base="master", changed=None):
    merged = "2025-01-01T00:00:00Z" if merged == "2099-01-01T00:00:00Z" else merged
    data = {"number": number, "title": title, "body": body, "merged_at": merged, "base": {"ref": base}}
    if changed is not None:
        data["changed_files"] = changed
    return data


def changed(*names, patch=""):
    return [{"filename": n, "additions": 3, "deletions": 1, "patch": patch} for n in names]


class FakeGitHub:
    """issues={번호: 본문}, pulls={번호: pr()}, files={번호: changed()}, searches={KEP: [항목]}.

    errors={주소의 일부: [상태 코드, ...]}를 주면 그 순서대로 실패한 뒤 정상 응답한다.
    """

    def __init__(self, issues=None, pulls=None, files=None, searches=None, errors=None):
        self.issues, self.pulls = issues or {}, pulls or {}
        self.files, self.searches = files or {}, searches or {}
        self.errors = errors or {}
        self.sent = []

    def __call__(self, req, timeout=60):
        url = urllib.parse.unquote_plus(req.full_url)
        self.sent.append(req)
        for part, codes in self.errors.items():
            if part in url and codes:
                raise urllib.error.HTTPError(url, codes.pop(0), "fake", {}, None)
        return Response(json.dumps(self.route(url)).encode())

    def route(self, url):
        if "search/issues" in url:
            kep = int(re.search(r'(?:enhancements/issues/|KEP-)(\d+)"', url).group(1))
            items = self.searches.get(kep, [])
            return {"total_count": len(items), "incomplete_results": False, "items": items}
        m = re.search(r"enhancements/issues/(\d+)$", url)
        if m:
            return {"body": self.issues.get(int(m.group(1)), "")}
        m = re.search(r"kubernetes/pulls/(\d+)$", url)
        if m and int(m.group(1)) in self.pulls:
            return self.pulls[int(m.group(1))]
        m = re.search(r"kubernetes/pulls/(\d+)/files", url)
        if m:
            return self.files.get(int(m.group(1)), [])
        m = re.search(r"kubernetes/kubernetes/issues/(\d+)$", url)
        if m and int(m.group(1)) in self.issues:
            return {"number": int(m.group(1))}
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)


def fetcher(root, send, limit=1000, token=None, retry_failed=False):
    paths = Paths(root)
    budget = Budget(paths, limit=limit)
    return Fetcher(paths, budget, token=token, send=send, sleep=lambda s: None, retry_failed=retry_failed)
