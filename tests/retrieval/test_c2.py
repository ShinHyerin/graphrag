"""C2 필터의 규칙 시험. passage는 시험용으로 지은 것이다."""
from src.retrieval import filters


def passage(i, text="", header="h", release=None, **meta):
    return {"passage_id": f"P{i}", "header": header, "text": text, "release": release, **meta}


def ids(results):
    return [p["passage_id"] for p, _ in results]


def inputs(words, ver_from=None, ver_to=None):
    return {"terms": words, "ver_from": ver_from, "ver_to": ver_to}


RESULTS = [(p, 1.0 / (n + 1)) for n, p in enumerate([
    passage(0, "about the Widget Cache flag"),
    passage(1, "unrelated words"),
    passage(2, "me too", kep_title="Reserve widget cache entries"),
    passage(3, "ok", kep_gates=["WidgetCache"]),
    passage(4, "lgtm", header="PR | Disable widget-cache by default"),
    passage(5, "WidgetCache note", release="v1.31.0-rc.0"),
    passage(6, "WidgetCache note", release="v1.31.1"),
    passage(7, "WidgetCache note", release="v1.32.0"),
])]


def test_release_ord_treats_prerelease_as_minor_zero():
    assert filters.release_ord("v1.31.0-rc.0") == 1031000 and filters.release_ord("v1.32.4") == 1032004
    assert filters.release_ord(None) is None


def test_keeps_matches_in_metadata_header_or_text_in_the_same_order():
    kept, reason = filters.c2(RESULTS, inputs(["widgetcache"]))
    assert ids(kept) == ["P0", "P2", "P3", "P4", "P5", "P6", "P7"] and reason is None
    assert [s for _, s in kept] == [s for p, s in RESULTS if p["passage_id"] != "P1"]


def test_version_filter_touches_only_release_passages():
    exact, _ = filters.c2(RESULTS, inputs(["widgetcache"], 1031001, 1031001))
    assert ids(exact) == ["P0", "P2", "P3", "P4", "P6"]
    onward, _ = filters.c2(RESULTS, inputs(["widgetcache"], 1031001))
    assert ids(onward) == ["P0", "P2", "P3", "P4", "P6", "P7"]


def test_falls_back_to_c1_when_nothing_is_left():
    for given in (inputs([]), inputs(["nothinglikethis"])):
        kept, reason = filters.c2(RESULTS, given)
        assert kept == RESULTS and reason == filters.NO_MATCH
