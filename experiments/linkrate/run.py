"""단계별 실행. 실행 계획 1절의 순서를 따른다.

    python -m experiments.linkrate.run changelog --approved-network   # S2
    python -m experiments.linkrate.run sources   --approved-network   # S3
    python -m experiments.linkrate.run pulls     --approved-network   # S4, S6의 다음 후보
    python -m experiments.linkrate.run review                         # S5
    python -m experiments.linkrate.run compute                        # S6 검사, S7 계산

모든 단계는 확정한 구현 세부(details.confirmed.json)가 있어야 시작한다.
네트워크를 쓰는 단계는 --approved-network를 함께 줘야 한다. 이 표시는 사용자가 접속을 승인한 뒤에만 붙인다.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

from dotenv import dotenv_values

from src.ingestion.git_source import GitError, GitRepo
from src.ingestion.store import CorruptedRaw, RawStore

from . import changelog, collect, metrics, population, review
from .api import Budget, Fetcher, write_json
from .config import ENH_REPO, GA_TAG, Paths, Stop, check_clarification, check_criteria
from .details import load_confirmed, pin

NETWORK = ("changelog", "sources", "pulls")


def _token(paths: Paths):
    # .env 전체를 환경 변수로 올리지 않고 필요한 값 하나만 읽는다
    return os.getenv("GITHUB_TOKEN") or dotenv_values(paths.root / ".env").get("GITHUB_TOKEN")


def _offline(*args, **kwargs):
    raise Stop("이 단계는 네트워크를 쓰지 않는데 받지 않은 응답이 필요함")


def _load(path, what: str):
    if not path.is_file():
        raise Stop(f"{what} 단계를 먼저 실행한다")
    return json.loads(path.read_text(encoding="utf-8"))


def _sources(paths, details, fetcher):
    enhancements = GitRepo(paths.e1_raw / "_git" / "enhancements.git", ENH_REPO, "blob:none")
    numbers, keps = population.load(enhancements)
    population.verify(keps)
    write_json(paths.raw / "population.json", keps)
    gates = {n: k["gates"] for n, k in keps.items()}
    hits, bare = changelog.scan(changelog.read_files(paths), gates, details)
    collect.collect_sources(fetcher, numbers, keps, hits, bare, details)


def _pulls(paths, details, fetcher, approve_over_limit):
    keps = _load(paths.raw / "candidates.json", "sources")["keps"]
    only = None
    if review.sheets(paths.review):
        # S6: 검토를 마쳤는데 V1이 없는 KEP만 다음 후보를 받는다
        verdicts = review.read_verdicts(paths.review)
        done = {kep for (kep, _), row in verdicts.items() if row["verdict"] == "V1"}
        only = {int(n) for n in keps if n not in done}
    numbers = collect.plan_pulls(fetcher, keps, exported=set(review.known_ids(paths.review)), only=only,
                                 approve_over_limit=approve_over_limit)
    print(f"[PR] 이번에 받을 PR {len(numbers)}개, 누적 호출 {fetcher.budget.used}", flush=True)
    collect.collect_pulls(fetcher, numbers, details)


def _review(paths, details, fetcher):
    keps = _load(paths.raw / "candidates.json", "sources")["keps"]
    meta = {int(n): k for n, k in _load(paths.raw / "population.json", "sources").items()}
    states = collect.states(fetcher, keps, details)
    path = review.export_sheet(paths.review, states)
    review.export_cards(paths.review, meta, states, details)
    print(f"[검토] 카드 {len(states)}장, 새 검토표: {path.name if path else '없음'}")


def _compute(paths, details, fetcher, hashes):
    keps = _load(paths.raw / "candidates.json", "sources")["keps"]
    states = collect.states(fetcher, keps, details)
    verdicts = review.read_verdicts(paths.review)
    result = metrics.compute(states, verdicts, {str(n) for n in population.EXPECTED})

    # E1에서 다시 쓴 이슈는 더 이른 시각에 받은 것이라 조회 시각 범위에 함께 넣는다
    e1 = RawStore(paths.e1_raw)
    issues = [f"api/enhancements/issues/{n}/issue.p1.json" for n in keps]
    times = [e1.meta(rel)["collected_at"] for rel in issues if e1.has(rel)]
    log = paths.state / "requests.jsonl"
    if log.exists():
        times += [json.loads(line)["ts"] for line in log.read_text(encoding="utf-8").splitlines() if line]
    result.update(api_calls=fetcher.budget.used, fetched_between=[min(times), max(times)] if times else None,
                  **hashes)

    paths.processed.mkdir(parents=True, exist_ok=True)
    result_path, table = paths.processed / "result.json", paths.processed / "review.csv"
    if result_path.exists() or table.exists():
        raise Stop("이미 계산한 결과가 있음. 덮어쓰지 않는다")
    with result_path.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    # 공개할 수 있는 열만 옮긴다. PR 본문, 사용자 이름, note는 넣지 않는다
    with table.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["kep", "pr", "paths", "verdict", "exclude_reason", "reviewed_on", "ga_condition_removal"])
        for (kep, pr), row in sorted(verdicts.items(), key=lambda kv: (int(kv[0][0]), kv[0][1])):
            if row["verdict"]:
                writer.writerow([kep, pr, row["paths"], row["verdict"], row["exclude_reason"], row["reviewed_on"],
                                 "Y" if row["note"].startswith(GA_TAG) else ""])

    base, strict = result["base"], result["strict_sensitivity"]
    print(f"기본 연결률 {base['rate']} (상한 {base['upper_rate']}), 공식 판정: {result['official_verdict']}")
    print(f"민감도 분석 - 엄격 연결률 {strict['rate']} (상한 {strict['upper_rate']})")
    other = result["alternative_a_sensitivity"]
    print(f"민감도 분석 - A안 병기(표시 {other['tagged_rows']}줄): 기본 {other['base']['rate']}, "
          f"엄격 {other['strict']['rate']}")


def main(argv=None, paths: Paths = None, send=None, sleep=time.sleep) -> int:
    parser = argparse.ArgumentParser(description="KEP→구현 PR 확인률 측정")
    parser.add_argument("stage", choices=["changelog", "sources", "pulls", "review", "compute"])
    parser.add_argument("--approved-network", action="store_true", help="사용자가 접속을 승인한 뒤에만 쓴다")
    parser.add_argument("--retry-failed", action="store_true", help="조회에 실패한 것만 다시 받는다")
    parser.add_argument("--approve-over-limit", action="store_true",
                        help="후보 전체가 상한을 넘을 때 KEP마다 3개씩 받는다 (보고와 승인 뒤)")
    args = parser.parse_args(argv)
    paths = paths or Paths()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"  # E1의 git 사본에 새 파일이 쌓이지 않게

    budget = None
    try:
        network = args.stage in NETWORK
        if network and not args.approved_network:
            raise Stop("네트워크를 쓰는 단계다. 접속 승인을 받은 뒤 --approved-network를 붙인다")
        criteria_hash = check_criteria(paths)
        clarification_hash = check_clarification(paths)
        details = load_confirmed(paths.details)
        hashes = {"criteria_sha256": criteria_hash, "clarification_sha256": clarification_hash,
                  "details_sha256": pin(paths.state, paths.details)}
        if args.stage == "changelog":
            saved = changelog.fetch(paths, changelog.new_repo(paths))
            print(f"[git] 새로 저장한 CHANGELOG {saved}개")
            return 0
        budget = Budget(paths)
        if network:
            print(f"[api] 인증: {'토큰 사용' if _token(paths) else '비인증 (시간당 60회)'}", flush=True)
        fetcher = Fetcher(paths, budget, token=_token(paths) if network else None, send=send, sleep=sleep,
                          retry_failed=args.retry_failed and network)
        if not network:
            # 보내지 않는 요청이 누적 횟수에 잡히지 않도록, 세는 opener까지 통째로 바꾼다
            fetcher.core.opener = fetcher.search_client.opener = _offline
        if args.stage == "sources":
            _sources(paths, details, fetcher)
        elif args.stage == "pulls":
            _pulls(paths, details, fetcher, args.approve_over_limit)
        elif args.stage == "review":
            _review(paths, details, fetcher)
        else:
            _compute(paths, details, fetcher, hashes)
        return 0
    except (Stop, GitError, CorruptedRaw) as e:
        print(f"[멈춤] {e}", file=sys.stderr)
        return 2
    finally:
        if budget:
            budget.close()


if __name__ == "__main__":
    sys.exit(main())
