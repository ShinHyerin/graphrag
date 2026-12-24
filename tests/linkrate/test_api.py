"""호출 상한, 재개, 원본 보존, 조회 실패."""
import json
import urllib.error
import urllib.request

import pytest

from experiments.linkrate import collect
from experiments.linkrate.api import USER_AGENT, Budget, BudgetExceeded, _CountingRedirect
from experiments.linkrate.config import Paths, Stop
from experiments.linkrate.details import SYNTHETIC
from src.ingestion.github_api import API_ROOT
from src.ingestion.store import CorruptedRaw

from .fakes import FakeGitHub, Response, changed, fetcher, pr

URL = API_ROOT + "repos/kubernetes/kubernetes/pulls/1"


def test_thousandth_request_is_sent_and_next_is_not(tmp_path):
    paths = Paths(tmp_path)
    paths.state.mkdir(parents=True)
    (paths.state / "budget.json").write_text('{"used": 999}')
    github = FakeGitHub(pulls={1: pr(1), 2: pr(2)})
    f = fetcher(tmp_path, github)
    f.core.get(URL)
    with pytest.raises(BudgetExceeded):
        f.core.get(URL[:-1] + "2")
    assert len(github.sent) == 1 and f.budget.used == 1000


def test_retries_count_against_the_limit(tmp_path):
    github = FakeGitHub(pulls={1: pr(1)}, errors={"pulls/1": [500, 502]})
    f = fetcher(tmp_path, github)
    f.page("api/x.json", URL)
    assert len(github.sent) == 3 and f.budget.used == 3


def test_limit_stops_in_the_middle_of_retries(tmp_path):
    github = FakeGitHub(errors={"pulls/1": [500, 500, 500, 500]})
    f = fetcher(tmp_path, github, limit=2)
    with pytest.raises(BudgetExceeded):
        f.pages("k", "api/x", URL)
    assert len(github.sent) == 2


def test_count_survives_restart_and_saved_responses_are_not_requested_again(tmp_path):
    github = FakeGitHub(pulls={1: pr(1)})
    first = fetcher(tmp_path, github)
    first.page("api/x.json", URL)
    first.budget.close()
    second = fetcher(tmp_path, github)
    assert second.budget.used == 1
    data, _ = second.page("api/x.json", URL)
    assert data["number"] == 1 and len(github.sent) == 1 and second.budget.used == 1


@pytest.mark.parametrize("damage", ["delete", "lower"])
def test_budget_is_never_reset(tmp_path, damage):
    f = fetcher(tmp_path, FakeGitHub(pulls={1: pr(1)}))
    f.page("api/x.json", URL)
    f.budget.close()
    budget = Paths(tmp_path).state / "budget.json"
    budget.unlink() if damage == "delete" else budget.write_text('{"used": 0}')
    with pytest.raises(Stop):
        Budget(Paths(tmp_path))


def test_two_runs_cannot_share_the_budget(tmp_path):
    first = Budget(Paths(tmp_path))
    with pytest.raises(Stop):
        Budget(Paths(tmp_path))
    first.close()


def test_saved_response_is_never_overwritten_and_tampering_stops(tmp_path):
    f = fetcher(tmp_path, FakeGitHub(pulls={1: pr(1, title="first")}))
    f.page("api/x.json", URL)
    f.store.save("api/x.json", b'{"title": "second"}', {"next_url": None})
    assert f.page("api/x.json", URL)[0]["title"] == "first"
    (f.paths.raw / "api/x.json").write_bytes(b"{}")
    with pytest.raises(CorruptedRaw):
        f.page("api/x.json", URL)


def test_token_is_not_recorded_and_user_agent_is_generic(tmp_path, capsys):
    github = FakeGitHub(errors={"pulls/1": [422]})
    f = fetcher(tmp_path, github, token="SECRET-TOKEN-VALUE")
    assert f.pages("k", "api/x", URL) is None
    f.pages("ok", "api/y", API_ROOT + "repos/kubernetes/enhancements/issues/1")
    request = github.sent[-1]
    assert request.get_header("Authorization") == "Bearer SECRET-TOKEN-VALUE"
    assert request.get_header("User-agent") == USER_AGENT
    written = "".join(p.read_text(errors="replace") for p in tmp_path.rglob("*") if p.is_file())
    assert "SECRET-TOKEN-VALUE" not in written
    assert "SECRET-TOKEN-VALUE" not in capsys.readouterr().out + json.dumps(f.failures)


def test_401_stops_and_third_plain_403_stops(tmp_path):
    f = fetcher(tmp_path / "a", FakeGitHub(errors={"pulls/1": [401]}))
    with pytest.raises(Stop):
        f.pages("k", "api/x", URL)
    f = fetcher(tmp_path / "b", FakeGitHub(errors={"pulls/1": [403, 403, 403]}))
    assert f.pages("k1", "api/a", URL) is None and f.pages("k2", "api/b", URL) is None
    with pytest.raises(Stop):
        f.pages("k3", "api/c", URL)


def test_server_error_becomes_lookup_failure_and_only_retry_option_asks_again(tmp_path):
    github = FakeGitHub(pulls={1: pr(1)}, errors={"pulls/1": [500] * 4})
    f = fetcher(tmp_path, github)
    assert collect.pull(f, 1, SYNTHETIC)["state"] == "failed" and len(github.sent) == 4
    assert collect.pull(f, 1, SYNTHETIC)["state"] == "failed" and len(github.sent) == 4
    f.budget.close()
    github.files = {1: changed("pkg/a.go")}
    again = fetcher(tmp_path, github, retry_failed=True)
    assert collect.pull(again, 1, SYNTHETIC)["state"] == "pass"
    assert again.failures == {} and again.budget.used == 6


def test_404_that_is_an_issue_leaves_the_candidates(tmp_path):
    github = FakeGitHub(issues={7: ""})
    f = fetcher(tmp_path, github)
    assert collect.pull(f, 7, SYNTHETIC)["state"] == "not_pr"
    sent = len(github.sent)
    assert collect.fetched(f, 7) and collect.pull(f, 7, SYNTHETIC)["state"] == "not_pr"
    assert len(github.sent) == sent
    assert collect.pull(f, 8, SYNTHETIC)["state"] == "failed"


class Pages:
    """검색 응답을 지정한 순서대로 돌려준다."""

    def __init__(self, *pages):
        self.pages, self.sent = list(pages), []

    def __call__(self, req, timeout=60):
        self.sent.append(req.full_url)
        data, headers = self.pages.pop(0)
        if isinstance(data, int):
            raise urllib.error.HTTPError(req.full_url, data, "fake", {}, None)
        return Response(json.dumps(data).encode(), headers)


def result(items, incomplete=False, total=None):
    return {"items": items, "incomplete_results": incomplete, "total_count": total or len(items)}


def test_incomplete_search_is_asked_again_and_both_responses_are_kept(tmp_path):
    send = Pages((result([], True), {}), (result([{"number": 1}]), {}))
    f = fetcher(tmp_path, send)
    assert f.search("s", "api/search/1.q1", "q") == [{"number": 1}]
    assert sorted(p.name for p in (f.paths.raw / "api/search").iterdir()) == ["1.q1.try1.p1.json",
                                                                             "1.q1.try2.p1.json"]
    assert f.search("s", "api/search/1.q1", "q") == [{"number": 1}] and len(send.sent) == 2


def test_three_incomplete_searches_fail_and_retry_uses_new_files(tmp_path):
    send = Pages(*[(result([], True), {})] * 3, (result([{"number": 2}]), {}))
    f = fetcher(tmp_path, send)
    assert f.search("s", "api/search/1.q1", "q") is None and len(send.sent) == 3
    assert f.search("s", "api/search/1.q1", "q") is None and len(send.sent) == 3
    f.retry_failed = True
    assert f.search("s", "api/search/1.q1", "q") == [{"number": 2}]
    f.retry_failed = False
    assert f.search("s", "api/search/1.q1", "q") == [{"number": 2}] and len(send.sent) == 4


def test_search_pages_are_joined_and_over_1000_results_fail(tmp_path):
    link = {"Link": f'<{API_ROOT}search/issues?page=2>; rel="next"'}
    send = Pages((result([{"number": 1}], total=2), link), (result([{"number": 2}], total=2), {}),
                 (result([], total=1001), {}))
    f = fetcher(tmp_path, send)
    assert [i["number"] for i in f.search("a", "api/search/1.q1", "q")] == [1, 2]
    assert f.search("b", "api/search/1.q2", "q") is None
    assert f.failures["b"]["status"] == "too_many_results" and f.budget.used == 3


def test_same_pr_in_two_keps_is_requested_once(tmp_path):
    github = FakeGitHub(pulls={1: pr(1)}, files={1: changed("pkg/a.go")})
    f = fetcher(tmp_path, github)
    candidate = {"pr": 1, "paths": "A", "evidence": []}
    keps = {n: {"incomplete_sources": [], "candidates": [candidate]} for n in ("9001", "9002")}
    assert collect.plan_pulls(f, keps) == [1]
    collect.collect_pulls(f, [1], SYNTHETIC)
    states = collect.states(f, keps, SYNTHETIC)
    assert [states[n]["candidates"][0]["state"] for n in keps] == ["pass", "pass"]
    assert len(github.sent) == 2


def test_batches_of_three_and_stop_before_exceeding_the_limit(tmp_path):
    paths = Paths(tmp_path)
    paths.state.mkdir(parents=True)
    f = fetcher(tmp_path, FakeGitHub())
    keps = {"9001": {"candidates": [{"pr": n} for n in range(1, 8)]}}
    f.budget.used = 890
    assert collect.plan_pulls(f, keps) == [1, 2, 3]   # 890 + 14 > 900
    f.budget.used = 995
    with pytest.raises(Stop):
        collect.plan_pulls(f, keps)                    # 995 + 14 > 1000
    assert collect.plan_pulls(f, keps, approve_over_limit=True) == [1, 2, 3]


def test_resuming_a_batch_does_not_pull_the_next_one_forward(tmp_path):
    github = FakeGitHub(pulls={n: pr(n) for n in range(1, 8)},
                        files={n: changed("pkg/a.go") for n in range(1, 8)})
    f = fetcher(tmp_path, github)
    f.budget.used = 890
    keps = {"9001": {"candidates": [{"pr": n} for n in range(1, 8)]}}
    collect.collect_pulls(f, [1], SYNTHETIC)                      # 묶음 중간에 끊김
    assert collect.plan_pulls(f, keps) == [2, 3]
    collect.collect_pulls(f, [2, 3], SYNTHETIC)
    assert collect.plan_pulls(f, keps) == []
    exported = {("9001", f"https://github.com/kubernetes/kubernetes/pull/{n}") for n in (1, 2, 3)}
    assert collect.plan_pulls(f, keps, exported=exported) == [4, 5, 6]


def test_a_redirect_is_counted_as_a_request(tmp_path):
    budget = Budget(Paths(tmp_path), limit=1)
    handler = _CountingRedirect(budget)
    request = urllib.request.Request(URL)
    assert handler.redirect_request(request, None, 301, "moved", {}, URL + "0").full_url == URL + "0"
    with pytest.raises(BudgetExceeded):
        handler.redirect_request(request, None, 301, "moved", {}, URL + "1")
    with pytest.raises(Stop):
        handler.redirect_request(request, None, 301, "moved", {}, "https://example.invalid/")


def test_unmerged_pr_does_not_spend_a_call_on_files(tmp_path):
    github = FakeGitHub(pulls={1: pr(1, merged=None)})
    f = fetcher(tmp_path, github)
    assert collect.pull(f, 1, SYNTHETIC)["state"] == "excluded"
    assert len(github.sent) == 1 and collect.fetched(f, 1)
