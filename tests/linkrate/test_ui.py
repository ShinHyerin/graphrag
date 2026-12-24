"""로컬 검토 화면의 시험. 카드와 검토표는 지어낸 것이다."""
import csv
import json
import threading
from http.client import HTTPConnection

import pytest

from experiments.linkrate import review
from experiments.linkrate.assisted import cards, judge, ui
from experiments.linkrate.config import GA_TAG, Paths, Stop

FILES = [{"filename": "pkg/a.go", "patch": "@@ -1 +1 @@\n-old()\n+tag := `json:\"x\"`"}]


@pytest.fixture
def paths(tmp_path):
    p = Paths(tmp_path)
    p.review.mkdir(parents=True)
    out, texts = [], ["# 검토 카드 1"]
    for number in (1, 2):
        row = {"review_id": f"K265-{number}", "kep": "265", "kep_url": "https://example/kep",
               "pr_url": f"https://github.com/x/y/pull/{number}", "pr_title": "t", "card_file": "assisted_cards_1.md"}
        parsed = judge.parse({"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(
            {"verdict": "U", "evidence": [{"file": "pkg/a.go", "line": 1, "change": "+"}], "does": "지어낸 설명",
             "link": "근거", "check": "확인"}, ensure_ascii=False)}]}, FILES)
        texts.append(cards.card(row, {"title": "지어낸 KEP"}, [parsed, parsed], FILES))
        out.append({**row, **{k: "" for k in review.HUMAN}})
    (p.review / "assisted_cards_1.md").write_text("\n\n".join(texts), encoding="utf-8")
    sheet = p.review / "assisted_sheet_1.csv"
    sheet.with_suffix(".auto.json").write_text(json.dumps({r["review_id"]: cards._digest(r) for r in out}))
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cards.COLUMNS + review.HUMAN)
        writer.writeheader()
        writer.writerows(out)
    return p


def body(**changes):
    return {"review_id": "K265-1", "verdict": "V2b", "exclude_reason": "", "note": "직접 쓴 이유",
            "reviewer": "me", "reviewed_on": "2026-12-23", "ga": False, **changes}


def test_items_follow_card_order_and_link_to_the_line(paths):
    items = ui.Store(paths).items()
    assert [i["review_id"] for i in items] == ["K265-1", "K265-2"]
    code = items[0]["code"][0]
    assert code["text"] == 'tag := `json:"x"`' and code["url"].startswith("https://github.com/x/y/pull/1/files#diff-")
    assert code["url"].endswith("R1") and items[0]["does"] == "지어낸 설명"
    assert items[0]["saved"]["verdict"] == ""
    assert "U" not in json.dumps(items[0]["saved"])


def test_save_changes_only_human_cells(paths):
    store, sheet = ui.Store(paths), paths.review / "assisted_sheet_1.csv"
    original = sheet.read_bytes()
    assert store.save(body(ga=True))["ok"]
    rows = ui._read_sheet(sheet)[0]
    assert rows[0]["note"] == f"{GA_TAG} 직접 쓴 이유" and rows[1]["verdict"] == ""
    assert store.items()[0]["saved"]["ga"] and store.items()[0]["saved"]["note"] == "직접 쓴 이유"
    assert store.save(body(verdict="R", exclude_reason="R1", note="=1+1"))["ok"]
    assert ui._read_sheet(sheet)[0][0]["note"] == " =1+1"
    backups = list((paths.review / "backups").iterdir())
    assert len(backups) == 1 and backups[0].read_bytes() == original
    assert store.save(body(clear=True))["ok"] and sheet.read_bytes() == original


@pytest.mark.parametrize("changes", [
    {"verdict": ""}, {"note": "  "}, {"note": GA_TAG}, {"reviewer": ""}, {"reviewed_on": "어제"},
    {"verdict": "R"}, {"verdict": "V9"}, {"review_id": "없음"}])
def test_invalid_input_is_not_written(paths, changes):
    sheet = paths.review / "assisted_sheet_1.csv"
    original = sheet.read_bytes()
    assert not ui.Store(paths).save(body(**changes))["ok"]
    assert sheet.read_bytes() == original


def test_draft_and_resume_do_not_touch_the_sheet(paths):
    sheet = paths.review / "assisted_sheet_1.csv"
    original = sheet.read_bytes()
    ui.Store(paths).draft({"review_id": "K265-2", "draft": {"note": "반쯤"}, "reviewer": "me", "position": "K265-2"})
    state = ui.Store(paths).data()["state"]
    assert state["position"] == "K265-2" and state["drafts"]["K265-2"]["note"] == "반쯤"
    assert sheet.read_bytes() == original


def test_changed_auto_cell_is_refused(paths):
    sheet = paths.review / "assisted_sheet_1.csv"
    sheet.write_bytes(sheet.read_bytes().replace(b"pull/2", b"pull/9"))
    changed = sheet.read_bytes()
    with pytest.raises(Stop, match="자동 칸"):
        ui.Store(paths).save(body())
    assert sheet.read_bytes() == changed


@pytest.fixture
def server(paths, monkeypatch):
    # 이 시험만 자기 컴퓨터(127.0.0.1) 접속을 허용한다
    monkeypatch.undo()
    running = ui.make_server(paths, 0)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    yield running
    running.shutdown()
    running.server_close()


def request(server, method, path, headers=None, data=None):
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    connection.request(method, path, body=data, headers=headers or {})
    response = connection.getresponse()
    result = response.status, response.read().decode()
    connection.close()
    return result


def test_server_requires_token_and_local_host(server):
    assert server.server_address[0] == "127.0.0.1"
    status, page = request(server, "GET", "/")
    assert status == 200 and server.token in page and "{TOKEN}" not in page and "지어낸 설명" not in page
    assert request(server, "GET", "/api/data")[0] == 404
    assert request(server, "POST", "/api/save", data=json.dumps(body()))[0] == 403
    assert request(server, "GET", "/", {"Host": "evil.example"})[0] == 403
    token = {"X-Token": server.token}
    assert request(server, "POST", "/api/save", token, json.dumps(body()))[1] == '{"ok": true}'
    status, data = request(server, "GET", "/api/data", token)
    assert status == 200 and json.loads(data)["items"][0]["saved"]["verdict"] == "V2b"
