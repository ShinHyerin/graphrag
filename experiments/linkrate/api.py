"""호출 상한, 원본 저장, 조회 실패 기록.

GitHubClient는 안에서 재시도하므로 get() 횟수를 세면 상한을 넘긴다.
그래서 실제로 보내기 직전인 opener에서 센다.
"""
from __future__ import annotations

import fcntl
import http.client
import json
import os
import time
import urllib.parse
import urllib.request

from src.ingestion.github_api import API_ROOT, ApiError, GitHubClient, next_link
from src.ingestion.store import RawStore, now_iso

from .config import CALL_LIMIT, Paths, Stop

# 기존 클라이언트의 User-Agent에는 프로젝트 이름이 있어 일반적인 이름으로 바꿔 보낸다
USER_AGENT = "python-urllib-client"


class BudgetExceeded(Stop):
    pass


def write_json(path, data) -> None:
    """상태 파일용. 중간에 끊겨도 반쪽 파일이 남지 않게 바꿔치기한다. 원본 응답에는 쓰지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


class Budget:
    """누적 호출 수. 다시 실행해도 0부터 세지 않는다."""

    def __init__(self, paths: Paths, limit: int = CALL_LIMIT):
        self.limit = limit
        self.path = paths.state / "budget.json"
        self.attempts = paths.state / "attempts.jsonl"
        paths.state.mkdir(parents=True, exist_ok=True)
        # 두 프로세스가 동시에 돌면 각자 센 값으로 덮어써 상한을 넘을 수 있다
        self._lock = (paths.state / "lock").open("w")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lock.close()
            raise Stop("다른 실행이 진행 중") from None
        logged = 0
        if self.attempts.exists():
            logged = sum(1 for line in self.attempts.read_text(encoding="utf-8").splitlines() if line)
        if self.path.exists():
            self.used = json.loads(self.path.read_text(encoding="utf-8"))["used"]
        elif logged or (paths.state / "requests.jsonl").exists() or (paths.raw / "api").exists():
            self.close()
            raise Stop("호출 기록은 있는데 budget.json이 없음. 횟수를 0으로 되돌리지 않는다")
        else:
            self.used = 0
        if logged > self.used:
            self.close()
            raise Stop(f"budget.json({self.used})이 호출 기록({logged})보다 작음")

    def spend(self, url: str) -> None:
        if self.used >= self.limit:
            raise BudgetExceeded(f"API 누적 {self.limit}회에 닿음. 보내지 않고 멈춘다")
        self.used += 1
        # 보내기 전에 남긴다. 보낸 뒤 끊기면 덜 세는 것보다 더 세는 쪽이 안전하다
        write_json(self.path, {"used": self.used, "limit": self.limit})
        with self.attempts.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"n": self.used, "ts": now_iso(), "url": url}) + "\n")

    def close(self) -> None:
        self._lock.close()


class _CountingRedirect(urllib.request.HTTPRedirectHandler):
    """urllib이 안에서 따라가는 리다이렉트도 요청 한 번이다."""

    def __init__(self, budget):
        self.budget = budget

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(API_ROOT):
            raise Stop("GitHub API 밖으로 리다이렉트됨")
        self.budget.spend(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class CountingOpener:
    def __init__(self, budget: Budget, min_interval: float, send=None, sleep=time.sleep, clock=time.monotonic):
        self.budget = budget
        self.min_interval = min_interval
        self.send = send or urllib.request.build_opener(_CountingRedirect(budget)).open
        self.sleep = sleep
        self.clock = clock
        self._last = None

    def __call__(self, req, timeout=60):
        if self._last is not None:
            gap = self.min_interval - (self.clock() - self._last)
            if gap > 0:
                self.sleep(gap)
        self.budget.spend(req.full_url)
        req.add_header("User-Agent", USER_AGENT)
        self._last = self.clock()
        return self.send(req, timeout=timeout)


class Fetcher:
    """받은 응답을 그대로 저장하고, 이미 있는 것은 다시 요청하지 않는다."""

    def __init__(self, paths: Paths, budget: Budget, token=None, send=None, sleep=time.sleep,
                 retry_failed=False):
        self.paths = paths
        self.budget = budget
        self.store = RawStore(paths.raw)
        self.retry_failed = retry_failed
        log = paths.state / "requests.jsonl"
        # 검색 한도는 일반 한도와 따로라 클라이언트를 나눈다 (남은 횟수 추적이 섞이지 않게)
        self.core = GitHubClient(log, token=token, sleep=sleep,
                                 opener=CountingOpener(budget, 0.8, send=send, sleep=sleep))
        self.search_client = GitHubClient(log, token=token, sleep=sleep,
                                          opener=CountingOpener(budget, 2.0, send=send, sleep=sleep))
        self.failures_path = paths.state / "failures.json"
        self.failures = (json.loads(self.failures_path.read_text(encoding="utf-8"))
                         if self.failures_path.exists() else {})
        self._forbidden = 0

    # ---- 실패 기록 ----
    def fail(self, key: str, **info) -> None:
        self.failures[key] = {**info, "ts": now_iso()}
        write_json(self.failures_path, self.failures)

    def clear(self, key: str) -> None:
        if self.failures.pop(key, None) is not None:
            write_json(self.failures_path, self.failures)

    def skip(self, key: str) -> bool:
        return key in self.failures and not self.retry_failed

    # ---- 응답 ----
    def page(self, rel: str, url: str, client=None):
        """(JSON, 다음 주소). 저장한 파일에서 읽어 돌려주므로 처음과 재실행의 값이 같다."""
        if not self.store.has(rel):
            headers, body = (client or self.core).get(url)
            json.loads(body)  # 깨진 응답은 원본으로 저장하지 않는다
            self.store.save(rel, body, {"request_url": url, "status": 200,
                                        "next_url": next_link(headers.get("link"))})
            self._forbidden = 0
        return json.loads(self.store.read(rel)), self.store.meta(rel)["next_url"]

    def handle(self, key: str, error: Exception) -> None:
        """조회 실패를 적는다. 계속하면 안 되는 상태는 Stop."""
        status = getattr(error, "status", type(error).__name__)
        self.fail(key, status=status, url=getattr(error, "url", None))
        if status == 401:
            raise Stop("401: 인증 실패")
        self._forbidden = self._forbidden + 1 if status == 403 else 0
        if self._forbidden >= 3:
            raise Stop("한도가 아닌 403이 3번 이어짐")

    def pages(self, key: str, stem: str, url: str):
        """모든 페이지의 JSON 목록. 실패하면 None (받은 페이지는 남고 다음에 이어 받는다)."""
        if self.skip(key):
            return None
        result, number = [], 1
        try:
            while url:
                data, url = self.page(f"{stem}.p{number}.json", url)
                result.append(data)
                number += 1
        except (ApiError, http.client.HTTPException) as e:
            self.handle(key, e)
            return None
        self.clear(key)
        return result

    def search(self, key: str, stem: str, query: str):
        """검색 결과 항목. 결과가 불완전하면 새 파일 이름으로 다시 받는다 (먼저 받은 것은 남긴다)."""
        if self.skip(key):
            return None
        first = API_ROOT + "search/issues?" + urllib.parse.urlencode({"q": query, "per_page": 100})
        folder = self.paths.raw / stem.rsplit("/", 1)[0]
        name = stem.rsplit("/", 1)[1]
        saved = [int(p.name[len(name) + 4:].split(".")[0]) for p in folder.glob(f"{name}.try*.json")]
        tries = max(saved, default=0)
        limit = max(tries + (3 if key in self.failures else 0), 3)
        try:
            for attempt in range(1, limit + 1):
                url, number, items, complete = first, 1, [], True
                while url:
                    data, url = self.page(f"{stem}.try{attempt}.p{number}.json", url, self.search_client)
                    if data.get("total_count", 0) > 1000:
                        self.fail(key, status="too_many_results", url=first)
                        return None
                    if data.get("incomplete_results"):
                        complete = False
                        break
                    items += data["items"]
                    number += 1
                if complete:
                    self.clear(key)
                    return items
        except (ApiError, http.client.HTTPException) as e:
            self.handle(key, e)
            return None
        self.fail(key, status="incomplete_results", url=first)
        return None
