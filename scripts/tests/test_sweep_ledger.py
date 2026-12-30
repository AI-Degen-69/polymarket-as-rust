"""Tests for scripts/sweep_ledger.py and catalog parity with sweep-params.ps1."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sweep_ledger as sl


def test_catalog_matches_sweep_params_ps1() -> None:
    ps1_text = (Path(__file__).resolve().parents[1] / "sweep-params.ps1").read_text(encoding="utf-8")
    m = re.search(r"\$axisNames\s*=\s*@\((.*?)\)", ps1_text, re.DOTALL)
    assert m is not None, "Could not find $axisNames in sweep-params.ps1"
    ps1_axes = re.findall(r'"([^"]+)"', m.group(1))
    py_axes = [spec.name for spec in sl.CATALOG_AXES]
    assert py_axes == ps1_axes, f"Catalog drift: {py_axes} != {ps1_axes}"
    assert len(py_axes) == 28


def test_recompute_coverage_distinguishes_tested_and_untested() -> None:
    runs = [
        {
            "run_id": "run_a",
            "completed_utc": "2026-12-07T01:00:00Z",
            "swept_axes": {"max_entry_prices": ["0.60", "0.65"]},
            "fixed_axes": {"gamma": ["0.12"], "admit_cancel_orders": ["false"]},
        },
        {
            "run_id": "run_b",
            "completed_utc": "2026-12-07T02:00:00Z",
            "swept_axes": {"admit_cancel_orders": ["true"]},
            "fixed_axes": {"gamma": ["0.12"]},
        },
    ]
    ledger = sl.recompute_coverage(runs)
    cov = ledger["coverage"]
    assert cov["total_axes"] == 28
    assert cov["tested_count"] == 2
    assert cov["untested_count"] == 26
    assert cov["tested_axes"] == ["max_entry_prices", "admit_cancel_orders"]
    assert "gamma" in cov["untested_axes"]
    assert cov["axes"]["gamma"]["fixed_values_seen"] == ["0.12"]


def test_backfill_from_manifest_and_summary_is_idempotent(tmp_path: Path) -> None:
    sweeps_dir = tmp_path / "sweeps"
    run_dir = sweeps_dir / "07-12_04-00-00Z_3runs_300caps-300w"
    run_dir.mkdir(parents=True)
    (run_dir / "sweep-manifest.json").write_text(
        json.dumps(
            {
                "base_size": 20,
                "v_max": 50,
                "queue_decay": "conservative",
                "sample_windows": 300,
                "sample_seed": 42,
                "sample_mode": "stratified",
                "sample_split": "primary",
                "capture_stems": ["c1", "c2"],
                "axes": {
                    "gamma": ["0.120000"],  # float-equal to default 0.12 -> fixed/untested
                    "max_entry_prices": ["0.45", "0.55", "0.65"],
                    "admit_cancel_orders": ["true"],
                },
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "summary.txt").write_text(
        "Captures: 2 (300w total)\nCONFIG LEADERBOARD - PERFORMANCE METRICS\n"
        "🥇 | #1/3 | $1000.00 | 100 | $1020.00 | 60% | +$20.00 (+2.00%) | -$0.00 | +$20.00 (+2.00%) | +$0.50 | +$20.50\n",
        encoding="utf-8",
    )

    ledger, added1 = sl.backfill_directory(sweeps_dir, sl.recompute_coverage([]))
    assert added1 == 1
    assert ledger["coverage"]["tested_axes"] == ["max_entry_prices", "admit_cancel_orders"]
    assert ledger["runs"][0]["windows"] == 300
    assert ledger["runs"][0]["stage_hint"] == "stage1-primary"
    assert ledger["runs"][0]["top_result"]["net0_usd"] == 20.0

    ledger2, added2 = sl.backfill_directory(sweeps_dir, ledger)
    assert added2 == 0
    assert len(ledger2["runs"]) == 1

    md = sl.render_markdown(ledger2)
    assert "## Tested Parameters" in md
    assert "## Untested Parameters" in md
    assert "## Run History" in md


def test_kelly_axes_stay_untested_when_off_and_mark_tested_when_swept() -> None:
    off_run = [
        {
            "run_id": "run_default",
            "completed_utc": "2026-12-07T03:00:00Z",
            "swept_axes": {},
            "fixed_axes": {"bankrolls": ["off"], "kelly_fractions": ["off"]},
        }
    ]
    cov_off = sl.recompute_coverage(off_run)["coverage"]
    assert "bankrolls" in cov_off["untested_axes"]
    assert "kelly_fractions" in cov_off["untested_axes"]

    kelly_run = [
        {
            "run_id": "run_kelly",
            "completed_utc": "2026-12-07T03:05:00Z",
            "swept_axes": {
                "bankrolls": ["small", "medium", "large"],
                "kelly_fractions": ["0.25"],
            },
            "fixed_axes": {},
        }
    ]
    cov_on = sl.recompute_coverage(kelly_run)["coverage"]
    assert "bankrolls" in cov_on["tested_axes"]
    assert "kelly_fractions" in cov_on["tested_axes"]


def test_backfill_input_list_sets_stage2_holdback(tmp_path: Path) -> None:
    sweeps_dir = tmp_path / "sweeps"
    run_dir = sweeps_dir / "stage2_S2-01a"
    run_dir.mkdir(parents=True)
    (run_dir / "sweep-manifest.json").write_text(
        json.dumps(
            {
                "base_size": 20,
                "v_max": 50,
                "queue_decay": "conservative",
                "sample_windows": 0,
                "sample_seed": 42,
                "sample_mode": "stratified",
                "sample_split": "primary",
                "input_list": "tournament/stage-2/inputs/stage1-unseen-553w.txt",
                "capture_stems": ["c1", "c2"],
                "axes": {},
            }
        ),
        encoding="utf-8",
    )
    ledger, added = sl.backfill_directory(sweeps_dir, sl.recompute_coverage([]))
    assert added == 1
    assert ledger["runs"][0]["stage_hint"] == "stage2-holdback"
