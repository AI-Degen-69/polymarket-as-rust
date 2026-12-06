#!/usr/bin/env python3
"""Recompute each pristine window's gate summary from its tape and compare with the manifest.

`data_guard.py --verify-pristine` proves each file still hashes to the digest
recorded at export, and that every recorded gate value sits inside the pristine
bounds. It never re-reads a tape. This script does: it runs the same
`data_clean_gate.scan()` that the exporter ran, over every registered file, and
reports any window whose six recorded values disagree.

Field mapping, manifest name first:

* `out_of_order`        <- `out_of_order`
* `partial_lines`       <- `partial_lines`
* `head_ms`             <- `head_ms`
* `tail_ms`             <- `tail_ms`
* `max_line_gap_ms`     <- `line_gap_ms`
* `max_book_silence_ms` <- `max_book_silence_ms`

Exit codes: `0` every window matches, `1` at least one mismatch, `2` the guard
or the tape read failed. Read-only: no file is written and no manifest is
touched.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import data_clean_gate as gate
import data_guard as guard

# Manifest field name, then the key emitted by data_clean_gate.scan().
FIELDS: tuple[tuple[str, str], ...] = (
    ("out_of_order", "out_of_order"),
    ("partial_lines", "partial_lines"),
    ("head_ms", "head_ms"),
    ("tail_ms", "tail_ms"),
    ("max_line_gap_ms", "line_gap_ms"),
    ("max_book_silence_ms", "max_book_silence_ms"),
)

FIELD_NAMES: tuple[str, ...] = tuple(name for name, _ in FIELDS)


def recompute_window(path: Path, window: dict[str, Any], *, window_ms: int) -> dict[str, Any]:
    """Re-scan one exported tape and compare its gate values with the manifest entry."""
    scan_window = {
        "slug": window["slug"],
        "start_ts_ms": window["start_ts_ms"],
        "expiry_ts_ms": window["expiry_ts_ms"],
        "window_index": 1,
        "complete": True,
        "reached_expiry": True,
    }
    rows = gate.scan(path, [scan_window], window_ms=window_ms)
    if not rows:
        raise ValueError(f"gate scan returned no row for {path.name}")
    row = rows[0]

    recorded = {name: window["gate"][name] for name in FIELD_NAMES}
    recomputed = {name: row[key] for name, key in FIELDS}
    mismatches = {
        name: {"recorded": recorded[name], "recomputed": recomputed[name]}
        for name in FIELD_NAMES
        if recorded[name] != recomputed[name]
    }
    return {
        "slug": window["slug"],
        "filename": window["filename"],
        "mismatches": mismatches,
    }


def _worker(task: tuple[str, dict[str, Any]]) -> dict[str, Any]:
    path_str, window = task
    return recompute_window(Path(path_str), window, window_ms=guard.WINDOW_SPAN_MS)


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Count checked windows and group mismatches by field."""
    by_field: dict[str, int] = {}
    failing = []
    for result in results:
        if not result["mismatches"]:
            continue
        failing.append(result)
        for name in result["mismatches"]:
            by_field[name] = by_field.get(name, 0) + 1
    return {
        "windows": len(results),
        "mismatched_windows": len(failing),
        "by_field": by_field,
        "failures": failing,
    }


def _report_text(
    summary: dict[str, Any],
    *,
    pristine_dir: Path,
    total_bytes: int,
    workers: int,
    elapsed_s: float,
    max_report: int,
) -> str:
    lines = [
        f"[verify-gates] dir: {pristine_dir}",
        (
            f"[verify-gates] {summary['windows']} windows, "
            f"{total_bytes / 1e9:.1f} GB, {workers} worker(s), {elapsed_s:.1f}s"
        ),
    ]
    failures = summary["failures"]
    for failure in failures[:max_report]:
        for name, values in failure["mismatches"].items():
            lines.append(
                f"[verify-gates] MISMATCH {failure['slug']} {name}: "
                f"recorded={values['recorded']} recomputed={values['recomputed']}"
            )
    if len(failures) > max_report:
        lines.append(
            f"[verify-gates] ... {len(failures) - max_report} more mismatching window(s) not shown"
        )
    if failures:
        detail = ", ".join(f"{name}={count}" for name, count in sorted(summary["by_field"].items()))
        lines.append(
            f"[verify-gates] FAIL: {summary['mismatched_windows']} of "
            f"{summary['windows']} windows disagree with manifest.json ({detail})"
        )
    else:
        lines.append(
            f"[verify-gates] OK: {summary['windows']} windows recomputed, "
            "all six gate fields match manifest.json"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Recompute pristine gate values from the tapes and diff them against manifest.json."
    )
    ap.add_argument("--pristine-dir", type=Path, default=None, help="Override the pristine directory.")
    ap.add_argument(
        "--workers",
        type=int,
        default=min(8, os.cpu_count() or 1),
        help="Parallel worker processes (default: min(8, cpu count)).",
    )
    ap.add_argument("--json", action="store_true", help="Print a JSON report instead of text.")
    ap.add_argument("--no-progress", action="store_true", help="Suppress progress lines on stderr.")
    ap.add_argument(
        "--max-report",
        type=int,
        default=25,
        help="Maximum mismatching windows listed in text mode (default: 25).",
    )
    args = ap.parse_args(argv)

    pristine_dir = args.pristine_dir or guard.resolve_data_path("data/pristine")
    try:
        manifest = guard.load_pristine_manifest(pristine_dir / "manifest.json")
    except guard.DatasetGuardError as exc:
        print(f"[verify-gates] ERROR: {exc}", file=sys.stderr)
        return 2

    windows = manifest["windows_by_slug"]
    tasks = [
        (str(pristine_dir / entry["filename"]), entry)
        for _, entry in sorted(windows.items())
    ]
    total_bytes = sum(int(entry["byte_size"]) for entry in windows.values())
    total = len(tasks)
    workers = max(1, args.workers)

    if not args.no_progress:
        print(
            f"[verify-gates] recomputing {total} windows "
            f"({total_bytes / 1e9:.1f} GB) with {workers} worker(s)",
            file=sys.stderr,
            flush=True,
        )

    started = time.monotonic()
    results: list[dict[str, Any]] = []
    step = max(1, total // 10)
    try:
        if workers == 1:
            for index, task in enumerate(tasks, start=1):
                results.append(_worker(task))
                if not args.no_progress and (index % step == 0 or index == total):
                    print(f"[verify-gates] {index}/{total}", file=sys.stderr, flush=True)
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_worker, task) for task in tasks]
                for index, future in enumerate(as_completed(futures), start=1):
                    results.append(future.result())
                    if not args.no_progress and (index % step == 0 or index == total):
                        print(f"[verify-gates] {index}/{total}", file=sys.stderr, flush=True)
    except (OSError, ValueError) as exc:
        print(f"[verify-gates] ERROR: {exc}", file=sys.stderr)
        return 2

    elapsed_s = time.monotonic() - started
    summary = summarize(results)

    if args.json:
        payload = {
            "pristine_dir": str(pristine_dir),
            "workers": workers,
            "elapsed_s": round(elapsed_s, 1),
            "windows": summary["windows"],
            "mismatched_windows": summary["mismatched_windows"],
            "by_field": summary["by_field"],
            "failures": summary["failures"],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(
            _report_text(
                summary,
                pristine_dir=pristine_dir,
                total_bytes=total_bytes,
                workers=workers,
                elapsed_s=elapsed_s,
                max_report=max(0, args.max_report),
            )
        )

    return 1 if summary["mismatched_windows"] else 0


if __name__ == "__main__":
    sys.exit(main())
