"""평가 정답이 검색 코드로 새지 않는지, 기록한 평가 파일이 바뀌지 않았는지 확인한다."""
import ast
import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs" / "EVALUATION_VERSION_RECORD.md"


def code_strings(path: Path) -> list[str]:
    """코드가 실제로 쓰는 문자열. 주석과 docstring은 파일을 읽을 수 없으므로 뺀다."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {id(n.value) for n in ast.walk(tree)
                  if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]


def test_source_code_does_not_read_evaluation_files():
    pattern = re.compile(r"PILOT_|research/evaluation|^evaluation$|^gold$|required_elements|evidence_groups")
    hits = [(str(p.relative_to(ROOT)), s) for p in (ROOT / "src").rglob("*.py")
            for s in code_strings(p) if pattern.search(s)]
    assert hits == []


def test_recorded_evaluation_hashes_match():
    rows = re.findall(r"^\| `((?:research|data|src|experiments)/[^`]+)` \| `([0-9a-f]{64})` \|", RECORD.read_text(encoding="utf-8"), re.M)
    assert rows, "기록에서 해시를 찾지 못함"
    present = [(path, digest) for path, digest in rows if (ROOT / path).exists()]
    if not present:
        pytest.skip("research/는 git 제외라 이 환경에는 평가 파일이 없음")
    for path, digest in present:
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest, path
