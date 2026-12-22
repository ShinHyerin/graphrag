"""분할 규칙 시험. 모델 없이 낱말 수를 토큰 수로 쓴다. 문장은 시험용으로 지은 것이다."""
import json

from src.chunking import chunker
from src.chunking.build import jsonl_line
from src.chunking.release_dates import section_tag
from src.ingestion import parsers


def count(text):
    return len(text.split())


def chunks(text, max_tokens=12, blocks=chunker.markdown_blocks):
    spans = chunker.pack(text, blocks(text), count, max_tokens, lambda h: " ".join(h[-1:]))
    return [(s.headings, text[s.start:s.end].strip()) for s in spans]


def test_packs_within_heading_but_never_across():
    text = "# A\n\none two\n\nthree four\n\n# B\n\nfive six\n"
    assert chunks(text) == [(("A",), "# A\n\none two\n\nthree four"), (("B",), "# B\n\nfive six")]


def test_no_text_is_lost_and_limit_holds_for_long_line():
    text = " ".join(f"w{i}" for i in range(100)) + ".\n"
    result = chunks(text, max_tokens=10)
    assert all(count(body) <= 10 for _, body in result)
    assert " ".join(body for _, body in result).split() == text.split()


def test_code_fence_hash_line_is_not_a_heading():
    text = "# A\n\n```sh\n# not a heading\nrun\n```\n"
    assert chunks(text, max_tokens=50) == [(("A",), text.strip())]


def test_clean_keeps_line_numbers():
    text = "a\r\n<!--\r\nhidden\r\n-->\r\nb\r\n"
    cleaned = chunker.clean(text)
    assert "hidden" not in cleaned and cleaned.split("\n")[4] == "b"


def test_download_sections_are_blanked_in_place():
    text = "# v1\n## Downloads for v1\n### Images\nname | arch\n## Changelog\n- kept"
    assert chunker.drop_download_sections(text) == "# v1\n\n\n\n## Changelog\n- kept"


def test_download_section_ends_at_higher_level_heading():
    text = "## Downloads for v2\nrow\n# v1\nkept"
    assert chunker.drop_download_sections(text) == "\n\n# v1\nkept"


def test_boilerplate():
    assert chunker.is_boilerplate("## Dependencies\n\n### Added\n_Nothing has changed._")
    assert not chunker.is_boilerplate("### Scalability\n\nN/A")


def test_line_range_ignores_surrounding_blank_lines():
    text = "a\n\nb\nc\n\n"
    assert chunker.line_range(text, 1, len(text)) == (3, 4)


def test_code_blocks_keep_comment_with_declaration():
    text = "package x\n\n// about f\nfunc f() {\n}\n\nfunc g() {}\n"
    parts = [text[s.start:s.end].strip() for s in chunker.code_blocks(text)]
    assert parts == ["package x", "// about f\nfunc f() {\n}", "func g() {}"]


def test_gate_spec_range_covers_whole_entry():
    source = "var x = map{\n\tFoo: {\n\t\t{Default: true},\n\t},\n\tBar: {Default: false}, // c\n}\n"
    start, end = parsers.gate_spec_range(source, "Foo")
    assert source[start:end] == "\tFoo: {\n\t\t{Default: true},\n\t},"
    start, end = parsers.gate_spec_range(source, "Bar")
    assert source[start:end] == "\tBar: {Default: false}, // c"


def test_prerelease_section_uses_minor_zero_tag():
    assert section_tag("v1.31.0-alpha.2") == "v1.31.0"
    assert section_tag("v1.31.4") == "v1.31.4"


def test_jsonl_line_survives_splitlines():
    record = {"text": "a\u2028b\u2029c\x85d"}
    line = jsonl_line(record)
    assert line.splitlines() == [line.rstrip("\n")]
    assert json.loads(line) == record
