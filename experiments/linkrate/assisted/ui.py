"""로컬 검토 화면 (설계 보완 2). 실행: python -m experiments.linkrate.assisted.ui

카드 파일과 검토표만 읽는다. model/ 폴더(모델 판정, 점검용 목록)는 열지 않는다.
판정을 채우거나 추천하지 않고, 사람이 저장을 누른 줄의 사람 칸 5개만 바꾼다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import secrets
import sys
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .. import review
from ..config import GA_TAG, Paths, Stop
from . import cards, judge

PAGE = Path(__file__).with_name("ui.html")


def _parse_card(text: str) -> dict:
    lines = text.splitlines()
    head = lines[0].split("  ", 1)
    result = {"review_id": head[0], "heading": head[1] if len(head) > 1 else "",
              "does": "", "link": "", "check": "", "code": []}
    prefixes = {"- 하는 일: ": "does", "- KEP와 이어지는 근거: ": "link", "- 직접 확인: ": "check"}
    for line in lines[1:]:
        for prefix, key in prefixes.items():
            if line.startswith(prefix):
                result[key] = line[len(prefix):]
        code = re.match(r"  - (`+) (.*) \1$", line)
        if code:
            found = re.match(r"(\S+):(\d+)  ([+-]) (.*)$", code[2])
            if found:
                result["code"].append({"file": found[1], "line": int(found[2]), "change": found[3],
                                       "text": found[4]})
    return result


def _anchor(pr_url: str, item: dict) -> str:
    # GitHub의 변경 화면은 파일 경로의 SHA-256으로 위치를 찾는다
    side = "R" if item["change"] == "+" else "L"
    return f"{pr_url}/files#diff-{hashlib.sha256(item['file'].encode()).hexdigest()}{side}{item['line']}"


def _read_sheet(path: Path):
    """(줄, 원본 바이트). 열이 바뀌었거나 자동 칸이 고쳐졌으면 손대지 않고 멈춘다."""
    raw = path.read_bytes()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        rows = list(reader)
    except UnicodeDecodeError:
        raise Stop(f"{path.name}: UTF-8이 아님") from None
    if reader.fieldnames != cards.COLUMNS + review.HUMAN or any(None in r or None in r.values() for r in rows):
        raise Stop(f"{path.name}: 열이나 칸 수가 바뀜")
    hashes = json.loads(path.with_suffix(".auto.json").read_text(encoding="utf-8"))
    if {r["review_id"]: cards._digest(r) for r in rows} != hashes or len(rows) != len(hashes):
        raise Stop(f"{path.name}: 자동 칸이나 줄 구성이 바뀜")
    return rows, raw


class Store:
    def __init__(self, paths: Paths):
        self.paths = paths
        self.state_path = paths.review / "ui_state.json"
        self.backed_up: set = set()
        self.lock = threading.Lock()

    def state(self) -> dict:
        if not self.state_path.exists():
            return {"reviewer": "", "position": "", "drafts": {}}
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def _write_state(self, state: dict) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def items(self) -> list:
        """카드 순서 그대로."""
        result = []
        for sheet in cards.sheets(self.paths):
            rows, _ = _read_sheet(sheet)
            found = {}
            for name in {r["card_file"] for r in rows}:
                text = (self.paths.review / Path(name).name).read_text(encoding="utf-8")
                for chunk in re.split(r"(?m)^## ", text)[1:]:
                    card = _parse_card(chunk)
                    found[card["review_id"]] = card
            for row in rows:
                card = found.get(row["review_id"])
                if card is None:
                    raise Stop(f"카드가 없음: {row['review_id']}")
                note = row["note"].strip()
                saved = {**{k: row[k].strip() for k in review.HUMAN},
                         "ga": note.startswith(GA_TAG), "note": note.removeprefix(GA_TAG).strip()}
                for item in card["code"]:
                    item["url"] = _anchor(row["pr_url"], item)
                result.append({**card, "kep_url": row["kep_url"], "pr_url": row["pr_url"],
                               "pr_title": row["pr_title"].strip(), "sheet": sheet.name, "saved": saved})
        return result

    def data(self) -> dict:
        with self.lock:
            return {"items": self.items(), "state": self.state(), "today": date.today().isoformat()}

    def draft(self, body: dict) -> dict:
        """위치, reviewer, 덜 채운 내용. 검토표는 건드리지 않는다."""
        with self.lock:
            state = self.state()
            for key in ("reviewer", "position"):
                if key in body:
                    state[key] = str(body[key])[:100]
            if body.get("review_id") and isinstance(body.get("draft"), dict):
                state["drafts"][str(body["review_id"])] = body["draft"]
            self._write_state(state)
            return {"ok": True}

    def save(self, body: dict) -> dict:
        """형식 검사를 통과한 판정만 반영한다. clear면 사람 칸을 비운다."""
        with self.lock:
            review_id = str(body.get("review_id", ""))
            for sheet in cards.sheets(self.paths):
                rows, raw = _read_sheet(sheet)
                row = next((r for r in rows if r["review_id"] == review_id), None)
                if row:
                    break
            else:
                return {"ok": False, "problems": ["검토표에 없는 review_id"]}
            values = {k: " ".join(str(body.get(k, "")).split()) for k in review.HUMAN}
            if body.get("clear"):
                values = {k: "" for k in review.HUMAN}
            else:
                problems = []
                if not values["verdict"]:
                    problems.append("판정을 고르세요")
                if not values["note"].removeprefix(GA_TAG).strip():
                    problems.append("note를 직접 적으세요")
                if values["verdict"] != "R":
                    values["exclude_reason"] = ""
                if body.get("ga") is True and values["verdict"] in ("V2b", "U") \
                        and not values["note"].startswith(GA_TAG):
                    values["note"] = f"{GA_TAG} {values['note']}"
                problems = problems or review.check_human({"review_id": review_id, **values})
                if problems:
                    return {"ok": False, "problems": problems}
                values["note"] = review.safe_cell(values["note"])  # Excel이 수식으로 읽지 않게
                values["reviewer"] = review.safe_cell(values["reviewer"])
            row.update(values)
            self._backup(sheet, raw)
            self._replace(sheet, rows)
            state = self.state()
            state["drafts"].pop(review_id, None)
            if values["reviewer"]:
                state["reviewer"] = values["reviewer"].strip()
            self._write_state(state)
            return {"ok": True}

    def _backup(self, sheet: Path, raw: bytes) -> None:
        """이번 실행에서 처음 고치기 전의 내용을 남긴다."""
        if sheet.name in self.backed_up:
            return
        folder = self.paths.review / "backups"
        folder.mkdir(exist_ok=True)
        with (folder / f"{sheet.name}.{datetime.now():%Y%m%d-%H%M%S-%f}.bak").open("xb") as f:
            f.write(raw)
        self.backed_up.add(sheet.name)

    def _replace(self, sheet: Path, rows: list) -> None:
        tmp = sheet.with_name(sheet.name + ".tmp")
        with tmp.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=cards.COLUMNS + review.HUMAN)
            writer.writeheader()
            writer.writerows(rows)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, sheet)  # 쓰다가 끊겨도 반쪽 검토표가 남지 않는다


def make_server(paths: Paths, port: int = 8765):
    """이 컴퓨터에서만 접속할 수 있다. 다른 웹 페이지의 요청은 토큰과 Host 검사로 막는다."""
    store, token = Store(paths), secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, data, content="application/json"):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{content}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _local(self) -> bool:
            port = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _handle(self, action):
            try:
                self._send(200, action())
            except Stop as e:
                self._send(409, {"ok": False, "problems": [str(e)]})
            except (OSError, ValueError) as e:
                self._send(500, {"ok": False, "problems": [f"처리하지 못함: {type(e).__name__}"]})

        def do_GET(self):
            if not self._local():
                return self._send(403, {})
            if self.path == "/":
                return self._send(200, PAGE.read_text(encoding="utf-8").replace("{TOKEN}", token).encode(),
                                  "text/html")
            if self.path == "/api/data" and self.headers.get("X-Token") == token:
                return self._handle(store.data)
            self._send(404, {})

        def do_POST(self):
            actions = {"/api/save": store.save, "/api/draft": store.draft}
            if not self._local() or self.headers.get("X-Token") != token or self.path not in actions:
                return self._send(403, {})
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000)))
                assert isinstance(body, dict)
            except (ValueError, AssertionError):
                return self._send(400, {})
            self._handle(lambda: actions[self.path](body))

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.token, server.store = token, store
    return server


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="로컬 검토 화면")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    paths = Paths()
    try:
        judge.check_design(paths)
        if not cards.sheets(paths):
            raise Stop("검토표가 없음")
        server = make_server(paths, args.port)
        server.store.items()  # 시작할 때 검토표와 카드를 검사한다
    except (Stop, OSError) as e:
        print(f"[멈춤] {e}", file=sys.stderr)
        return 2
    print(f"http://127.0.0.1:{server.server_address[1]}/  (끝내기: Ctrl+C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
