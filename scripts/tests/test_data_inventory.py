#!/usr/bin/env python3
"""Unit tests for scripts/data_inventory.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_guard as guard
import data_inventory as inventory
from test_data_guard import _build_synthetic_pristine_pool


def test_inventory_summarizes_pools_and_skips_holdout(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    raw_dir = data_dir / "raw"
    quarantine_dir = data_dir / "quarantine"
    holdout_dir = data_dir / "holdout-sealed"
    raw_dir.mkdir(parents=True)
    quarantine_dir.mkdir(parents=True)
    holdout_dir.mkdir(parents=True)

    (raw_dir / "cap1.jsonl").write_text("{}\n", encoding="utf-8")
    (quarantine_dir / "bad.incomplete.jsonl").write_text("{}\n", encoding="utf-8")
    # Sealed holdout file must never be opened or listed.
    (holdout_dir / "26-11_07-40-00Z_1h15m_15w.jsonl").write_text("DO_NOT_READ\n", encoding="utf-8")

    # Build pristine pool directly under data_dir / "pristine".
    p_tmp = tmp_path / "p_tmp"
    p_tmp.mkdir()
    pristine_src, _ = _build_synthetic_pristine_pool(p_tmp, count=2)
    pristine_src.rename(data_dir / "pristine")

    out_json = tmp_path / "inventory.json"
    rc = inventory.main(["--data-dir", str(data_dir), "--json", str(out_json)])
    assert rc == 0

    rep = json.loads(out_json.read_text(encoding="utf-8"))
    assert rep["raw"]["file_count"] == 1
    assert rep["pristine"]["window_count"] == 2
    assert rep["pristine"]["utc_dates"] == ["2026-12-01"]
    assert rep["quarantine"]["file_count"] == 1
    assert rep["holdout_sealed"] == "skipped_by_policy"


def test_inventory_rejects_holdout_directory_target(tmp_path: Path) -> None:
    with pytest.raises(guard.DatasetGuardError, match="Holdout"):
        inventory._summarize_dir(tmp_path / "holdout-sealed")


def test_inventory_15m_summarizes_15m_pools(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    raw_15m = data_dir / "raw-15m"
    quar_15m = data_dir / "quarantine-15m"
    raw_15m.mkdir(parents=True)
    quar_15m.mkdir(parents=True)
    (raw_15m / "cap15.jsonl").write_text("{}\n", encoding="utf-8")

    p_tmp = tmp_path / "p_tmp"
    p_tmp.mkdir()
    pristine_src, _ = _build_synthetic_pristine_pool(p_tmp, count=1, interval="15m")
    pristine_src.rename(data_dir / "pristine-15m")

    out_json = tmp_path / "inv15.json"
    rc = inventory.main(
        ["--data-dir", str(data_dir), "--interval", "15m", "--json", str(out_json)]
    )
    assert rc == 0
    rep = json.loads(out_json.read_text(encoding="utf-8"))
    assert rep["interval"] == "15m"
    assert rep["raw"]["file_count"] == 1
    assert rep["pristine"]["window_count"] == 1
    assert rep["quarantine"]["file_count"] == 0
