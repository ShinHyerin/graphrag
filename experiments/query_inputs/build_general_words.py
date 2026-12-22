"""일반 영어 단어 목록을 만든다. 사람이 고르지 않도록 Vim의 영어 맞춤법 사전으로 판정한다.

실행: python experiments/query_inputs/build_general_words.py   (있는 파일은 덮어쓰지 않는다)
대상은 코퍼스의 KEP 제목·게이트 이름에서 나올 수 있는 모든 단어 형태다. 질문은 읽지 않는다.
사전이 고유명(caps)이나 모르는 단어(bad)로 보는 것은 일반 단어가 아니다.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.chunking.build import PASSAGES  # noqa: E402
from src.retrieval import terms  # noqa: E402

# 지역 철자(local)와 드문 단어(rare)도 영어 단어다
VIM_CHECK = ('for w in getline(1, "$") | let r = spellbadword(w) '
             '| if r[0] == "" || r[1] == "rare" || r[1] == "local" | call writefile([w], g:out, "a") | endif | endfor')


def main() -> None:
    passages = [json.loads(line) for line in PASSAGES.read_text(encoding="utf-8").split("\n") if line]
    candidates = sorted(terms.runs(terms.corpus_names(passages)))
    with tempfile.TemporaryDirectory() as tmp:
        words, out = Path(tmp, "in.txt"), Path(tmp, "out.txt")
        words.write_text("\n".join(candidates) + "\n", encoding="utf-8")
        subprocess.run(["vim", "-u", "NONE", "-i", "NONE", "-es", "-c", "set nocp spell spelllang=en",
                        "-c", f"let g:out = '{out}'", "-c", VIM_CHECK, "-c", "qa!", str(words)], check=False)
        general = out.read_text(encoding="utf-8").split()
    header = ("# 일반 영어 단어 (단독으로는 검색 입력이 되지 않는다). build_general_words.py가 만든다.\n"
              "# 사전: Vim en.utf-8.spl (vim-runtime 9.1). 대상: 코퍼스 KEP 제목·게이트 이름의 단어 형태.\n")
    with terms.GENERAL_WORDS.open("x", encoding="utf-8") as f:
        f.write(header + "\n".join(general) + "\n")
    print(f"후보 {len(candidates)}개 중 일반 단어 {len(general)}개 -> {terms.GENERAL_WORDS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
