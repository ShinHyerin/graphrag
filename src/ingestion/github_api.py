"""GitHub REST API 클라이언트 (표준 라이브러리만 사용).

토큰은 선택이다. 있으면 Authorization 헤더에만 넣고 로그·오류 메시지에는 남기지 않는다.
"""
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from .store import now_iso

API_ROOT = "https://api.github.com/"


class ApiError(Exception):
    def __init__(self, status, url):
        super().__init__(f"HTTP {status}: {url}")
        self.status = status
        self.url = url


class RateLimited(Exception):
    def __init__(self, reset_at):
        super().__init__(f"rate limit, reset at {reset_at}")
        self.reset_at = reset_at


def next_link(link_header: str):
    for part in (link_header or "").split(","):
        if 'rel="next"' in part:
            return part[part.index("<") + 1:part.index(">")]
    return None


class GitHubClient:
    def __init__(self, log_path: Path, token=None, opener=None, sleep=time.sleep,
                 clock=time.time, wait=True, max_retries=3):
        self.log_path = Path(log_path)
        self._token = token or None
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleep
        self.clock = clock
        self.wait = wait
        self.max_retries = max_retries
        self.remaining = None
        self.reset_at = 0

    @property
    def authenticated(self) -> bool:
        return self._token is not None

    def _log(self, url, status):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": now_iso(), "url": url, "status": status,
                                "remaining": self.remaining,
                                "authenticated": self.authenticated}) + "\n")

    def _request(self, url):
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "graphrag-pilot-collector",
        })
        if self._token:
            # unredirected: 다른 호스트로 리다이렉트돼도 토큰이 따라가지 않는다
            req.add_unredirected_header("Authorization", f"Bearer {self._token}")
        return req

    def _track(self, headers):
        if headers.get("x-ratelimit-remaining") is not None:
            self.remaining = int(headers["x-ratelimit-remaining"])
            self.reset_at = int(headers.get("x-ratelimit-reset", 0))

    def _wait_for_reset(self, reset_at):
        if not self.wait:
            raise RateLimited(reset_at)
        seconds = max(reset_at - self.clock(), 0) + 5
        print(f"[api] 호출 한도 소진. {int(seconds)}초 기다린 뒤 이어서 받습니다.", flush=True)
        self.sleep(seconds)
        self.remaining = None

    def get(self, url: str):
        """(headers(dict, 소문자 키), body(bytes))를 돌려준다."""
        if not url.startswith(API_ROOT):
            raise ValueError(f"GitHub API 주소가 아님: {url}")
        failures = 0
        while True:
            # 실패할 것이 분명한 호출은 보내지 않는다
            if self.remaining == 0 and self.clock() < self.reset_at:
                self._wait_for_reset(self.reset_at)
            try:
                with self.opener(self._request(url), timeout=60) as res:
                    headers = {k.lower(): v for k, v in res.headers.items()}
                    body = res.read()
                self._track(headers)
                self._log(url, 200)
                return headers, body
            except urllib.error.HTTPError as e:
                headers = {k.lower(): v for k, v in (e.headers or {}).items()}
                self._track(headers)
                self._log(url, e.code)
                limited = e.code in (403, 429) and (
                    headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers)
                if limited:
                    if "retry-after" in headers:
                        reset = int(self.clock()) + int(headers["retry-after"])
                    else:
                        reset = self.reset_at
                    self._wait_for_reset(reset)
                    continue
                if e.code < 500:
                    raise ApiError(e.code, url) from None
                status = e.code
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                self._log(url, "network_error")
                status = "network_error"
            failures += 1
            if failures > self.max_retries:
                raise ApiError(status, url)
            self.sleep(2 ** failures)
