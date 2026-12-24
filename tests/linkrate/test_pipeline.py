"""지어낸 KEP 62개로 단계를 끝까지 이어 본다. 접속, 실제 원본, 실제 판정은 쓰지 않는다."""
import csv
import dataclasses
import json
import subprocess

import pytest

from experiments.linkrate import changelog, population, run
from experiments.linkrate.config import KK_PIN, Paths, Stop, check_clarification
from experiments.linkrate.details import SYNTHETIC
from src.ingestion.git_source import GitRepo
from src.ingestion.store import RawStore, sha256

from .fakes import FakeGitHub, changed, pr
from .test_review import judge, read, write
from .test_rules import Repo

IMPLEMENTED = [9000 + i for i in range(47)]
OTHERS = [8000 + i for i in range(15)]


def setup(root):
    """승인된 것처럼 꾸민 구현 세부와 기준 파일은 임시 폴더에만 만든다."""
    paths = Paths(root)
    (root / "docs").mkdir()
    (root / "docs" / "c.md").write_text("fake criteria")
    (root / "data" / "manifests").mkdir(parents=True)
    (root / "data" / "manifests" / "linkrate_criteria.sha256").write_text(f"{sha256(b'fake criteria')}  docs/c.md\n")
    paths.details.parent.mkdir(parents=True)
    paths.details.write_text(json.dumps({**dataclasses.asdict(SYNTHETIC), "status": "confirmed",
                                         "approved_by": "tester", "approved_on": "2099-01-01"}))
    e1, own = RawStore(paths.e1_raw), RawStore(paths.raw)
    for v in changelog.VERSIONS:
        text = f"# v{v}.0\n- Add Gate9001 (https://github.com/kubernetes/kubernetes/pull/201)\n" if v == "1.30" else "# x\n"
        if v in changelog.E1_VERSIONS:
            e1.save(f"files/kubernetes/{KK_PIN[:10]}/CHANGELOG/CHANGELOG-{v}.md", text.encode(), {})
        else:
            own.save(f"files/CHANGELOG/CHANGELOG-{v}.md", text.encode(), {})
    e1.save("api/enhancements/issues/9000/issue.p1.json",
            json.dumps({"body": "kubernetes/kubernetes#100"}).encode(), {})
    return paths


def fake_keps():
    keps = {f"{n}-x": f"status: implemented\ntitle: kep {n}\nfeature-gates:\n  - name: Gate{n}\n"
            for n in IMPLEMENTED}
    keps.update({f"{n}-y": "status: provisional\n" for n in OTHERS})
    return Repo(keps)


def test_no_stage_starts_without_approval(tmp_path, capsys):
    github = FakeGitHub()
    paths = setup(tmp_path)
    for stage in run.NETWORK:
        assert run.main([stage], paths=paths, send=github) == 2
    paths.details.unlink()
    for stage in ("changelog", "sources", "pulls", "review", "compute"):
        assert run.main([stage, "--approved-network"], paths=paths, send=github) == 2
    assert github.sent == [] and not paths.state.exists()
    assert "I1~I6" in capsys.readouterr().err


def test_changed_criteria_stops_everything(tmp_path):
    paths = setup(tmp_path)
    (tmp_path / "docs" / "c.md").write_text("edited")
    assert run.main(["review"], paths=paths) == 2


def test_clarification_must_match_its_hash(tmp_path):
    paths = setup(tmp_path)
    assert check_clarification(paths) is None
    document = tmp_path / "docs" / "LINK_RATE_CRITERIA_CLARIFICATION_1.md"
    document.write_text("fake clarification")
    with pytest.raises(Stop):                                    # 해시 파일이 없음
        check_clarification(paths)
    (tmp_path / "data" / "manifests" / "linkrate_clarification_1.sha256").write_text(
        f"{sha256(b'fake clarification')}  docs/{document.name}\n")
    assert check_clarification(paths) == sha256(b"fake clarification")
    document.write_text("edited")
    assert run.main(["review"], paths=paths) == 2


def test_stages_from_sources_to_result(tmp_path, monkeypatch, capsys):
    paths = setup(tmp_path)
    monkeypatch.setattr(run, "GitRepo", lambda *a, **k: fake_keps())
    monkeypatch.setattr(population, "EXPECTED", {n: (f"Gate{n}",) for n in IMPLEMENTED})
    github = FakeGitHub(
        issues={9001: "k/k#200"},
        searches={9002: [{"number": 300, "title": "KEP-9002", "body": ""}]},
        pulls={100: pr(100), 200: pr(200), 201: pr(201), 300: pr(300, merged=None)},
        files={n: changed("pkg/a.go") for n in (100, 200, 201)})

    def main(*argv):
        return run.main(list(argv), paths=paths, send=github, sleep=lambda s: None)

    assert main("sources", "--approved-network") == 0
    # 이슈 61개(E1에 있는 1개 제외) + KEP 47개 × 검색 2번
    assert len(github.sent) == 61 + 94
    assert main("sources", "--approved-network") == 0 and len(github.sent) == 61 + 94
    assert main("compute") == 2                                  # PR도 검토도 아직 없음
    assert main("pulls", "--approved-network") == 0
    total = 61 + 94 + 4 + 3                                      # PR 4개, 병합된 3개만 파일 목록
    assert len(github.sent) == total
    assert main("review") == 0 and main("compute") == 2          # 검토 전에는 계산하지 않음
    out = capsys.readouterr()
    assert "연결률" not in out.out and "통과" not in out.out

    sheet = paths.review / "review_sheet.csv"
    rows = read(sheet)
    by_pr = {r["pr_url"].rsplit("/", 1)[1]: r for r in rows}
    assert by_pr["300"]["auto_result"] == "자동 제외"
    judge(by_pr["100"], "V1")
    judge(by_pr["200"], "V2a")
    judge(by_pr["201"], "V1")
    write(sheet, rows)
    assert main("compute") == 0 and len(github.sent) == total
    assert json.loads((paths.state / "budget.json").read_text())["used"] == total

    result = json.loads((paths.processed / "result.json").read_text())
    assert result["base"]["confirmed"] == 2 and result["strict_sensitivity"]["confirmed"] == 2
    assert result["official_verdict"] == "탈락" and result["api_calls"] == total
    with (paths.processed / "review.csv").open(newline="") as f:
        table = list(csv.reader(f))
    assert table[0] == ["kep", "pr", "paths", "verdict", "exclude_reason", "reviewed_on",
                        "ga_condition_removal"]
    assert len(table) == 4 and "tester" not in str(table)
    assert main("compute") == 2                                  # 결과를 덮어쓰지 않음


def test_changelog_download_with_a_local_repository(tmp_path, monkeypatch):
    """GitHub 대신 임시 저장소를 file://로 받는다."""
    origin = tmp_path / "origin"
    (origin / "CHANGELOG").mkdir(parents=True)
    for v in changelog.VERSIONS:
        (origin / "CHANGELOG" / f"CHANGELOG-{v}.md").write_text(f"# v{v}.0\n")

    def git(*args):
        return subprocess.run(["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                               *args], check=True, capture_output=True, text=True).stdout.strip()

    git("init", "--quiet")
    git("add", ".")
    git("commit", "--quiet", "-m", "fake")
    git("config", "uploadpack.allowFilter", "true")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    pin = git("rev-parse", "HEAD")
    monkeypatch.setattr(changelog, "KK_PIN", pin)
    monkeypatch.setenv("GIT_NO_LAZY_FETCH", "1")

    paths = Paths(tmp_path / "project")
    repo = GitRepo(paths.raw / "_git" / "kubernetes.git", "fake/fake", "blob:none")
    repo.url = f"file://{origin}"
    assert changelog.fetch(paths, repo) == 31
    assert changelog.fetch(paths, repo) == 0
    assert len(list((paths.raw / "files" / "CHANGELOG").iterdir())) == 31
    assert not paths.e1_raw.exists()
