"""생성된 passage 파일 전체를 검사한다. 함수 시험만으로는 빈 표 같은 결함을 잡지 못했다. 파일이 없으면 건너뛴다."""
import json
import re

import pytest

from src.chunking.build import BOILERPLATE_TYPES, MAX_TOKENS, PASSAGES
from src.chunking.chunker import is_boilerplate


@pytest.fixture(scope="module")
def passages():
    if not PASSAGES.exists():
        pytest.skip("passage 파일이 없음")
    return [json.loads(line) for line in PASSAGES.read_text(encoding="utf-8").split("\n") if line]


def test_ids_are_unique_and_within_limit(passages):
    assert len({p["passage_id"] for p in passages}) == len(passages)
    assert max(p["tokens"] for p in passages) <= MAX_TOKENS


def test_no_download_section_or_checksum_remains(passages):
    bad = [p["passage_id"] for p in passages if p["source_type"] == "changelog"
           and ("Downloads for" in p["header"] or re.search(r"\b[0-9a-f]{128}\b|^filename \| sha512", p["text"], re.M))]
    assert bad == []


def test_no_heading_only_passage(passages):
    bad = [p["passage_id"] for p in passages
           if p["source_type"] in BOILERPLATE_TYPES and is_boilerplate(p["text"])]
    assert bad == []
