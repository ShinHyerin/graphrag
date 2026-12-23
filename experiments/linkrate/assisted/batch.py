"""토큰 수 계산(M2)과 Batch 실행(M3). API를 부르는 곳은 이 파일뿐이다.

응답은 한 번만 저장하고 덮어쓰지 않는다. 같은 요청을 같은 회차에 두 번 보내 이중 과금하지 않는다.

지출 상한은 '확정 비용 + 결과를 못 받은 요청의 최악 비용 + 새 묶음의 최악 비용'으로 지킨다.
한 번에 한 묶음만 보내고, 받은 뒤에 예약액이 실제 비용으로 바뀐다.
"""
from __future__ import annotations

import json
from pathlib import Path

from src.ingestion.store import RawStore, now_iso, sha256

from ..config import Paths, Stop
from . import judge

# 2026-12-23 공식 문서: 10만 토큰 이하 $0.10 / $0.50 (백만 토큰당), Batch는 절반
INPUT_PRICE = 0.05 / 1_000_000
OUTPUT_PRICE = 0.25 / 1_000_000
EXPECTED_OUTPUT = 1500    # 설계 6절의 가정. 실제 값은 usage로 기록한다
BUDGET = 1.0              # 지출 상한(달러)
INPUT_MARGIN = 1.05       # count_tokens는 추정치라 최악 비용에는 여유를 둔다
CANARY_PAIRS = 15         # 첫 묶음: 크기가 고르게 퍼진 15쌍 × 2회
CANARY_AVG_OUTPUT = 4000  # 첫 묶음의 평균 출력이 이보다 크면 더 보내지 않는다
ROUNDS = ("main", "retry")


def folder(paths: Paths) -> Path:
    return paths.raw / "model"


def _load(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def count(paths: Paths, client) -> dict:
    """요청마다 입력 토큰을 센다. 과금되지 않는다."""
    path = folder(paths) / "tokens.json"
    known = _load(path, {})
    for review_id, request in judge.requests(paths).items():
        key = judge.digest(request)
        if known.get(review_id, {}).get("request") == key:
            continue
        tokens = client.messages.count_tokens(
            **{k: request[k] for k in ("model", "system", "messages", "output_config")}).input_tokens
        known[review_id] = {"request": key, "input_tokens": tokens}
        _save(path, known)
    return estimate(paths)


def worst(input_tokens: int) -> float:
    """요청 하나가 낼 수 있는 가장 큰 비용."""
    return input_tokens * INPUT_MARGIN * INPUT_PRICE + judge.MAX_TOKENS * OUTPUT_PRICE


def estimate(paths: Paths) -> dict:
    known = _load(folder(paths) / "tokens.json", {})
    sent = [v["input_tokens"] for v in known.values() if v["input_tokens"] <= judge.TOKEN_LIMIT]
    calls = len(sent) * len(judge.RUNS)
    total = sum(sent) * len(judge.RUNS)
    return {"pairs": len(known), "over_limit": len(known) - len(sent), "calls": calls,
            "input_tokens": total, "max_input_tokens": max(sent, default=0),
            "estimated_usd": round(total * INPUT_PRICE + calls * EXPECTED_OUTPUT * OUTPUT_PRICE, 4),
            "worst_case_usd": round(sum(map(worst, sent)) * len(judge.RUNS), 4),
            "spent_usd": round(spent(paths), 4), "reserved_usd": round(reserved(paths), 4),
            "budget_usd": BUDGET}


def cost(usage: dict) -> float:
    inputs = sum(usage.get(k) or 0 for k in
                 ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return inputs * INPUT_PRICE + (usage.get("output_tokens") or 0) * OUTPUT_PRICE


def spent(paths: Paths) -> float:
    return sum(cost(json.loads(p.read_text(encoding="utf-8"))["message"].get("usage") or {})
               for r in ROUNDS for p in (folder(paths) / "responses" / r).glob("*.json"))


def _response(paths: Paths, name: str, custom_id: str):
    return _load(folder(paths) / "responses" / name / f"{custom_id}.json")


def records(paths: Paths) -> list:
    """[(경로, 보낸 묶음의 기록)] 보낸 순서."""
    return [(p, _load(p)) for p in sorted((folder(paths) / "batches").glob("*.json"))]


def reserved(paths: Paths) -> float:
    """보냈지만 결과를 저장하지 못한 요청의 최악 비용. 전송이 끊겨 모르는 것도 여기에 남는다."""
    return sum(item["reserve"] for _, record in records(paths) for custom_id, item in record["requests"].items()
               if _response(paths, record["round"], custom_id) is None)


def _sizes(paths: Paths, requests: dict) -> dict:
    known = _load(folder(paths) / "tokens.json", {})
    for review_id, request in requests.items():
        if known.get(review_id, {}).get("request") != judge.digest(request):
            raise Stop("토큰 수를 센 뒤 요청이 달라졌거나 세지 않음. count를 다시 실행")
    return {review_id: known[review_id]["input_tokens"] for review_id in requests}


def _need_retry(paths: Paths, custom_id: str, files: list) -> bool:
    stored = _response(paths, "main", custom_id)
    return stored is None or stored["type"] != "succeeded" or judge.parse(stored["message"], files) is None


def _pending(paths: Paths, name: str, requests: dict, sizes: dict) -> list:
    """[(custom_id, review_id)] 이 회차에 아직 보내지 않은 요청."""
    done = {r: {c for _, rec in records(paths) if rec["round"] == r for c in rec["requests"]} for r in ROUNDS}
    ids = [i for i in requests if sizes[i] <= judge.TOKEN_LIMIT]
    every = [(f"{i}_r{run}", i) for i in ids for run in judge.RUNS]
    if name == "main":
        return [(c, i) for c, i in every if c not in done["main"]]
    if any(c not in done["main"] for c, _ in every):
        raise Stop("본 실행에서 아직 보내지 않은 요청이 있음. 다시 보내기는 그 뒤에 한다")
    rows = {r["review_id"]: r for r in judge.pairs(paths)}
    files = {}
    result = []
    for c, i in every:
        if c in done["retry"]:
            continue
        if i not in files:
            files[i] = judge.material(paths, rows[i])[1]
        if _need_retry(paths, c, files[i]):
            result.append((c, i))
    return result


def _canary(pending: list, sizes: dict) -> list:
    """가장 작은 것부터 가장 큰 것까지 고르게 고른 쌍. 큰 입력의 출력 길이도 먼저 본다."""
    ids = sorted({i for _, i in pending}, key=lambda i: (sizes[i], i))
    if len(ids) > CANARY_PAIRS:
        ids = [ids[round(k * (len(ids) - 1) / (CANARY_PAIRS - 1))] for k in range(CANARY_PAIRS)]
    return [(c, i) for c, i in pending if i in set(ids)]


def submit(paths: Paths, client, name: str, approved: bool) -> dict:
    """다음 묶음 하나를 보낸다. name은 main 또는 retry. 비용 승인 표시 없이는 보내지 않는다."""
    if not approved:
        raise Stop("과금되는 실행이다. 승인받은 뒤 --approve-cost를 붙인다")
    manifest = paths.root / "data" / "manifests" / "linkrate_assisted_prompt.sha256"
    if not manifest.exists() or manifest.read_text(encoding="utf-8").split()[0] != sha256(judge.PROMPT.read_bytes()):
        raise Stop("프롬프트 해시가 고정되지 않았거나 다름")
    sent = records(paths)
    for path, record in sent:
        if not record["fetched"]:
            raise Stop(f"결과를 받지 않은 묶음이 있음: {path.name}. fetch를 먼저 한다. "
                       "batch_id가 없으면 전송이 끊긴 것이니 콘솔에서 확인하고 다시 보내지 않는다")
    canary = [r for _, r in sent if r["canary"]]
    if canary:
        average = canary[0].get("average_output")
        if average is None or average > CANARY_AVG_OUTPUT:
            raise Stop(f"첫 묶음의 평균 출력이 {average}. 기준 {CANARY_AVG_OUTPUT}을 넘거나 성공이 없어 멈춤")
    requests = judge.requests(paths)
    sizes = _sizes(paths, requests)
    pending = _pending(paths, name, requests, sizes)
    if not pending:
        raise Stop("보낼 요청이 없음")
    committed = spent(paths) + reserved(paths)
    wanted, extra = [], 0.0
    for custom_id, review_id in (pending if canary else _canary(pending, sizes)):
        amount = worst(sizes[review_id])
        if committed + extra + amount > BUDGET:
            break
        wanted.append((custom_id, review_id, amount))
        extra += amount
    if not wanted or (not canary and len(wanted) < len(_canary(pending, sizes))):
        raise Stop(f"지출 상한 ${BUDGET}에 걸려 보내지 않음: 확정·예약 {committed:.3f}, 남은 요청 {len(pending)}건. "
                   "남은 건을 U로 처리하지 않는다")
    path = folder(paths) / "batches" / f"{len(sent) + 1:03d}.json"
    record = {"round": name, "canary": not canary, "created_at": now_iso(), "batch_id": None, "fetched": False,
              "prompt": sha256(judge.PROMPT.read_bytes()),
              "requests": {c: {"digest": judge.digest(requests[i]), "reserve": a} for c, i, a in wanted}}
    _save(path, record)  # 보내기 전에 남긴다. 중간에 끊겨도 다시 보내지 않게 한다
    store = RawStore(folder(paths))
    for custom_id, review_id, _ in wanted:
        store.save(f"requests/{name}/{custom_id}.json",
                   json.dumps(requests[review_id], ensure_ascii=False).encode(), {})
    batch = client.messages.batches.create(
        requests=[{"custom_id": c, "params": requests[i]} for c, i, _ in wanted])
    _save(path, {**record, "batch_id": batch.id})
    return {"batch_id": batch.id, "sent": len(wanted), "not_yet_sent": len(pending) - len(wanted),
            "canary": not canary, "worst_case_total_usd": round(committed + extra, 4)}


def fetch(paths: Paths, client) -> dict:
    """결과를 안 받은 묶음의 응답을 저장한다. 끝나지 않았으면 상태만 돌려준다."""
    waiting = [(p, r) for p, r in records(paths) if not r["fetched"]]
    if not waiting:
        raise Stop("받을 묶음이 없음")
    path, record = waiting[0]
    if not record["batch_id"]:
        raise Stop(f"전송이 끊긴 묶음: {path.name}. 콘솔에서 확인한다. 예약액은 그대로 둔다")
    batch = client.messages.batches.retrieve(record["batch_id"])
    if batch.processing_status != "ended":
        return {"status": batch.processing_status}
    name = record["round"]
    for item in client.messages.batches.results(record["batch_id"]):
        stored = {"type": item.result.type,
                  "message": item.result.message.model_dump(mode="json") if item.result.type == "succeeded" else {}}
        target = folder(paths) / "responses" / name / f"{item.custom_id}.json"
        if not target.exists():
            _save(target, stored)
    # 판정의 분포는 읽지도 출력하지도 않는다. 사용량과 종료 사유만 본다
    stored = [_response(paths, name, c) for c in record["requests"]]
    good = [s["message"] for s in stored if s and s["type"] == "succeeded"]
    outputs = [(m.get("usage") or {}).get("output_tokens") or 0 for m in good]
    reasons = {}
    for message in good:
        reasons[message.get("stop_reason")] = reasons.get(message.get("stop_reason"), 0) + 1
    missing = sum(s is None for s in stored)
    average = round(sum(outputs) / len(outputs)) if outputs else None
    _save(path, {**record, "fetched": not missing, "average_output": average})
    return {"status": "ended", "round": name, "responses": len(stored) - missing, "missing": missing,
            "failed": len(stored) - missing - len(good), "stop_reasons": reasons,
            "average_output": average, "max_output": max(outputs, default=None),
            "spent_usd": round(spent(paths), 4), "reserved_usd": round(reserved(paths), 4)}


def judgments(paths: Paths) -> dict:
    """{review_id: [1회 판정, 2회 판정]}. 다시 보낼 것이 남았으면 멈춘다."""
    sizes = {k: v["input_tokens"] for k, v in (_load(folder(paths) / "tokens.json") or {}).items()}
    result, waiting = {}, []
    for row in judge.pairs(paths):
        review_id = row["review_id"]
        if review_id not in sizes:
            raise Stop(f"토큰 수를 세지 않은 쌍: {review_id}")
        if sizes[review_id] > judge.TOKEN_LIMIT:
            result[review_id] = [judge._failed("입력 초과") for _ in judge.RUNS]
            continue
        files = judge.material(paths, row)[1]
        runs = []
        for run in judge.RUNS:
            parsed = None
            for name in ROUNDS:
                stored = _response(paths, name, f"{review_id}_r{run}")
                if stored and stored["type"] == "succeeded":
                    parsed = judge.parse(stored["message"], files)
                if parsed:
                    break
            if parsed is None:
                if _response(paths, "retry", f"{review_id}_r{run}") is None:
                    waiting.append(f"{review_id}_r{run}")
                parsed = judge._failed("응답 실패")
            runs.append(parsed)
        result[review_id] = runs
    if waiting:
        raise Stop(f"받지 않았거나 한 번 다시 보내야 하는 응답 {len(waiting)}건")
    return result
