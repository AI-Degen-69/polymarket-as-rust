#!/usr/bin/env python3
"""Inventory data/raw/, data/pristine/, and data/quarantine/ without touching Holdout.

Hard safety invariant: never opens, reads, lists, or hashes anything inside
`data/holdout-sealed/`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import data_guard as guard


def _summarize_dir(directory: Path) -> dict[str, Any]:
    guard.assert_not_holdout(directory)
    if not directory.is_dir():
        return {"exists": False, "file_count": 0, "total_bytes": 0, "files": []}
    files = sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and p.name.endswith(".jsonl")
    )
    total_bytes = sum(p.stat().st_size for p in files)
    return {
        "exists": True,
        "file_count": len(files),
        "total_bytes": total_bytes,
        "files": [p.name for p in files],
    }


def build_inventory(data_dir: Path, *, interval: str = "5m") -> dict[str, Any]:
    """Summarize raw, pristine, and quarantine pools while skipping holdout-sealed."""
    expected_span_ms = guard.interval_window_ms(interval)
    raw_rel, quarantine_rel, pristine_rel = guard.default_pool_dirs(interval)
    raw_dir = data_dir / raw_rel.name
    pristine_dir = data_dir / pristine_rel.name
    quarantine_dir = data_dir / quarantine_rel.name

    raw_summary = _summarize_dir(raw_dir)
    quarantine_summary = _summarize_dir(quarantine_dir)
    guard.assert_not_holdout(pristine_dir)

    pristine_manifest_path = pristine_dir / "manifest.json"
    pristine_windows = 0
    pristine_dates: list[str] = []
    pristine_bytes = 0
    if pristine_manifest_path.is_file():
        manifest = guard.load_pristine_manifest(
            pristine_manifest_path,
            expected_span_ms=expected_span_ms,
        )
        entries = list(manifest["windows_by_slug"].values())
        pristine_windows = len(entries)
        pristine_dates = sorted({e["utc_date"] for e in entries})
        pristine_bytes = sum(int(e["byte_size"]) for e in entries)
    elif pristine_dir.is_dir():
        p_sum = _summarize_dir(pristine_dir)
        pristine_windows = p_sum["file_count"]
        pristine_bytes = p_sum["total_bytes"]

    return {
        "data_dir": str(data_dir),
        "interval": interval,
        "raw": raw_summary,
        "pristine": {
            "exists": pristine_dir.is_dir(),
            "window_count": pristine_windows,
            "utc_dates": pristine_dates,
            "total_bytes": pristine_bytes,
        },
        "quarantine": quarantine_summary,
        "holdout_sealed": "skipped_by_policy",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inventory raw, pristine, and quarantine pools.")
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument(
        "--interval",
        choices=tuple(guard.SUPPORTED_WINDOW_SPANS_MS),
        default="5m",
        help="Market interval (`5m` or `15m`) to inventory.",
    )
    ap.add_argument("--json", type=Path, default=None, help="Optional JSON output path.")
    args = ap.parse_args(argv)

    inv = build_inventory(args.data_dir, interval=args.interval)
    print(
        f"[inventory:{args.interval}] raw={inv['raw']['file_count']} files ({inv['raw']['total_bytes']} B) | "
        f"pristine={inv['pristine']['window_count']} windows ({len(inv['pristine']['utc_dates'])} UTC dates, {inv['pristine']['total_bytes']} B) | "
        f"quarantine={inv['quarantine']['file_count']} files | holdout=skipped"
    )
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(inv, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
