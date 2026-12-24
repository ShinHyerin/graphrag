"""사실 카드: 원문과 글자 비교만 담고, 순서를 지키며, 검토표를 건드리지 않는다. 자료는 지어낸 것이다."""
import json

from experiments.linkrate import facts, review
from experiments.linkrate.config import Paths
from src.ingestion.store import RawStore

from .fakes import changed, pr
from .test_review import candidate, judge, read, states, write

PATCH = """@@ -1,6 +1,3 @@ func f
-	if utilfeature.DefaultFeatureGate.Enabled(features.ExampleGate) && x != nil {
+	if x != nil {
-		if utilfeature.DefaultFeatureGate.Enabled(features.ExampleGate) {
-			return a
-		}
+		return a
+		log()"""


def test_comparison_counts_only_text_matches():
    assert facts.compare(PATCH) == {"added": 3, "removed": 4, "same": 1, "same_without_gate": 1, "other": 1}


def test_file_kinds_are_by_name():
    assert [facts.kind(f) for f in ("pkg/features/kube_features.go", "a/b_test.go", "test/x.go", "d.md",
                                    "pkg/BUILD", "pkg/zz_generated.deepcopy.go", "pkg/a.go")] == \
        ["게이트 정의 파일", "시험", "시험", "문서", "빌드 목록", "생성 파일(이름 기준)", "그 밖의 파일"]


def setup(tmp_path):
    paths = Paths(tmp_path)
    paths.raw.mkdir(parents=True)
    meta = {"title": "예시", "summary": "요약", "gates": ["ExampleGate"]}
    (paths.raw / "population.json").write_text(json.dumps({"9001": meta, "9002": meta}))
    store = RawStore(paths.raw)
    for n in (1, 2, 3):
        store.save(f"api/pulls/{n}/pull.p1.json", json.dumps(pr(n, body="```\n본문")).encode(), {})
        store.save(f"api/pulls/{n}/files.p1.json", json.dumps(changed("pkg/a.go", patch=PATCH)).encode(), {})
    current = {**states(candidate(1), candidate(2)),
               "9002": {"incomplete_sources": [], "candidates": [candidate(3)]}}
    return paths, review.export_sheet(paths.review, current)


def test_one_next_candidate_per_kep_in_order(tmp_path):
    paths, sheet = setup(tmp_path)
    ids = lambda: [r["review_id"] for r in facts.next_rows(paths.review, 5)]
    assert ids() == ["K9001-1", "K9002-1"]
    rows = read(sheet)
    judge(rows[0], "V2b")
    write(sheet, rows)
    assert ids() == ["K9001-2", "K9002-1"]
    judge(rows[0], "V1")
    write(sheet, rows)
    assert ids() == ["K9002-1"]


def test_cards_have_no_verdict_and_leave_the_sheet_alone(tmp_path):
    paths, sheet = setup(tmp_path)
    before = sheet.read_bytes()
    path, ids = facts.export(paths, 1)
    text = path.read_text()
    assert ids == ["K9001-1"] and PATCH in text and "```\n본문" in text
    for word in ("V1", "V2", "추천", "동작이 유지", "게이트 변경만"):
        assert word not in text
    assert facts.export(paths, 1)[0] == path and sheet.read_bytes() == before
    other = facts.export(paths, 2)[0]
    assert other.name == "batch_2.md" and path.read_text() == text


def test_long_diffs_are_cut_and_said_so():
    row = {"review_id": "K1-1", "kep": "1", "kep_url": "u", "pr_url": "x/1", "paths": "A", "evidence": "e"}
    long = "@@ -1 +1 @@\n" + "\n".join("+l" for _ in range(500))
    text = facts.section(row, {"title": "t", "summary": "", "gates": []}, pr(1), changed("pkg/a.go", patch=long))
    assert "501줄 중 200줄만" in text
