#!/usr/bin/env python3
"""Unit tests for the pre-registered forward window verdict script."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from forward_window_verdict import (  # noqa: E402
    bootstrap_mean_ci,
    build_report,
    capture_date,
)

DATES = [f"0{d}-11" for d in range(1, 10)] + ["10-11"]


def _row(date: str, index: int, delta_usd: float, *, worst: float = 0.0) -> dict:
    """Build one paired window row with a chosen delta."""
    base = worst
    cand = worst + delta_usd
    return {
        "capture": f"{date}_12-00-00Z_1h17m51s_15w",
        "window_index": index,
        "market_slug": f"btc-updown-5m-{index}",
        "base_complete": True,
        "cand_complete": True,
        "base_realized_pnl_micro": int(round(base * 1e6)),
        "cand_realized_pnl_micro": int(round(cand * 1e6)),
        "paired_realized_diff_micro": int(round(delta_usd * 1e6)),
        "base_fees_paid_micro": 0,
        "cand_fees_paid_micro": 0,
        "base_flatten_attempts": 0,
        "base_flattens_executed": 0,
        "cand_flatten_attempts": 0,
        "cand_flattens_executed": 0,
        "base_residual_stranded_shares_micro": 0,
        "cand_residual_stranded_shares_micro": 0,
        "base_residual_dust_ticks": 0,
        "cand_residual_dust_ticks": 0,
    }


def _campaign(per_window_usd: float, n_per_date: int = 40) -> list[dict]:
    rows: list[dict] = []
    for d in DATES:
        for i in range(n_per_date):
            rows.append(_row(d, i, per_window_usd))
    return rows


def test_capture_date_parses_utc_day() -> None:
    assert capture_date("28-11_04-22-10Z_1h17m51s_15w") == "11-28"


def test_positive_small_effect_is_conditional() -> None:
    # 400 windows on 10 dates, +$0.02 per window on a $5.09 scale = +0.39%.
    report = build_report(_campaign(0.02), None, notional_per_window=5.09)
    assert report["windows_used"] == 400
    assert report["distinct_dates"] == 10
    assert report["verdict"] == "CONDITIONAL", report["verdict_reason"]


def test_large_effect_is_go() -> None:
    # +$0.20 per window on the same scale = +3.93%, above the 0.50% floor.
    report = build_report(_campaign(0.20), None, notional_per_window=5.09)
    assert report["verdict"] == "GO", report["verdict_reason"]


def test_candidate_tail_worse_than_baseline_is_no_go() -> None:
    rows = _campaign(0.20)
    rows[0]["base_realized_pnl_micro"] = -1_000_000
    rows[0]["cand_realized_pnl_micro"] = -9_000_000
    report = build_report(rows, None, notional_per_window=5.09)
    assert report["verdict"] == "NO-GO"
    assert "cand_tail_le_base" in report["verdict_reason"]


def test_single_date_is_undetermined() -> None:
    rows = [_row("10-11", i, 0.20) for i in range(400)]
    report = build_report(rows, None, notional_per_window=5.09)
    assert report["verdict"] == "UNDETERMINED"
    assert "distinct UTC dates" in report["verdict_reason"]


def test_short_campaign_is_undetermined() -> None:
    report = build_report(_campaign(0.20, n_per_date=10), None, notional_per_window=5.09)
    assert report["verdict"] == "UNDETERMINED"
    assert "usable windows" in report["verdict_reason"]


def test_bootstrap_is_deterministic_for_a_seed() -> None:
    values = [0.5, -0.2, 0.0, 1.4, 0.0, -0.6]
    first = bootstrap_mean_ci(values, 500, 7)
    second = bootstrap_mean_ci(values, 500, 7)
    assert first == second
    assert first[0] < first[1]
