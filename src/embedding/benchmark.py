"""BGE-M3 실행 가능성 실측.

실행: python -m src.embedding.benchmark
설정마다 별도 프로세스를 띄운다. 프로세스가 끝난 뒤 GPU·RAM이 돌아오는지 보기 위해서다.
입력은 여기서 만든 문장만 쓴다. 평가 문항과 gold 정보는 읽지 않는다.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from src.embedding import bge_m3

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "experiments" / "embedding_benchmark"
LENGTHS = [128, 512, 1024]
# 설정: (이름, 장치, 정밀도, 배치 후보, 준비 운동 횟수, 측정 횟수)
# 노트북 GPU는 짧은 작업에서 클럭이 오르내려 시간이 크게 흔들리므로 GPU는 여러 번 잰다.
CONFIGS = [
    ("cuda_fp16", "cuda", "fp16", [1, 2, 4, 8, 16, 32], 3, 20),
    ("cuda_fp32", "cuda", "fp32", [1, 4], 3, 20),
    ("cpu_fp32", "cpu", "fp32", [1, 4], 1, 3),
]
# Windows는 VRAM이 모자라면 공유 메모리로 넘겨 매우 느려진다. 그 전에 OOM이 나게 상한을 둔다.
VRAM_FRACTION = 0.9
VRAM_SAFE_RATIO = 0.8
MIN_HOST_AVAILABLE_MB = 1200

SAMPLE_TEXT = (
    "A network proxy watches the API server and writes forwarding rules on each node. "
    "The maintainers discussed when a new rule backend should become the default and how to warn users. "
    "노드의 프록시는 서비스 주소를 뒤의 파드로 연결하는 규칙을 만든다. "
    "Release notes record what changed, and older clusters may need a newer kernel before upgrading. "
)


def exact_length_ids(body: list[int], bos: int, eos: int, length: int, offset: int = 0) -> list[int]:
    """특수 토큰까지 합쳐 정확히 length개인 입력. offset으로 행마다 내용을 다르게 한다."""
    need = length - 2
    repeated = body * ((offset + need) // len(body) + 1)
    return [bos, *repeated[offset:offset + need], eos]


def next_batch_allowed(base_mb: float, peak_mb: float, batch: int, next_batch: int, total_mb: float) -> bool:
    """활성 메모리가 배치에 비례한다고 보고, 다음 배치가 안전 범위 안일 때만 늘린다."""
    predicted = base_mb + (peak_mb - base_mb) * next_batch / batch
    return predicted <= total_mb * VRAM_SAFE_RATIO


def proc_mb(key: str, path: str = "/proc/self/status") -> float:
    for line in Path(path).read_text().splitlines():
        if line.startswith(key + ":"):
            return round(int(line.split()[1]) / 1024, 1)
    raise KeyError(key)


def host_available_mb() -> float:
    return proc_mb("MemAvailable", "/proc/meminfo")


def gpu_used_mb() -> float | None:
    """장치 전체 사용량(다른 프로그램 포함). PyTorch 통계에는 안 잡히는 CUDA 컨텍스트도 보인다."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=30, check=True).stdout
        return float(out.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def host_state() -> dict:
    swap = proc_mb("SwapTotal", "/proc/meminfo") - proc_mb("SwapFree", "/proc/meminfo")
    return {"gpu_used_mb": gpu_used_mb(), "host_available_mb": host_available_mb(), "swap_used_mb": round(swap, 1)}


def mb(n: int) -> float:
    return round(n / 2**20, 1)


def worker(name: str, device: str, dtype: str, batches: list[int], warmup: int, repeats: int) -> dict:
    result: dict = {"name": name, "device": device, "dtype": dtype, "warmup": warmup, "repeats": repeats}
    result["rss_start_mb"] = proc_mb("VmRSS")

    import torch

    cuda = device == "cuda"
    if cuda:
        if not torch.cuda.is_available():
            raise SystemExit("CUDA를 쓸 수 없습니다")
        torch.cuda.set_per_process_memory_fraction(VRAM_FRACTION)
    result["torch_threads"] = torch.get_num_threads()

    path = bge_m3.model_dir()
    started = time.perf_counter()
    import sentence_transformers  # noqa: F401  라이브러리 import 시간을 모델 로딩 시간과 나눈다
    result["import_seconds"] = round(time.perf_counter() - started, 2)
    started = time.perf_counter()
    model = bge_m3.BgeM3(path, device=device, dtype=dtype)
    result["load_seconds"] = round(time.perf_counter() - started, 2)
    param = next(model.backbone.parameters())
    result["param_device"] = str(param.device)
    result["param_dtype"] = str(param.dtype)
    del param  # 붙잡고 있으면 임베딩 층이 해제되지 않아 반환량이 틀리게 나온다
    result["after_load"] = {"rss_mb": proc_mb("VmRSS"), "rss_peak_mb": proc_mb("VmHWM"),
                            "host_available_mb": host_available_mb()}
    total_mb = base_mb = 0.0
    if cuda:
        torch.cuda.synchronize()
        total_mb = mb(torch.cuda.get_device_properties(0).total_memory)
        base_mb = mb(torch.cuda.memory_allocated())
        result["after_load"].update(gpu_total_mb=total_mb, allocated_mb=base_mb,
                                    reserved_mb=mb(torch.cuda.memory_reserved()), gpu_used_mb=gpu_used_mb())

    # 기능 확인: 차원, 정규화, sparse, sentence-transformers 공식 경로와 일치하는지
    texts = [SAMPLE_TEXT, "kube-proxy iptables nftables 기본값"]
    dense, sparse = model.encode(texts)
    reference = torch.from_numpy(model.st.encode(texts, batch_size=2)).float()
    result["checks"] = {
        "dense_dim": dense.shape[1],
        "dense_norms": [round(v, 6) for v in dense.norm(dim=-1).tolist()],
        "st_modules": [type(m).__name__ for m in model.st],
        "cosine_with_st_encode": [round(v, 6) for v in
                                  torch.nn.functional.cosine_similarity(dense, reference).tolist()],
        "st_output_norms": [round(v, 6) for v in reference.norm(dim=-1).tolist()],
        "sparse_nonzero": [len(s) for s in sparse],
        "sparse_max_weight": round(max(max(s.values()) for s in sparse), 4),
        "sparse_top_tokens": [[model.tokenizer.convert_ids_to_tokens(i), round(w, 4)]
                              for i, w in sorted(sparse[1].items(), key=lambda kv: -kv[1])[:5]],
    }
    # 설정 간 비교용 벡터
    result["sample_dense"] = dense.tolist()
    result["sample_sparse"] = [{str(k): v for k, v in s.items()} for s in sparse]

    tok = model.tokenizer
    body = tok(SAMPLE_TEXT, add_special_tokens=False)["input_ids"]
    result["runs"] = []
    for length in LENGTHS:
        for index, batch in enumerate(batches):
            ids = torch.tensor([exact_length_ids(body, tok.cls_token_id, tok.eos_token_id, length, i * 7)
                                for i in range(batch)], device=device)
            mask = torch.ones_like(ids)
            run = {"length": length, "batch": batch}
            result["runs"].append(run)
            try:
                if cuda:
                    torch.cuda.empty_cache()
                    torch.cuda.reset_peak_memory_stats()
                times = []
                for i in range(warmup + repeats):  # 준비 운동 결과는 버린다
                    started = time.perf_counter()
                    out_dense, weights = model.forward(ids, mask)
                    model.sparse_dicts(ids, weights)
                    out_dense = out_dense.cpu()
                    if cuda:
                        torch.cuda.synchronize()
                    if i >= warmup:
                        times.append(time.perf_counter() - started)
                median = statistics.median(times)
                run.update(status="ok", median_ms=round(median * 1000, 1), min_ms=round(min(times) * 1000, 1),
                           max_ms=round(max(times) * 1000, 1), tokens_per_s=round(length * batch / median),
                           rss_mb=proc_mb("VmRSS"), host_available_mb=host_available_mb())
                del out_dense, weights
                if cuda:
                    run.update(peak_allocated_mb=mb(torch.cuda.max_memory_allocated()),
                               peak_reserved_mb=mb(torch.cuda.max_memory_reserved()), gpu_used_mb=gpu_used_mb())
            except torch.OutOfMemoryError as error:
                run.update(status="oom", error=str(error).splitlines()[0][:200])
                break  # 같은 길이에서 더 큰 배치는 시도하지 않는다
            finally:
                del ids, mask
            if index + 1 < len(batches):
                nxt = batches[index + 1]
                if cuda and not next_batch_allowed(base_mb, run["peak_allocated_mb"], batch, nxt, total_mb):
                    result["runs"].append({"length": length, "batch": nxt, "status": "skipped_vram_guard"})
                    break
                if host_available_mb() < MIN_HOST_AVAILABLE_MB:
                    result["runs"].append({"length": length, "batch": nxt, "status": "skipped_host_ram_guard"})
                    break

    result["rss_peak_mb"] = proc_mb("VmHWM")
    # 같은 프로세스 안에서 모델을 버렸을 때 얼마나 돌아오는지
    before = {"rss_mb": proc_mb("VmRSS")}
    if cuda:
        before.update(allocated_mb=mb(torch.cuda.memory_allocated()), gpu_used_mb=gpu_used_mb())
    del model
    gc.collect()
    after = {}
    if cuda:
        torch.cuda.empty_cache()
        after.update(allocated_mb=mb(torch.cuda.memory_allocated()), reserved_mb=mb(torch.cuda.memory_reserved()),
                     gpu_used_mb=gpu_used_mb())
    after["rss_mb"] = proc_mb("VmRSS")
    result["release_in_process"] = {"before": before, "after": after}
    return result


def versions() -> dict:
    from importlib.metadata import version

    import torch

    out = {name: version(name) for name in
           ["torch", "transformers", "sentence-transformers", "huggingface-hub", "numpy", "bm25s", "pytest"]}
    out["python"] = sys.version.split()[0]
    out["torch_cuda"] = torch.version.cuda
    out["cudnn"] = torch.backends.cudnn.version()
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        out["gpu"] = props.name
        out["gpu_capability"] = "%d.%d" % torch.cuda.get_device_capability(0)
        out["gpu_arch_list"] = torch.cuda.get_arch_list()
    return out


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))  # 두 벡터는 이미 정규화돼 있다


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", help="내부용: CONFIGS의 이름")
    parser.add_argument("--worker-out", help="내부용")
    args = parser.parse_args()

    if args.worker:
        config = next(c for c in CONFIGS if c[0] == args.worker)
        Path(args.worker_out).write_text(json.dumps(worker(*config)), encoding="utf-8")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = {"started_at": stamp, "model": bge_m3.MODEL_ID, "revision": bge_m3.REVISION,
              "versions": versions(), "lengths": LENGTHS, "configs": {}}
    # 실측 중에는 네트워크를 쓰지 않는다 (자동 변환 요청·텔레메트리 차단)
    env = dict(os.environ, HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    for name, device, *_ in CONFIGS:
        part = OUT_DIR / f".{stamp}_{name}.json"
        baseline = host_state()
        print(f"[{name}] 시작 {baseline}", flush=True)
        proc = subprocess.run([sys.executable, "-m", "src.embedding.benchmark",
                               "--worker", name, "--worker-out", str(part)], cwd=ROOT, env=env)
        time.sleep(5)
        after = host_state()
        entry = json.loads(part.read_text()) if proc.returncode == 0 else {"error": f"exit {proc.returncode}"}
        entry["process_baseline"], entry["process_after_exit"] = baseline, after
        report["configs"][name] = entry
        part.unlink(missing_ok=True)
        print(f"[{name}] 종료 code={proc.returncode} {after}", flush=True)

    ok = {k: v for k, v in report["configs"].items() if "sample_dense" in v}
    if "cuda_fp16" in ok:
        base = ok["cuda_fp16"]
        report["agreement_with_cuda_fp16"] = {
            name: {"dense_cosine": [round(cosine(a, b), 6) for a, b in zip(base["sample_dense"], v["sample_dense"])],
                   "sparse_same_tokens": [set(a) == set(b) for a, b in zip(base["sample_sparse"], v["sample_sparse"])],
                   "sparse_max_abs_diff": round(max(abs(a.get(k, 0) - b.get(k, 0))
                                                    for a, b in zip(base["sample_sparse"], v["sample_sparse"])
                                                    for k in set(a) | set(b)), 5)}
            for name, v in ok.items() if name != "cuda_fp16"}
    for entry in report["configs"].values():
        entry.pop("sample_dense", None)
        entry.pop("sample_sparse", None)
    target = OUT_DIR / f"bge_m3_{stamp}.json"
    with target.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("결과:", target.relative_to(ROOT))


if __name__ == "__main__":
    main()
