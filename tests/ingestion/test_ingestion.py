"""수집 코드 테스트. 네트워크를 쓰지 않고, 실제 댓글 원문을 넣지 않는다.

실행: python -m unittest discover -s tests -t .
"""
import email.message
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from src.ingestion import parsers
from src.ingestion.collect import Collector, build_manifest, is_bot
from src.ingestion.github_api import ApiError, GitHubClient, RateLimited, next_link
from src.ingestion.quality import code_state, doc_stages, doc_state
from src.ingestion.store import CorruptedRaw, RawStore, git_blob_sha1

URL = "https://api.github.com/repos/o/r/issues/1/comments?per_page=100"


def headers(**kw):
    msg = email.message.Message()
    for k, v in kw.items():
        msg[k.replace("_", "-")] = str(v)
    return msg


class FakeResponse(io.BytesIO):
    def __init__(self, body, hdrs=None):
        super().__init__(body)
        self.headers = hdrs or headers()


class FakeOpener:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def http_error(code, **hdrs):
    return urllib.error.HTTPError(URL, code, "err", headers(**hdrs), None)


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def client(self, opener, **kw):
        kw.setdefault("sleep", lambda s: None)
        return GitHubClient(self.tmp / "requests.jsonl", opener=opener, **kw)


class StoreTest(TempDirTest):
    def test_original_is_never_overwritten(self):
        store = RawStore(self.tmp)
        first = store.save("a/x.json", b"one", {})
        second = store.save("a/x.json", b"two", {})
        self.assertEqual(store.read("a/x.json"), b"one")
        self.assertEqual(first["collected_at"], second["collected_at"])

    def test_tampered_original_is_detected(self):
        store = RawStore(self.tmp)
        store.save("x", b"one", {})
        store.body_path("x").write_bytes(b"changed")
        with self.assertRaises(CorruptedRaw):
            store.read("x")

    def test_git_blob_hash_matches_git(self):
        # `echo hello | git hash-object --stdin` 의 값
        self.assertEqual(git_blob_sha1(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")


class ClientTest(TempDirTest):
    def test_token_is_not_logged_and_not_redirected(self):
        opener = FakeOpener(FakeResponse(b"[]"))
        self.client(opener, token="SECRET-TOKEN").get(URL)
        req = opener.requests[0]
        self.assertEqual(req.unredirected_hdrs["Authorization"], "Bearer SECRET-TOKEN")
        self.assertNotIn("Authorization", req.headers)
        self.assertNotIn("SECRET-TOKEN", (self.tmp / "requests.jsonl").read_text())

    def test_other_host_is_rejected(self):
        with self.assertRaises(ValueError):
            self.client(FakeOpener(), token="t").get("https://example.com/x")

    def test_rate_limit_without_wait_stops(self):
        err = http_error(403, x_ratelimit_remaining=0, x_ratelimit_reset=999)
        with self.assertRaises(RateLimited):
            self.client(FakeOpener(err), wait=False).get(URL)

    def test_rate_limit_waits_then_retries(self):
        slept = []
        err = http_error(403, x_ratelimit_remaining=0, x_ratelimit_reset=100)
        opener = FakeOpener(err, FakeResponse(b"[]"))
        self.client(opener, sleep=slept.append, clock=lambda: 90).get(URL)
        self.assertEqual(slept, [15])

    def test_server_error_is_retried_and_404_is_not(self):
        opener = FakeOpener(http_error(502), FakeResponse(b"[]"))
        self.client(opener).get(URL)
        self.assertEqual(len(opener.requests), 2)
        opener = FakeOpener(http_error(404))
        with self.assertRaises(ApiError):
            self.client(opener).get(URL)
        self.assertEqual(len(opener.requests), 1)

    def test_next_link(self):
        link = '<https://api.github.com/x?page=2>; rel="next", <https://api.github.com/x?page=3>; rel="last"'
        self.assertEqual(next_link(link), "https://api.github.com/x?page=2")
        self.assertIsNone(next_link(None))


class CollectorTest(TempDirTest):
    def page(self, ids, next_url=None):
        body = json.dumps([{"id": i, "body": f"text {i}", "user": {"login": "someone", "type": "User"},
                            "html_url": f"https://github.com/o/r/issues/1#issuecomment-{i}",
                            "created_at": "2026-01-01T00:00:00Z"} for i in ids]).encode()
        hdrs = headers(link=f'<{next_url}>; rel="next"') if next_url else headers()
        return FakeResponse(body, hdrs)

    def run_pages(self, opener, **kw):
        c = Collector(self.tmp, self.client(opener), repos={}, **kw)
        c.api_pages("I1-comments", "issue_comment", "o/r/1/comments", URL,
                    {"repository": "o/r", "number": 1})
        return c

    def test_resume_fetches_only_the_failed_page(self):
        second = URL + "&page=2"
        first = self.run_pages(FakeOpener(self.page([1], second), http_error(404)))
        self.assertEqual(first.targets["I1-comments"]["status"], "failed")
        opener = FakeOpener(self.page([2]))
        again = self.run_pages(opener, retry_failed=True)
        self.assertEqual([r.full_url for r in opener.requests], [second])
        self.assertEqual(again.targets["I1-comments"]["status"], "collected")
        self.run_pages(FakeOpener())  # 다 받은 뒤에는 요청이 없어야 한다

    def test_manifest_has_no_body_or_login(self):
        c = self.run_pages(FakeOpener(self.page([7])))
        records = build_manifest(c.store, c.targets)
        self.assertEqual(records[0]["source_id"], "I1-C7")
        self.assertIsNone(records[0]["license"])
        dumped = json.dumps(records)
        self.assertNotIn("text 7", dumped)
        self.assertNotIn("someone", dumped)


class ParserTest(unittest.TestCase):
    def test_bot_accounts_typed_as_user(self):
        self.assertTrue(is_bot({"login": "k8s-ci-robot", "type": "User"}))
        self.assertFalse(is_bot({"login": "someone", "type": "User"}))

    def test_kep_yaml(self):
        text = ("title: t\nstatus: implementable # note\nsee-also:\n  - \"/keps/sig-network/3866-x\"\n"
                "feature-gates:\n  - name: GateA\n    components:\n      - kube-proxy\n"
                "  - name: \"GateB\"\nmetrics:\n  - name: not_a_gate\n")
        self.assertEqual(parsers.kep_gates(text), ["GateA", "GateB"])
        self.assertEqual(parsers.kep_refs(text, "see-also"), [3866])
        self.assertEqual(parsers.yaml_scalar(text, "status"), "implementable")

    def test_links_need_an_explicit_repository(self):
        body = "#10 https://github.com/kubernetes/kubernetes/pull/11 kubernetes/kubernetes#12"
        self.assertEqual(parsers.kk_pr_refs(body), [11, 12])
        self.assertEqual(parsers.kep_mentions("KEP-1880 and kubernetes/enhancements#4004"), [1880, 4004])
        self.assertEqual(parsers.cherry_pick_sources("Cherry pick of #5 on release-1.31.\nfixes #6"), [5])

    def test_changelog_sections(self):
        text = ("# v1.31.1\n- x ([#5](https://github.com/kubernetes/kubernetes/pull/5), [@a])\n"
                "# v1.31.0\n- y ([#6](https://github.com/kubernetes/kubernetes/pull/6))\n")
        self.assertEqual(parsers.changelog_pr_sections(text), {5: ["v1.31.1"], 6: ["v1.31.0"]})

    def test_gate_specs_both_formats(self):
        flat = "var m = map{\n\tGateA: {Default: true, PreRelease: featuregate.Beta},\n}"
        self.assertEqual(parsers.gate_specs(flat, "GateA"),
                         [{"version": None, "default": True, "stage": "Beta", "locked": False}])
        versioned = ('\tGateB: {\n\t\t{Version: version.MustParse("1.31"), Default: false, '
                     'PreRelease: featuregate.Beta},\n\t\t{Version: version.MustParse("1.33"), '
                     'Default: true, PreRelease: featuregate.GA, LockToDefault: true},\n\t},\n')
        specs = parsers.gate_specs(versioned, "GateB")
        self.assertEqual([(s["version"], s["default"], s["locked"]) for s in specs],
                         [("1.31", False, False), ("1.33", True, True)])
        self.assertEqual(parsers.gate_specs(flat, "Gate"), [])


class GateStateTest(unittest.TestCase):
    DOC = ("---\ntitle: G\nstages:\n  - stage: beta\n    defaultValue: true\n    fromVersion: '1.31.0'\n"
           "    toVersion: '1.31.0'\n  - stage: deprecated\n    defaultValue: false\n    fromVersion: \"1.31.1\"\n"
           "  - stage: deprecated\n    defaultValue: true\n    locked: true\n    fromVersion: \"1.33\"\n---\nbody\n")

    def test_patch_releases_are_distinguished(self):
        stages = doc_stages(self.DOC)
        self.assertEqual(doc_state(stages, "v1.31.0"), (True, False))
        self.assertEqual(doc_state(stages, "v1.31.1"), (False, False))
        self.assertEqual(doc_state(stages, "v1.33.0"), (True, True))
        self.assertIsNone(doc_state(stages, "v1.30.0"))

    def test_unindented_stage_list(self):
        doc = "---\nstages:\n- stage: alpha \n  defaultValue: false\n  fromVersion: \"1.33\"\nremoved: true\n---\n"
        self.assertEqual(doc_state(doc_stages(doc), "v1.33.0"), (False, False))

    def test_future_code_entry_is_not_current(self):
        specs = [{"version": "1.31", "default": False, "locked": False},
                 {"version": "1.33", "default": True, "locked": False}]
        self.assertEqual(code_state(specs, "v1.32.0"), (False, False))


if __name__ == "__main__":
    unittest.main()
