"""원본 저장소: 한 번 저장한 원본은 바꾸지 않는다."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_blob_sha1(data: bytes) -> str:
    # git과 같은 방식으로 계산해, 받은 파일이 고정 commit의 파일과 같은지 대조한다
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_once(path: Path, data: bytes) -> None:
    """이미 있으면 덮어쓰지 않는다. 중간에 끊겨도 반쪽 파일이 남지 않게 임시 파일을 거친다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    try:
        os.link(tmp, path)  # 대상이 있으면 실패한다 (replace와 달리 덮어쓰지 않음)
    except FileExistsError:
        pass
    finally:
        tmp.unlink()


class CorruptedRaw(Exception):
    pass


class RawStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def body_path(self, rel: str) -> Path:
        return self.root / rel

    def meta_path(self, rel: str) -> Path:
        # 메타를 별도 트리에 두는 이유: 원본 디렉터리에는 원본만 남긴다
        return self.root / "_meta" / (rel + ".json")

    def has(self, rel: str) -> bool:
        return self.body_path(rel).is_file() and self.meta_path(rel).is_file()

    def meta(self, rel: str) -> dict:
        return json.loads(self.meta_path(rel).read_text(encoding="utf-8"))

    def read(self, rel: str) -> bytes:
        data = self.body_path(rel).read_bytes()
        if sha256(data) != self.meta(rel)["sha256"]:
            raise CorruptedRaw(rel)
        return data

    def save(self, rel: str, data: bytes, meta: dict) -> dict:
        if self.has(rel):
            return self.meta(rel)
        _write_once(self.body_path(rel), data)
        # 이전 실행이 본문만 남기고 끊겼다면 먼저 저장된 본문이 원본이다
        kept = self.body_path(rel).read_bytes()
        full = {**meta, "sha256": sha256(kept), "bytes": len(kept), "collected_at": now_iso()}
        _write_once(self.meta_path(rel), json.dumps(full, ensure_ascii=False, indent=1).encode())
        return full
