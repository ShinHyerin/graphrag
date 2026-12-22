"""원문에서 규칙으로 뽑는 값들. 정답을 보고 손으로 채우지 않는다.

PyYAML이 설치돼 있지 않아 kep.yaml은 필요한 항목만 읽는다.
"""
import re


def yaml_scalar(text: str, key: str):
    m = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", text, re.M)
    if not m:
        return None
    value = m.group(1).split(" #")[0].strip().strip("\"'")
    return value or None


def yaml_block(text: str, key: str) -> str:
    """최상위 key 아래의 들여쓴(또는 '-'로 시작하는) 줄들."""
    lines, inside = [], False
    for line in text.splitlines():
        if re.match(rf"^{re.escape(key)}:", line):
            inside = True
            lines.append(line.split(":", 1)[1])
            continue
        if inside:
            if line and not line[0].isspace() and not line.startswith(("-", "#")):
                break
            lines.append(line)
    return "\n".join(l for l in lines if not l.lstrip().startswith("#"))


def kep_gates(text: str):
    return re.findall(r"-[ \t]*name:[ \t]*[\"']?([A-Za-z][A-Za-z0-9]+)", yaml_block(text, "feature-gates"))


def kep_refs(text: str, key: str):
    """replaces / see-also / superseded-by 에 적힌 KEP 번호."""
    block = yaml_block(text, key)
    nums = re.findall(r"(?:keps/sig-[a-z-]+/|KEP-|kep-|issues/)(\d+)", block)
    nums += re.findall(r"-[ \t]*[\"']?/?(\d+)\b", block)
    return sorted({int(n) for n in nums})


# 이슈 본문의 "#123"은 enhancements 자신의 번호이므로 저장소가 명시된 형태만 인정한다
_KK_PR = re.compile(r"(?:github\.com/kubernetes/kubernetes/pull/|\bkubernetes/kubernetes#|\bk/k#)(\d+)")


def kk_pr_refs(text: str):
    return sorted({int(n) for n in _KK_PR.findall(text or "")})


_KEP_REF = [
    re.compile(r"github\.com/kubernetes/enhancements/issues/(\d+)"),
    re.compile(r"\bkubernetes/enhancements#(\d+)"),
    re.compile(r"keps/sig-[a-z-]+/(\d+)-"),
    re.compile(r"\bKEP[- #]?(\d{3,5})\b", re.I),
]


def kep_mentions(text: str):
    return sorted({int(n) for rx in _KEP_REF for n in rx.findall(text or "")})


def cherry_pick_sources(text: str):
    """본문의 'Cherry pick of #N' 표기."""
    found = set()
    for line in (text or "").splitlines():
        if re.search(r"cherry[ -]?pick of", line, re.I):
            found.update(int(n) for n in re.findall(r"#(\d+)", line))
    return sorted(found)


def changelog_pr_sections(text: str):
    """{PR 번호: 그 번호가 [#N](…/pull/N) 형태로 나온 버전 절 목록}."""
    result, section = {}, None
    for line in text.splitlines():
        head = re.match(r"^# (v\d+\.\d+\.\d+(?:-[a-z]+\.\d+)?)\s*$", line)
        if head:
            section = head.group(1)
            continue
        for n in re.findall(r"\[#(\d+)\]\(https://github\.com/kubernetes/kubernetes/pull/\1", line):
            sections = result.setdefault(int(n), [])
            if section not in sections:
                sections.append(section)
    return result


def _gate_entry(go_source: str, gate: str):
    """게이트 항목의 (정규식 일치, 닫는 중괄호 위치). 정의가 없으면 None."""
    start = re.search(rf"^[ \t]*(?:[a-z]+\.)?{re.escape(gate)}:[ \t]*\{{", go_source, re.M)
    if not start:
        return None
    depth = 0
    for i in range(start.end() - 1, len(go_source)):
        depth += {"{": 1, "}": -1}.get(go_source[i], 0)
        if depth == 0:
            return start, i
    return None


def gate_spec_range(go_source: str, gate: str):
    """게이트 항목이 차지하는 줄 전체의 (시작, 끝) 위치. 정의가 없으면 None."""
    found = _gate_entry(go_source, gate)
    if not found:
        return None
    start, end = found
    line_end = go_source.find("\n", end)
    return start.start(), len(go_source) if line_end < 0 else line_end


def gate_specs(go_source: str, gate: str):
    """Go 게이트 정의에서 [{version, default, stage, locked}]를 뽑는다. 정의가 없으면 []."""
    found = _gate_entry(go_source, gate)
    if not found:
        return []
    start, end = found
    body = go_source[start.end():end]
    # 버전이 나뉜 형식은 항목마다 {...}, 아닌 형식은 본문 자체가 항목 하나
    entries = re.findall(r"\{([^{}]*Default[^{}]*)\}", body) or [body]
    specs = []
    for e in entries:
        default = re.search(r"Default:[ \t]*(true|false)", e)
        if not default:
            continue
        version = re.search(r"MustParse\(\"([\d.]+)\"\)", e)
        stage = re.search(r"PreRelease:[ \t]*featuregate\.(\w+)", e)
        specs.append({"version": version.group(1) if version else None,
                      "default": default.group(1) == "true",
                      "stage": stage.group(1) if stage else None,
                      "locked": bool(re.search(r"LockToDefault:[ \t]*true", e))})
    return specs
