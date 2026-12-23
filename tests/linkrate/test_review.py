"""검토표: 사람 칸은 빈칸, 덮어쓰지 않음, 고칠 것이 있으면 계산을 거부."""
import csv

import pytest

from experiments.linkrate import review
from experiments.linkrate.details import SYNTHETIC

from .fakes import changed, pr


def candidate(number, state="pass", title="Add example", reasons=()):
    info = pr(number, title=title, body="설명\n둘째 줄")
    return {"pr": number, "paths": "AC", "evidence": ["A 이슈 본문: x", "C CHANGELOG: y\n  z"], "state": state,
            "reasons": list(reasons), "pr_info": info,
            "files": changed("pkg/features/kube_features.go", patch="@@ -1 +1 @@\n ExampleGate: {\n-old\n+new")
            if state == "pass" else None}


def states(*candidates):
    return {"9001": {"incomplete_sources": [], "candidates": list(candidates)}}


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=review.AUTO + review.HUMAN)
        writer.writeheader()
        writer.writerows(rows)


def judge(row, verdict="V1", **kw):
    """시험에서 사람 역할을 흉내 내는 지어낸 값."""
    row.update(verdict=verdict, note="n", reviewer="tester", reviewed_on="2099-01-01", **kw)


@pytest.fixture
def sheet(tmp_path):
    return review.export_sheet(tmp_path, states(candidate(1, title="=HYPERLINK()"), candidate(2),
                                                candidate(3, "excluded", reasons=["cherry-pick"])))


def test_human_cells_are_empty_and_cells_are_safe(sheet):
    rows = read(sheet)
    assert [r["review_id"] for r in rows] == ["K9001-1", "K9001-2", "K9001-3"]
    assert all(r[c] == "" for r in rows for c in review.HUMAN)
    assert rows[0]["pr_title"] == " =HYPERLINK()" and "\n" not in rows[0]["evidence"]
    assert rows[2]["auto_result"] == "자동 제외"
    assert sheet.read_bytes().startswith(b"\xef\xbb\xbf")


def test_existing_sheet_is_not_overwritten_and_only_new_rows_go_to_a_new_one(sheet):
    rows = read(sheet)
    judge(rows[0])
    write(sheet, rows)
    before = sheet.read_bytes()
    assert review.export_sheet(sheet.parent, states(candidate(1), candidate(2), candidate(3, "excluded"))) is None
    second = review.export_sheet(sheet.parent, states(candidate(1), candidate(2), candidate(4)))
    assert second.name == "review_sheet_2.csv" and sheet.read_bytes() == before
    assert [(r["review_id"], r["verdict"]) for r in read(second)] == [("K9001-4", "")]


def test_complete_sheet_is_accepted_and_rows_after_v1_may_stay_blank(sheet):
    rows = read(sheet)
    judge(rows[0])
    write(sheet, rows)
    verdicts = review.read_verdicts(sheet.parent)
    assert verdicts[("9001", 1)]["verdict"] == "V1" and verdicts[("9001", 2)]["verdict"] == ""


def set_(row, **kw):
    return lambda rows: rows[row].update(kw)


def judged(row, verdict="V1", **kw):
    return lambda rows: judge(rows[row], verdict, **kw)


@pytest.mark.parametrize("edits, message", [
    ([], "아직 검토하지 않음"),
    ([judged(1)], "아직 검토하지 않음"),                       # 위 줄을 건너뜀
    ([judged(0, "V2b")], "아직 검토하지 않음"),                # V2 뒤에도 V1을 찾는다
    ([judged(0, "U")], "아직 검토하지 않음"),
    ([judged(0, "V3")], "정해지지 않은 verdict"),
    ([judged(0, "R"), judged(1)], "R1~R5"),
    ([judged(0, exclude_reason="R1")], "exclude_reason은 빈칸"),
    ([judged(0), set_(0, note="")], "note와 reviewer"),
    ([judged(0), set_(0, reviewed_on="2099/01/01")], "YYYY-MM-DD"),
    ([judged(0), set_(1, note="memo")], "verdict 없이"),
    ([judged(0), judged(2)], "자동 제외된 줄"),
    ([judged(0), set_(0, note="[GA조건제거] x")], "V2b나 U에만"),
    ([judged(0), set_(0, note="x [GA조건제거]")], "맨 앞에"),
    ([judged(0), set_(0, note="[GA 조건 제거] x")], "맨 앞에"),
    ([judged(0), set_(0, pr_title="changed")], "자동 칸이 바뀜"),
    ([judged(0), set_(1, review_id="K9001-1")], "겹침"),
    ([judged(0), lambda rows: rows.pop()], "줄이 빠지거나"),
])
def test_problems_are_reported_and_nothing_is_fixed(sheet, edits, message):
    rows = read(sheet)
    for edit in edits:
        edit(rows)
    write(sheet, rows)
    before = sheet.read_bytes()
    with pytest.raises(review.ReviewError, match=message):
        review.read_verdicts(sheet.parent)
    assert sheet.read_bytes() == before


def test_wrong_encoding_is_explained(sheet):
    sheet.write_bytes(sheet.read_bytes().decode("utf-8-sig").encode("cp949"))
    with pytest.raises(review.ReviewError, match="CSV UTF-8"):
        review.read_verdicts(sheet.parent)


def test_cards_show_evidence_and_are_not_rewritten(tmp_path):
    current = states(candidate(1), candidate(3, "excluded", reasons=["cherry-pick"]))
    keps = {9001: {"title": "예시", "summary": "요약", "gates": ["ExampleGate"]}}
    review.export_sheet(tmp_path, current)
    review.export_cards(tmp_path, keps, current, SYNTHETIC)
    first = tmp_path / "cards" / "KEP-9001.md"
    text = first.read_text()
    assert "review_id: K9001-1" in text and "+new" in text and "#3: 자동 제외 cherry-pick" in text
    current["9001"]["incomplete_sources"] = ["B1"]
    review.export_cards(tmp_path, keps, current, SYNTHETIC)
    review.export_cards(tmp_path, keps, current, SYNTHETIC)
    assert first.read_text() == text
    assert sorted(p.name for p in first.parent.iterdir()) == ["KEP-9001.md", "KEP-9001.v2.md"]
