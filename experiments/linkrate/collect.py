"""S3(이슈, 검색)와 S4(PR 정보, 바뀐 파일).

candidates.json은 저장한 원본에서 다시 만드는 파생물이라 갱신한다. 원본 응답은 고치지 않는다.
진행 중에는 받은 수와 남은 수만 출력한다. 통과 수나 비율은 출력하지 않는다(검토 전에 보지 않기 위해).
"""
from __future__ import annotations

import http.client
import json

from src.ingestion.github_api import API_ROOT, ApiError
from src.ingestion.store import RawStore

from .api import Fetcher, write_json
from .candidates import auto_check, info_reasons, merge
from .config import BATCH_SIZE, BULK_LIMIT, ENH_REPO, KK_REPO, Stop
from .details import Details


def issue_body(fetcher: Fetcher, number: int):
    """(본문, 확인 여부). E1이 이미 받은 이슈는 읽기만 하고 다시 요청하지 않는다."""
    e1 = RawStore(fetcher.paths.e1_raw)
    rel = f"api/enhancements/issues/{number}/issue.p1.json"
    if e1.has(rel):
        return json.loads(e1.read(rel)).get("body") or "", True
    data = fetcher.pages(f"issue:{number}", f"api/issues/{number}",
                         f"{API_ROOT}repos/{ENH_REPO}/issues/{number}")
    if data is None:
        return None, False
    return data[0].get("body") or "", True


def collect_sources(fetcher: Fetcher, all_numbers: list, keps: dict, changelog_hits: dict,
                    bare_numbers: dict, details: Details) -> dict:
    """KEP마다 후보 목록을 만든다. 분모 밖의 KEP는 이슈만 받는다(기존 37/62 값과 비교용)."""
    bodies = {}
    for i, number in enumerate(all_numbers, 1):
        bodies[number] = issue_body(fetcher, number)
        print(f"[이슈] {i}/{len(all_numbers)}, 누적 호출 {fetcher.budget.used}", flush=True)

    result = {}
    for i, number in enumerate(sorted(keps), 1):
        items, incomplete = [], [] if bodies[number][1] else ["A"]
        for q, template in enumerate(details.search_queries, 1):
            found = fetcher.search(f"search:{number}:{q}", f"api/search/{number}.q{q}",
                                   template.format(n=number))
            if found is None:
                incomplete.append(f"B{q}")
            else:
                items += found
        result[str(number)] = {"incomplete_sources": incomplete,
                               "changelog_number_only": bare_numbers.get(number, []),
                               "candidates": merge(number, bodies[number][0], items,
                                                   changelog_hits.get(number, {}))}
        print(f"[검색] {i}/{len(keps)}, 누적 호출 {fetcher.budget.used}", flush=True)
    others = {str(n): bool(bodies[n][0]) and bool(merge(n, bodies[n][0], [], {}))
              for n in all_numbers if n not in keps}
    write_json(fetcher.paths.raw / "candidates.json", {"keps": result, "issue_link_other_keps": others})
    return result


def pull(fetcher: Fetcher, number: int, details: Details) -> dict:
    """PR 하나의 상태. 여러 KEP에 나와도 저장한 원본을 다시 쓰므로 한 번만 요청한다."""
    key = f"pull:{number}"
    if fetcher.skip(key):
        return {"state": "failed"}
    base = f"{API_ROOT}repos/{KK_REPO}/pulls/{number}"
    # 이슈로 확인해 둔 번호는 PR 주소를 다시 부르지 않는다 (404라 저장한 응답이 없다)
    if fetcher.store.has(f"api/pulls/{number}/issue.p1.json") and _is_issue(fetcher, number):
        return {"state": "not_pr"}
    try:
        pr, _ = fetcher.page(f"api/pulls/{number}/pull.p1.json", base)
    except ApiError as e:
        if e.status == 404 and _is_issue(fetcher, number):
            fetcher.clear(key)
            return {"state": "not_pr"}
        fetcher.handle(key, e)
        return {"state": "failed"}
    except http.client.HTTPException as e:
        fetcher.handle(key, e)
        return {"state": "failed"}
    files = None
    if not info_reasons(pr):
        pages = fetcher.pages(key, f"api/pulls/{number}/files", f"{base}/files?per_page=100")
        if pages is None:
            return {"state": "failed"}
        files = [f for page in pages for f in page]
    fetcher.clear(key)
    status, reasons = auto_check(pr, files, details)
    state = "failed" if status == "확인 못 함" else "pass" if status == "통과" else "excluded"
    # "pr"는 후보의 번호라서 PR 정보는 다른 이름으로 담는다
    return {"state": state, "reasons": reasons, "pr_info": pr, "files": files}


def _is_issue(fetcher: Fetcher, number: int) -> bool:
    """404인 번호가 PR이 아니라 이슈인지. 확인되면 후보에서 뺀다 (계획 3절)."""
    try:
        data, _ = fetcher.page(f"api/pulls/{number}/issue.p1.json",
                               f"{API_ROOT}repos/{KK_REPO}/issues/{number}")
    except (ApiError, http.client.HTTPException):
        return False
    return "pull_request" not in data


def fetched(fetcher: Fetcher, number: int) -> bool:
    """이 PR에 더 보낼 요청이 없는지."""
    if f"pull:{number}" in fetcher.failures:
        return not fetcher.retry_failed
    folder = f"api/pulls/{number}"
    if fetcher.store.has(f"{folder}/issue.p1.json"):
        return True
    if not fetcher.store.has(f"{folder}/pull.p1.json"):
        return False
    if info_reasons(json.loads(fetcher.store.read(f"{folder}/pull.p1.json"))):
        return True
    page = 1
    while fetcher.store.has(f"{folder}/files.p{page}.json"):
        if not fetcher.store.meta(f"{folder}/files.p{page}.json")["next_url"]:
            return True
        page += 1
    return False


def plan_pulls(fetcher: Fetcher, keps: dict, exported=frozenset(), only=None,
               approve_over_limit=False) -> list:
    """이번에 받을 PR 번호. 전부 받아 누적 900회를 넘으면 KEP마다 3개씩 나눈다.

    묶음은 '검토표에 아직 없는 후보의 앞 3개'로 정한다. '아직 받지 않은 것의 앞 3개'로 정하면
    중간에 끊긴 뒤 다시 실행할 때 다음 묶음까지 앞당겨 받는다.
    """
    selected = {n: k["candidates"] for n, k in keps.items() if only is None or int(n) in only}
    everything = sorted({c["pr"] for rows in selected.values() for c in rows if not fetched(fetcher, c["pr"])})
    projected = fetcher.budget.used + 2 * len(everything)  # PR 정보 1번 + 파일 목록 1번
    if projected <= BULK_LIMIT:
        return everything
    if projected > fetcher.budget.limit and not approve_over_limit:
        raise Stop(f"후보를 모두 받으면 약 {projected}회로 상한 {fetcher.budget.limit}회를 넘음. 보고하고 승인을 기다린다")
    batch = set()
    for n, rows in selected.items():
        waiting = [c["pr"] for c in rows
                   if (n, f"https://github.com/{KK_REPO}/pull/{c['pr']}") not in exported
                   # 조회 실패나 PR이 아닌 번호가 자리를 차지하면 다음 후보로 넘어가지 못한다
                   and not _dead(fetcher, c["pr"])]
        batch.update(pr for pr in waiting[:BATCH_SIZE] if not fetched(fetcher, pr))
    return sorted(batch)


def _dead(fetcher: Fetcher, number: int) -> bool:
    """받았지만 검토표에 올릴 수 없는 번호."""
    if f"pull:{number}" in fetcher.failures:
        return not fetcher.retry_failed
    return (fetcher.store.has(f"api/pulls/{number}/issue.p1.json")
            and not fetcher.store.has(f"api/pulls/{number}/pull.p1.json"))


def collect_pulls(fetcher: Fetcher, numbers: list, details: Details) -> None:
    for i, number in enumerate(numbers, 1):
        pull(fetcher, number, details)
        print(f"[PR] {i}/{len(numbers)}, 누적 호출 {fetcher.budget.used}", flush=True)


def states(fetcher: Fetcher, keps: dict, details: Details) -> dict:
    """요청 없이 저장한 것만으로 후보마다의 상태를 채운다. 아직 받지 않은 것은 pending."""
    result, cache = {}, {}
    for n, kep in keps.items():
        rows = []
        for c in kep["candidates"]:
            number = c["pr"]
            if number not in cache:
                if f"pull:{number}" in fetcher.failures:
                    cache[number] = {"state": "failed"}
                elif fetched(fetcher, number):
                    cache[number] = pull(fetcher, number, details)
                else:
                    cache[number] = {"state": "pending"}
            rows.append({**c, **cache[number]})
        result[n] = {**kep, "candidates": rows}
    return result
