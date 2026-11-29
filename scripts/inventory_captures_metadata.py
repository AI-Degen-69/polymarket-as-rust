#!/usr/bin/env python3
"""Metadata-only capture inventory and dataset classification tool.

Inspects capture filenames, filesystem stats, byte-size duplicates, temporal
gaps/overlaps, and (only for non-Dev, non-Holdout captures) structural envelope
metadata (`market_discovered` boundaries and trailing `feeds_summary`).

Hard safety invariant:
- NEVER opens, reads, or hashes any Holdout capture matching
  `holdout_forbidden_stems` or `holdout_forbidden_markers` (e.g. Capture #22).
- NEVER reads prices, order books, trades, fills, PnL, or settlement outcomes.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from dev_dataset_guard import (
    DEFAULT_MANIFEST_PATH,
    load_dev_manifest,
    resolve_logs_path,
)

CAPTURE_NAME_RE = re.compile(
    r"^(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})Z_([^_.]+)(?:_(\d+)w)?(\.inprogress)?\.jsonl$"
)
CANONICAL_NAME_RE = re.compile(r"^(.+?)-(\d+)_(\d+)w\.jsonl$")
MARKET_DISCOVERED_BYTES_TIGHT = b'"event":"market_discovered"'
MARKET_DISCOVERED_BYTES_SPACED = b'"event": "market_discovered"'


def parse_capture_filename(name: str, *, default_year: int = 2026) -> dict[str, Any]:
    """Parse UTC start stamp, target/actual duration label, window count, and inprogress flag."""
    m = CAPTURE_NAME_RE.match(name)
    if not m:
        return {
            "parsed_filename": False,
            "start_utc": None,
            "start_ts": None,
            "dur_str": None,
            "windows_in_name": None,
            "inprogress": ".inprogress" in name.lower(),
        }
    dd, mm, hh, mi, ss, dur_str, win_str, inprog = m.groups()
    start_dt = datetime(
        default_year,
        int(mm),
        int(dd),
        int(hh),
        int(mi),
        int(ss),
        tzinfo=timezone.utc,
    )
    return {
        "parsed_filename": True,
        "start_utc": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "start_ts": start_dt.timestamp(),
        "dur_str": dur_str,
        "windows_in_name": int(win_str) if win_str is not None else None,
        "inprogress": bool(inprog),
    }


def is_holdout_forbidden(
    name: str, forbidden_stems: set[str], forbidden_markers: tuple[str, ...]
) -> bool:
    """Return True if filename or stem matches any locked Holdout guard."""
    stem = name.replace(".inprogress.jsonl", "").replace(".jsonl", "")
    if stem in forbidden_stems:
        return True
    return any(marker in name for marker in forbidden_markers)


def _scan_structural_metadata(path: Path, byte_size: int) -> dict[str, Any]:
    """Read only structural envelope metadata (first/last event tags and market_discovered slugs).

    Never reads prices, books, trades, fills, or outcomes.
    """
    meta: dict[str, Any] = {
        "first_event": None,
        "first_ts_ms": None,
        "last_event": None,
        "last_ts_ms": None,
        "tail_valid_json": False,
        "discovered_windows": 0,
        "first_window_slug": None,
        "last_window_slug": None,
        "first_window_start_utc": None,
        "last_window_expiry_utc": None,
    }
    with path.open("rb") as fh:
        first_line = fh.readline()
        if first_line.strip():
            try:
                first_obj = json.loads(first_line)
                meta["first_event"] = first_obj.get("event")
                meta["first_ts_ms"] = first_obj.get("ts_unix_ms")
            except json.JSONDecodeError:
                meta["first_event"] = "INVALID_JSON"

        fh.seek(max(0, byte_size - 65536))
        tail_bytes = fh.read()
        tail_lines = [ln for ln in tail_bytes.splitlines() if ln.strip()]
        if tail_lines:
            try:
                last_obj = json.loads(tail_lines[-1])
                meta["last_event"] = last_obj.get("event")
                meta["last_ts_ms"] = last_obj.get("ts_unix_ms")
                meta["tail_valid_json"] = True
            except json.JSONDecodeError:
                meta["last_event"] = "TRUNCATED_OR_INVALID_JSON"
                meta["tail_valid_json"] = False

        fh.seek(0)
        slugs: list[tuple[str | None, int | None, int | None]] = []
        for raw_line in fh:
            if (
                MARKET_DISCOVERED_BYTES_TIGHT not in raw_line
                and MARKET_DISCOVERED_BYTES_SPACED not in raw_line
            ):
                continue
            try:
                obj = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            if obj.get("event") != "market_discovered":
                continue
            payload = obj.get("payload") or {}
            slugs.append(
                (
                    payload.get("slug"),
                    payload.get("start_ts_ms"),
                    payload.get("expiry_ts_ms"),
                )
            )

    meta["discovered_windows"] = len(slugs)
    if slugs:
        meta["first_window_slug"] = slugs[0][0]
        meta["last_window_slug"] = slugs[-1][0]
        if isinstance(slugs[0][1], int):
            meta["first_window_start_utc"] = datetime.fromtimestamp(
                slugs[0][1] / 1000.0, tz=timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
        if isinstance(slugs[-1][2], int):
            meta["last_window_expiry_utc"] = datetime.fromtimestamp(
                slugs[-1][2] / 1000.0, tz=timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
    return meta


def classify_capture(
    *,
    is_dev: bool,
    is_holdout: bool,
    inprogress: bool,
    parsed_filename: bool,
    structural: dict[str, Any] | None,
) -> tuple[str, str, bool]:
    """Classify a capture into dataset category, completeness status, and truncation flag."""
    if is_dev:
        return "dev_is_21", "complete_dev_manifest", False
    if is_holdout:
        return "holdout_candidate_finalized", "locked_holdout_unopened", False
    if inprogress or not parsed_filename:
        truncated = True
        if structural is not None and structural.get("last_event") == "feeds_summary":
            truncated = False
        return "incomplete_or_unsuitable", "incomplete_inprogress", truncated
    if structural is not None:
        if not structural.get("tail_valid_json") or structural.get("last_event") != "feeds_summary":
            return "incomplete_or_unsuitable", "truncated_missing_summary", True
        return "holdout_candidate_finalized", "complete_finalized", False
    return "holdout_candidate_finalized", "finalized_unscanned", False


def inventory_captures(
    captures_dir: Path,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    *,
    scan_structure: bool = True,
) -> dict[str, Any]:
    """Build a metadata-only inventory of all files in `captures_dir`."""
    manifest = load_dev_manifest(manifest_path)
    dev_by_filename = {
        entry["filename"]: entry for entry in manifest["by_stem"].values()
    }
    forbidden_stems: set[str] = set(manifest["forbidden_stems"])
    forbidden_markers: tuple[str, ...] = tuple(manifest["forbidden_markers"])

    if not captures_dir.is_dir():
        raise FileNotFoundError(f"Captures directory not found: {captures_dir}")

    entries: list[dict[str, Any]] = []
    size_groups: dict[int, list[str]] = defaultdict(list)

    for path in sorted(captures_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        st = path.stat()
        mtime_dt = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
        ctime_dt = datetime.fromtimestamp(st.st_ctime, tz=timezone.utc)
        fname_info = parse_capture_filename(path.name, default_year=mtime_dt.year)
        stem = path.name.replace(".inprogress.jsonl", "").replace(".jsonl", "")
        is_dev = path.name in dev_by_filename
        is_holdout = is_holdout_forbidden(path.name, forbidden_stems, forbidden_markers)

        structural: dict[str, Any] | None = None
        if scan_structure and not is_dev and not is_holdout:
            structural = _scan_structural_metadata(path, st.st_size)

        category, completeness, is_truncated = classify_capture(
            is_dev=is_dev,
            is_holdout=is_holdout,
            inprogress=bool(fname_info["inprogress"]),
            parsed_filename=bool(fname_info["parsed_filename"]),
            structural=structural,
        )

        win_count = (
            structural["discovered_windows"]
            if structural is not None
            else fname_info["windows_in_name"]
        )
        size_groups[st.st_size].append(path.name)

        record: dict[str, Any] = {
            "capture_id": (
                f"DEV-{dev_by_filename[path.name]['index']:02d}"
                if is_dev
                else ("HOLDOUT-22" if is_holdout else stem)
            ),
            "filename": path.name,
            "path": str(path),
            "byte_size": st.st_size,
            "ctime_utc": ctime_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "mtime_utc": mtime_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "mtime_ts": st.st_mtime,
            "start_utc": fname_info["start_utc"],
            "start_ts": fname_info["start_ts"],
            "dur_str": fname_info["dur_str"],
            "windows_in_name": fname_info["windows_in_name"],
            "window_count": win_count,
            "inprogress": fname_info["inprogress"],
            "category": category,
            "completeness": completeness,
            "is_truncated": is_truncated,
            "is_holdout_locked": is_holdout,
            "dev_index": dev_by_filename[path.name]["index"] if is_dev else None,
            "file_opened": structural is not None,
        }
        if structural is not None:
            record.update(structural)
        entries.append(record)

    entries.sort(key=lambda r: (r["start_ts"] or r["mtime_ts"], r["filename"]))

    duplicate_sizes = {
        str(sz): names for sz, names in size_groups.items() if len(names) > 1
    }
    dup_names = {name for names in duplicate_sizes.values() for name in names}

    prev_end_ts: float | None = None
    prev_name: str | None = None
    for idx, rec in enumerate(entries, 1):
        rec["chrono_index"] = idx
        rec["duplicate_size"] = rec["filename"] in dup_names
        start_ts = rec["start_ts"]
        end_ts = rec["mtime_ts"]
        if prev_end_ts is not None and start_ts is not None:
            gap_min = round((start_ts - prev_end_ts) / 60.0, 2)
            rec["gap_from_prev_min"] = gap_min
            rec["overlaps_prev"] = gap_min < 0.0
            rec["prev_filename"] = prev_name
        else:
            rec["gap_from_prev_min"] = None
            rec["overlaps_prev"] = False
            rec["prev_filename"] = prev_name
        prev_end_ts = end_ts
        prev_name = rec["filename"]

    return {
        "captures_dir": str(captures_dir),
        "total_files": len(entries),
        "duplicate_byte_sizes": duplicate_sizes,
        "summary": {
            "dev_is_21_files": sum(1 for e in entries if e["category"] == "dev_is_21"),
            "dev_is_21_windows": sum(
                e["window_count"] or 0 for e in entries if e["category"] == "dev_is_21"
            ),
            "holdout_candidate_files": sum(
                1 for e in entries if e["category"] == "holdout_candidate_finalized"
            ),
            "holdout_candidate_windows": sum(
                e["window_count"] or 0
                for e in entries
                if e["category"] == "holdout_candidate_finalized"
            ),
            "incomplete_or_unsuitable_files": sum(
                1 for e in entries if e["category"] == "incomplete_or_unsuitable"
            ),
            "incomplete_or_unsuitable_windows": sum(
                e["window_count"] or 0
                for e in entries
                if e["category"] == "incomplete_or_unsuitable"
            ),
            "overlapping_pairs": sum(1 for e in entries if e["overlaps_prev"]),
        },
        "captures": entries,
    }


def inventory_canonical(canonical_dir: Path) -> dict[str, Any]:
    """Build a filename-and-stat-only summary of canonical JSONL files."""
    if not canonical_dir.is_dir():
        return {"canonical_dir": str(canonical_dir), "exists": False, "total_files": 0}

    files = sorted((p for p in canonical_dir.iterdir() if p.is_file() and p.suffix == ".jsonl"), key=lambda p: p.name)
    groups: dict[str, int] = defaultdict(int)
    epochs: list[int] = []
    total_bytes = 0
    total_windows = 0
    for p in files:
        total_bytes += p.stat().st_size
        m = CANONICAL_NAME_RE.match(p.name)
        if m:
            prefix, epoch_s, w_s = m.groups()
            groups[prefix] += 1
            epochs.append(int(epoch_s))
            total_windows += int(w_s)
        else:
            groups["other"] += 1

    span = None
    if epochs:
        span = {
            "first_start_utc": datetime.fromtimestamp(min(epochs), tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "last_start_utc": datetime.fromtimestamp(max(epochs), tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
        }

    return {
        "canonical_dir": str(canonical_dir),
        "exists": True,
        "total_files": len(files),
        "total_windows_from_names": total_windows,
        "total_bytes": total_bytes,
        "groups": dict(sorted(groups.items())),
        "epoch_span": span,
        "first_file": files[0].name if files else None,
        "last_file": files[-1].name if files else None,
    }


def format_markdown_report(cap_inv: dict[str, Any], canon_inv: dict[str, Any]) -> str:
    """Format a concise Markdown inventory summary."""
    s = cap_inv["summary"]
    lines = [
        "# Capture Inventory Summary (Metadata-Only)",
        "",
        f"- Captures directory: `{cap_inv['captures_dir']}`",
        f"- Total capture files: `{cap_inv['total_files']}`",
        f"- Dev IS-21: `{s['dev_is_21_files']}` files / `{s['dev_is_21_windows']}` windows",
        f"- Finalized post-Dev / Holdout candidates: `{s['holdout_candidate_files']}` files / `{s['holdout_candidate_windows']}` windows",
        f"- Incomplete / unsuitable captures: `{s['incomplete_or_unsuitable_files']}` files / `{s['incomplete_or_unsuitable_windows']}` windows",
        f"- Byte-size duplicates: `{len(cap_inv['duplicate_byte_sizes'])}` | Temporal overlaps: `{s['overlapping_pairs']}`",
        "",
        "| # | ID | Filename | Size (B) | Start UTC | Mtime UTC | Windows | Gap (min) | Category | Status | Opened? |",
        "|---:|---|---|---:|---|---|---:|---:|---|---|---|",
    ]
    for r in cap_inv["captures"]:
        gap = "—" if r["gap_from_prev_min"] is None else f"{r['gap_from_prev_min']:+.2f}"
        lines.append(
            f"| {r['chrono_index']} | `{r['capture_id']}` | `{r['filename']}` | {r['byte_size']:,} | "
            f"{r['start_utc'] or '—'} | {r['mtime_utc']} | {r['window_count'] or '—'} | {gap} | "
            f"`{r['category']}` | `{r['completeness']}` | {'yes (envelope only)' if r['file_opened'] else 'no'} |"
        )
    lines.extend(
        [
            "",
            "## Canonical Directory Summary",
            "",
            f"- Directory: `{canon_inv['canonical_dir']}` (exists={canon_inv['exists']})",
            f"- Files: `{canon_inv.get('total_files', 0)}`, total bytes: `{canon_inv.get('total_bytes', 0):,}`, groups: `{canon_inv.get('groups', {})}`",
        ]
    )
    if canon_inv.get("epoch_span"):
        lines.append(
            f"- Span: `{canon_inv['epoch_span']['first_start_utc']}` to `{canon_inv['epoch_span']['last_start_utc']}`"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Metadata-only capture inventory (never opens Holdout #22 or reads outcomes)."
    )
    parser.add_argument("--captures-dir", type=Path, default=None)
    parser.add_argument("--canonical-dir", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--no-scan-structure", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    captures_dir = args.captures_dir or resolve_logs_path("logs/captures", anchor_file=__file__)
    canonical_dir = args.canonical_dir or resolve_logs_path("data/canonical", anchor_file=__file__)

    cap_inv = inventory_captures(
        captures_dir,
        manifest_path=args.manifest,
        scan_structure=not args.no_scan_structure,
    )
    canon_inv = inventory_canonical(canonical_dir)

    if args.json:
        print(json.dumps({"captures": cap_inv, "canonical": canon_inv}, indent=2))
    else:
        print(format_markdown_report(cap_inv, canon_inv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
