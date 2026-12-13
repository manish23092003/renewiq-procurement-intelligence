#!/usr/bin/env python3
"""Reproducible benchmark comparing scan, original indexed, and hardened engines.

Measures all six required metrics in isolated per-mode subprocesses so peak RSS
and caches are uncontaminated:
  1. Complete input loading
  2. Index construction
  3. Full output generation (answer + JSON serialization)
  4. Warm lookup p95 (5 passes after warm-up, ceil(0.95 * N) rule)
  5. Process peak RSS (MiB)
  6. Cost of answering the same question after one record changes
     (both incremental ``apply_record`` and cold single-question reload)
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import benchmark_renewal
import renewal_solver
import renewal_solver_hardened


def peak_rss_mib() -> float | None:
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        psapi = ctypes.WinDLL("psapi")
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.c_ulong,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        ok = psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        if ok:
            return counters.PeakWorkingSetSize / (1024 * 1024)
        return None
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return value / (1024 * 1024)
        return value / 1024
    except Exception:
        return None


def percentile95_ms(samples: list[float]) -> float:
    ordered = sorted(samples)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def _make_engine(mode: str, folder: Path):
    """Instantiate the requested engine while timing pure JSONL load vs index build."""
    load_elapsed = 0.0

    if mode == "hardened":
        orig_load = renewal_solver_hardened.load_jsonl

        def timed_load(f: Path, name: str):
            nonlocal load_elapsed
            t0 = time.perf_counter()
            rows = orig_load(f, name)
            load_elapsed += time.perf_counter() - t0
            return rows

        renewal_solver_hardened.load_jsonl = timed_load
        try:
            t_start = time.perf_counter()
            engine = renewal_solver_hardened.HardenedRenewalEngine(folder)
            questions = timed_load(folder, "questions")
            total_init = time.perf_counter() - t_start
        finally:
            renewal_solver_hardened.load_jsonl = orig_load
    else:
        orig_load = renewal_solver.load_jsonl
        orig_bench_load = benchmark_renewal.load_jsonl

        def timed_load(f: Path, name: str):
            nonlocal load_elapsed
            t0 = time.perf_counter()
            rows = orig_load(f, name)
            load_elapsed += time.perf_counter() - t0
            return rows

        renewal_solver.load_jsonl = timed_load
        benchmark_renewal.load_jsonl = timed_load
        engine_cls = (
            renewal_solver.RenewalEngine if mode == "original" else benchmark_renewal.ScanEngine
        )
        try:
            t_start = time.perf_counter()
            engine = engine_cls(folder)
            questions = timed_load(folder, "questions")
            total_init = time.perf_counter() - t_start
        finally:
            renewal_solver.load_jsonl = orig_load
            benchmark_renewal.load_jsonl = orig_bench_load

    index_elapsed = max(0.0, total_init - load_elapsed)
    return engine, questions, load_elapsed, index_elapsed


def run_single(mode: str, folder: Path, passes: int, update_trials: int) -> dict[str, Any]:
    total_started = time.perf_counter()
    engine, questions, load_s, index_s = _make_engine(mode, folder)

    output_started = time.perf_counter()
    with open(os.devnull, "w", encoding="utf-8") as devnull:
        for question in questions:
            result = engine.answer(question)
            devnull.write(
                json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                + "\n"
            )
    output_s = time.perf_counter() - output_started
    total_s = time.perf_counter() - total_started

    # Warm-up, then measured lookup passes.
    if questions:
        engine.answer(questions[0])
    samples: list[float] = []
    for _ in range(passes):
        for question in questions:
            t0 = time.perf_counter()
            engine.answer(question)
            samples.append((time.perf_counter() - t0) * 1000.0)

    # Measure cost of answering the opening question after one new mail record arrives.
    target_q = questions[0]
    target_task = engine.tasks[target_q["task"]]
    sample_event = {
        "id": "xbench_update_event",
        "org": target_task["org"],
        "room": target_task["room"],
        "at": target_q["at"],
        "thread": "mbench",
        "sender": "bench@tamarind.example",
        "to": "bench@copperleaf.example",
        "subject": "Update",
        "body": "Status check",
        "files": [],
        "delivery": "delivered",
    }

    incremental_update_ms: float | None = None
    if mode == "hardened":
        inc_samples: list[float] = []
        for i in range(update_trials):
            ev = dict(sample_event, id=f"xbench_inc_{i}")
            t0 = time.perf_counter()
            engine.apply_record("mail", ev)
            engine.answer(target_q)
            inc_samples.append((time.perf_counter() - t0) * 1000.0)
        incremental_update_ms = statistics.mean(inc_samples)
    elif mode == "scan":
        # Append one row in memory to scan table and re-answer target question.
        scan_samples: list[float] = []
        for i in range(update_trials):
            ev = dict(sample_event, id=f"xbench_scan_{i}")
            t0 = time.perf_counter()
            engine.tables["mail"].append(ev)
            engine.answer(target_q)
            scan_samples.append((time.perf_counter() - t0) * 1000.0)
        incremental_update_ms = statistics.mean(scan_samples)

    # Capture peak RSS of the single active engine run before cold-reload check.
    rss = peak_rss_mib()
    del engine, questions

    # Cold single-question reload cost (re-read + index + answer target_q).
    cold_t0 = time.perf_counter()
    cold_eng, cold_questions, _, _ = _make_engine(mode, folder)
    cold_eng.answer(cold_questions[0])
    cold_reload_single_q_ms = (time.perf_counter() - cold_t0) * 1000.0
    questions_count = len(cold_questions)
    return {
        "mode": mode,
        "dataset": str(folder),
        "questions": questions_count,
        "input_load_seconds": round(load_s, 6),
        "index_build_seconds": round(index_s, 6),
        "output_gen_seconds": round(output_s, 6),
        "total_run_seconds": round(total_s, 6),
        "warm_p95_lookup_ms": round(percentile95_ms(samples), 6) if samples else None,
        "warm_mean_lookup_ms": round(statistics.mean(samples), 6) if samples else None,
        "peak_rss_mib": round(rss, 3) if rss is not None else None,
        "incremental_update_plus_query_ms": (
            round(incremental_update_ms, 6) if incremental_update_ms is not None else None
        ),
        "cold_reload_single_query_ms": round(cold_reload_single_q_ms, 6),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--worker",
        nargs=2,
        metavar=("MODE", "FOLDER"),
        help="Internal worker mode for isolated subprocess measurement",
    )
    parser.add_argument("--passes", type=int, default=5)
    parser.add_argument("--update-trials", type=int, default=50)
    args = parser.parse_args()

    if args.worker:
        mode, folder_str = args.worker
        metrics = run_single(mode, Path(folder_str), args.passes, args.update_trials)
        print(json.dumps(metrics))
        return 0

    datasets = [
        ("1000", Path("Renewal/data/1000/renewal")),
        ("10000", Path("Renewal/data/10000/renewal")),
    ]
    modes = ("scan", "original", "hardened")
    results: list[dict[str, Any]] = []
    for label, folder in datasets:
        for mode in modes:
            proc = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--worker",
                    mode,
                    str(folder),
                    "--passes",
                    str(args.passes),
                    "--update-trials",
                    str(args.update_trials),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            row = json.loads(proc.stdout.strip())
            row["size"] = label
            results.append(row)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
