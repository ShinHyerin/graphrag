"""질문 문장에서 템플릿·필터 입력(terms, 버전)을 뽑는다.

규칙은 평가 기준 3절에 기능어에서 끊는 규칙 하나를 더한 것이고 문항과 무관하게 같다. 입력은 질문 문장과 코퍼스의 메타데이터
(KEP 제목, 게이트 이름)뿐이다. 사람이 값을 채우지 않는다.
"""
from __future__ import annotations

import re
from pathlib import Path

GENERAL_WORDS = Path(__file__).with_name("general_words.txt")
STOPWORDS = ("kubernetes", "kubeproxy", "featuregate", "proxymode")
# 관사·전치사·접속사·be동사. "일반 단어 제외"는 한 단어 후보에만 걸려, 이것이 없으면
# "the default"처럼 제목의 흔한 어구가 입력이 된다 (승인 2026-12-22, 정오표 E-07)
FUNCTION_WORDS = frozenset(
    "a an the "
    "of to in on for by with from at into "
    "and or but as "
    "am is are was were be been being".split())
MAX_WORDS = 3
VERSION = re.compile(r"(?<![\w.])1\.(\d{2})(?:\.(\d+))?(?![\w]|\.\d)(\s+onward)?")


def norm(text: str) -> str:
    """공백, -, _, 그 밖의 문장부호와 대소문자를 무시한 비교용 형태."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def split_name(name: str) -> list[str]:
    """제목이나 게이트 이름을 온전한 단어로 나눈다. CamelCase도 나눈다 (ClusterIP -> cluster, ip)."""
    return [w.lower() for part in re.split(r"[^A-Za-z0-9]+", name)
            for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[A-Z]|\d+", part)]


def runs(names) -> set[str]:
    """이름 안에서 연속한 단어를 이어 붙인 모든 형태. 후보는 이 중 하나와 같아야 한다."""
    found = set()
    for name in names:
        words = split_name(name)
        found.update("".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1))
    return found


def is_identifier(word: str) -> bool:
    """식별자·약어: 첫 글자 뒤에 대문자가 있거나 숫자가 섞인 단어."""
    return any(c.isupper() for c in word[1:]) or any(c.isdigit() for c in word)


def question_segments(question: str) -> list[list[str]]:
    """문장부호, 불용어, 기능어에서 끊은 단어 목록. 후보는 끊긴 곳을 넘지 않는다."""
    segments = []
    for clause in re.split(r"[,;:?!()]|\.(?=\s|$)", question):
        words = [re.sub(r"['’]s$", "", w) for w in clause.split()]
        current: list[str] = []
        i = 0
        while i < len(words):
            # 불용어가 두 단어("feature gate")일 수 있어 두 단어를 먼저 본다
            skip = next((n for n in (2, 1) if i + n <= len(words) and norm("".join(words[i:i + n])) in STOPWORDS), 0)
            if not skip and norm(words[i]) in FUNCTION_WORDS:
                skip = 1
            if skip:
                segments.append(current)
                current = []
                i += skip
            else:
                current.append(words[i])
                i += 1
        segments.append(current)
    return [s for s in segments if s]


def extract_terms(question: str, names, general: set[str]) -> list[str]:
    vocabulary = runs(names)
    found = []  # (단어 수, 글자 수, 구간 번호, 시작, 끝, 값)
    for s, words in enumerate(question_segments(question)):
        for i in range(len(words)):
            for j in range(i + 1, min(i + MAX_WORDS, len(words)) + 1):
                value = norm("".join(words[i:j]))
                if value not in vocabulary:
                    continue
                if j - i == 1 and value in general and not is_identifier(words[i]):
                    continue
                found.append((j - i, len(value), s, i, j, value))
    kept: list[tuple] = []
    for item in sorted(found, key=lambda x: (-x[0], -x[1], x[2], x[3])):
        _, _, s, i, j, _ = item
        if not any(s == k[2] and i < k[4] and k[3] < j for k in kept):
            kept.append(item)
    # 질문에 나온 순서로, 같은 값은 한 번만
    return list(dict.fromkeys(k[5] for k in sorted(kept, key=lambda x: (x[2], x[3]))))


def extract_versions(question: str) -> dict:
    ords, names, open_ended = [], [], False
    for match in VERSION.finditer(question):
        minor, patch = int(match.group(1)), int(match.group(2) or 0)
        ords.append(1_000_000 + minor * 1_000 + patch)
        names.append(f"v1.{minor}.{patch}")
        open_ended = open_ended or bool(match.group(3))
    return {"ver_from": min(ords) if ords else None,
            "ver_to": None if open_ended or not ords else max(ords),
            "version_strings": names}


def corpus_names(passages) -> list[str]:
    """코퍼스 메타데이터에 있는 KEP 제목과 게이트 이름."""
    names = {p["kep_title"] for p in passages if p.get("kep_title")}
    names |= {g for p in passages for g in p.get("kep_gates") or []}
    names |= {p["gate"] for p in passages if p.get("gate")}
    return sorted(names)


def load_general_words() -> set[str]:
    lines = GENERAL_WORDS.read_text(encoding="utf-8").splitlines()
    return {line for line in lines if line and not line.startswith("#")}


def template_inputs(question: str, names, general: set[str]) -> dict:
    return {"terms": extract_terms(question, names, general), **extract_versions(question)}
