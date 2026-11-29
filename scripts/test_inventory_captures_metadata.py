#!/usr/bin/env python3
"""Unit tests for metadata-only capture inventory script."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dev_dataset_guard import DEFAULT_MANIFEST_PATH  # noqa: E402
from inventory_captures_metadata import (  # noqa: E402
    inventory_canonical,
    inventory_captures,
)


def _write_minimal_capture(path: Path, slugs: list[tuple[str, int, int]], *, include_summary: bool) -> None:
    lines: list[str] = []
    for slug, start_ms, expiry_ms in slugs:
        lines.append(
            json.dumps(
                {
                    "ts_unix_ms": start_ms,
                    "mono_ns": 1000,
                    "event": "market_discovered",
                    "payload": {
                        "slug": slug,
                        "start_ts_ms": start_ms,
                        "expiry_ts_ms": expiry_ms,
                    },
                },
                separators=(",", ":"),
            )
        )
    if include_summary:
        lines.append(
            json.dumps(
                {
                    "ts_unix_ms": slugs[-1][2],
                    "mono_ns": 2000,
                    "event": "feeds_summary",
                    "payload": {"poly_books": 10},
                },
                separators=(",", ":"),
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_holdout_22_is_never_opened(tmp_path: Path) -> None:
    cap_dir = tmp_path / "captures"
    cap_dir.mkdir()
    holdout_file = cap_dir / "26-11_07-40-00Z_1h15m_15w.jsonl"
    holdout_file.write_text("DO_NOT_OPEN\n", encoding="utf-8")

    orig_open = Path.open

    def guarded_open(self: Path, *args: object, **kwargs: object) -> object:
        if "07-40-00Z" in self.name:
            raise AssertionError(f"Forbidden Holdout #22 file was opened: {self}")
        return orig_open(self, *args, **kwargs)

    with mock.patch.object(Path, "open", new=guarded_open):
        inv = inventory_captures(cap_dir, manifest_path=DEFAULT_MANIFEST_PATH)

    assert inv["total_files"] == 1
    rec = inv["captures"][0]
    assert rec["capture_id"] == "HOLDOUT-22"
    assert rec["category"] == "holdout_candidate_finalized"
    assert rec["completeness"] == "locked_holdout_unopened"
    assert rec["is_holdout_locked"] is True
    assert rec["file_opened"] is False
    assert rec["window_count"] == 15


def test_classifies_finalized_inprogress_truncated_and_overlap(tmp_path: Path) -> None:
    cap_dir = tmp_path / "captures"
    cap_dir.mkdir()

    # Finalized 2-window non-Dev capture: 26-11 19:25:00Z .. 19:35:00Z
    f1 = cap_dir / "26-11_19-25-00Z_10m_2w.jsonl"
    _write_minimal_capture(
        f1,
        [
            ("btc-updown-5m-1795721100", 1795721100000, 1795721400000),
            ("btc-updown-5m-1795721400", 1795721400000, 1795721700000),
        ],
        include_summary=True,
    )
    os.utime(f1, (1795721700.0, 1795721700.0))

    # Truncated .inprogress capture overlapping f1 (starts at 19:30:00Z while f1 ends 19:35:00Z)
    f2 = cap_dir / "26-11_19-30-00Z_15m.inprogress.jsonl"
    _write_minimal_capture(
        f2,
        [("btc-updown-5m-1795721400", 1795721400000, 1795721700000)],
        include_summary=False,
    )
    os.utime(f2, (1795721650.0, 1795721650.0))

    # Finalized file missing feeds_summary (truncated)
    f3 = cap_dir / "26-11_20-00-00Z_5m_1w.jsonl"
    _write_minimal_capture(
        f3,
        [("btc-updown-5m-1795723200", 1795723200000, 1795723500000)],
        include_summary=False,
    )
    os.utime(f3, (1795723500.0, 1795723500.0))

    inv = inventory_captures(cap_dir, manifest_path=DEFAULT_MANIFEST_PATH)
    assert inv["total_files"] == 3
    by_name = {c["filename"]: c for c in inv["captures"]}

    c1 = by_name[f1.name]
    assert c1["category"] == "holdout_candidate_finalized"
    assert c1["completeness"] == "complete_finalized"
    assert c1["is_truncated"] is False
    assert c1["discovered_windows"] == 2
    assert c1["overlaps_prev"] is False

    c2 = by_name[f2.name]
    assert c2["category"] == "incomplete_or_unsuitable"
    assert c2["completeness"] == "incomplete_inprogress"
    assert c2["is_truncated"] is True
    assert c2["overlaps_prev"] is True
    assert c2["gap_from_prev_min"] == -5.0

    c3 = by_name[f3.name]
    assert c3["category"] == "incomplete_or_unsuitable"
    assert c3["completeness"] == "truncated_missing_summary"
    assert c3["is_truncated"] is True


def test_detects_byte_size_duplicates_and_canonical_summary(tmp_path: Path) -> None:
    cap_dir = tmp_path / "captures"
    cap_dir.mkdir()
    f1 = cap_dir / "26-11_21-05-00Z_5m_1w.jsonl"
    f2 = cap_dir / "26-11_22-45-00Z_5m_1w.jsonl"
    _write_minimal_capture(
        f1,
        [("btc-updown-5m-1795727100", 1795727100000, 1795727400000)],
        include_summary=True,
    )
    _write_minimal_capture(
        f2,
        [("btc-updown-5m-1795733100", 1795733100000, 1795733400000)],
        include_summary=True,
    )
    os.utime(f1, (1795727400.0, 1795727400.0))
    os.utime(f2, (1795733400.0, 1795733400.0))

    inv = inventory_captures(cap_dir, manifest_path=DEFAULT_MANIFEST_PATH)
    assert len(inv["duplicate_byte_sizes"]) == 1
    assert all(c["duplicate_size"] for c in inv["captures"])

    canon_dir = tmp_path / "canonical"
    canon_dir.mkdir()
    (canon_dir / "btc-updown-15m-1784073600_1w.jsonl").write_text("{}\n", encoding="utf-8")
    (canon_dir / "btc-updown-15m-1784074500_1w.jsonl").write_text("{}\n", encoding="utf-8")
    canon = inventory_canonical(canon_dir)
    assert canon["total_files"] == 2
    assert canon["total_windows_from_names"] == 2
    assert canon["groups"] == {"btc-updown-15m": 2}
