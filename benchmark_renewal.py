#!/usr/bin/env python3
"""Reproducible Renewal benchmark: indexed approach vs linear-scan baseline.

Run once per size and mode for clean peak-RSS measurements:
  python benchmark_renewal.py data/1000/renewal --mode indexed --output pilot.jsonl
  python benchmark_renewal.py data/1000/renewal --mode scan --output baseline-pilot.jsonl
"""
import argparse
import ctypes
import io
import json
import math
import os
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from renewal_solver import RenewalEngine, load_jsonl, TABLES


class ScanEngine(RenewalEngine):
    """Naive baseline that filters the complete table on every lookup."""
    def __init__(self, folder):
        raw = {name: load_jsonl(folder, name) for name in TABLES}
        self.tables = raw
        self.tasks = {row['id']: row for row in raw['tasks']}
        self.documents = {row['id']: row for row in raw['documents']}
        self.staff_by_id = defaultdict(dict)
        self.staff_by_email = defaultdict(dict)
        for row in raw['staff']:
            org = row['org']
            self.staff_by_id[org][row['id']] = row
            email = (row.get('email') or '').strip().lower()
            if email:
                self.staff_by_email[org][email] = row

    def rows(self, name, org, room):
        return [r for r in self.tables[name]
                if r.get('org') == org and r.get('room') == room]


def peak_rss_mib():
    if os.name == 'nt':
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ('cb', ctypes.c_ulong), ('PageFaultCount', ctypes.c_ulong),
                ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t),
            ]
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        psapi = ctypes.WinDLL('psapi')
        kernel32 = ctypes.WinDLL('kernel32')
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        ok = psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        if ok:
            return counters.PeakWorkingSetSize / (1024 * 1024)
        return None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports KiB; macOS reports bytes.
        if sys.platform == 'darwin':
            return value / (1024 * 1024)
        return value / 1024
    except Exception:
        return None


def percentile95_ms(samples):
    ordered = sorted(samples)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--mode', choices=('indexed', 'scan'), default='indexed')
    parser.add_argument('--passes', type=int, default=5)
    parser.add_argument('--output', type=Path, help='Write JSONL results here; omit to discard output')
    args = parser.parse_args()
    if args.passes < 1:
        parser.error('--passes must be at least 1')

    started = time.perf_counter()
    engine_cls = RenewalEngine if args.mode == 'indexed' else ScanEngine
    load_started = time.perf_counter()
    engine = engine_cls(args.folder)
    questions = load_jsonl(args.folder, 'questions')
    load_seconds = time.perf_counter() - load_started

    out = args.output.open('w', encoding='utf-8') if args.output else open(os.devnull, 'w', encoding='utf-8')
    try:
        for question in questions:
            result = engine.answer(question)
            out.write(json.dumps(result, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')
    finally:
        out.close()
    total_seconds = time.perf_counter() - started

    # One warm-up, then the specified five (or --passes) measured query passes.
    if questions:
        engine.answer(questions[0])
    samples = []
    for _ in range(args.passes):
        for question in questions:
            t0 = time.perf_counter()
            engine.answer(question)
            samples.append((time.perf_counter() - t0) * 1000)
    rss = peak_rss_mib()
    print(f'mode={args.mode}')
    print(f'questions={len(questions)}')
    print(f'load_and_index_seconds={load_seconds:.6f}')
    print(f'total_run_seconds={total_seconds:.6f}')
    print(f'warm_passes={args.passes}')
    print(f'warm_p95_lookup_ms={percentile95_ms(samples):.6f}' if samples else 'warm_p95_lookup_ms=n/a')
    print(f'warm_mean_lookup_ms={statistics.mean(samples):.6f}' if samples else 'warm_mean_lookup_ms=n/a')
    print(f'peak_rss_mib={rss:.3f}' if rss is not None else 'peak_rss_mib=unavailable')


if __name__ == '__main__':
    main()
