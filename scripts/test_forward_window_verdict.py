#!/usr/bin/env python3
"""Unit tests for the pre-registered forward window verdict script."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from forward_window_verdict import (  # noqa: E402
    baseline_notional,
    bootstrap_mean_ci,
    build_report,
    capture_date,
    capture_rejections,
    capture_filter_drops,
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


def test_baseline_notional_reads_run_label_not_row_order() -> None:
    fills = [
        {"capture": "c1", "market_slug": "m1", "run": "candidate_run1",
         "price_micro": 900_000, "filled_shares_micro": 1_000_000},
        {"capture": "c1", "market_slug": "m1", "run": "baseline_run1",
         "price_micro": 500_000, "filled_shares_micro": 2_000_000},
    ]
    assert baseline_notional(fills) == {("c1", "m1"): 1.0}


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


def test_three_dates_pass_the_date_gate() -> None:
    rows = []
    for n, d in enumerate(DATES[:3]):
        rows += [_row(d, i, 0.20) for i in range(134 if n < 2 else 132)]
    report = build_report(rows, None, notional_per_window=5.09)
    assert report["windows_used"] == 400
    assert report["distinct_dates"] == 3
    assert "distinct UTC dates" not in report["verdict_reason"]


def test_two_dates_fail_the_date_gate() -> None:
    rows = [_row(d, i, 0.20) for d in DATES[:2] for i in range(200)]
    report = build_report(rows, None, notional_per_window=5.09)
    assert report["verdict"] == "UNDETERMINED"
    assert report["verdict_reason"] == "only 2 distinct UTC dates, 3 required"


def test_short_campaign_is_undetermined() -> None:
    report = build_report(_campaign(0.20, n_per_date=10), None, notional_per_window=5.09)
    assert report["verdict"] == "UNDETERMINED"
    assert "usable windows" in report["verdict_reason"]


def test_capture_rejections_flags_section_2_conditions() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / "metadata").mkdir()
        (root / "reports").mkdir()

        def meta(cap: str, ok: bool = True, requested: int = 15, observed: int = 15) -> None:
            payload = {"capture_id": cap, "integrity_ok": ok,
                       "requested_windows": requested, "observed_windows": observed}
            (root / "metadata" / f"{cap}.metadata.json").write_text(
                json.dumps(payload), encoding="utf-8")

        def report(cap: str, passed: bool = True, identical: bool = True,
                   complete: int = 15) -> None:
            run = {"finalization": {"windows_complete": complete}}
            payload = {
                "all_passed": passed,
                "deterministic_baseline_repeat": {"executed": True, "identical": identical},
                "runs": {"baseline_run1": run, "baseline_run2": run, "candidate_run1": run},
            }
            (root / "reports" / f"{cap}.paired_verification.json").write_text(
                json.dumps(payload), encoding="utf-8")

        good = "28-11_04-22-10Z_1h17m51s_15w"
        dirty = "28-11_18-30-52Z_1h19m28s_15w.incomplete"
        short = "29-11_14-20-42Z_1h19m19s_13w"
        unreplayed = "29-11_20-00-00Z_1h19m19s_15w"
        failed = "29-11_21-00-00Z_1h19m19s_15w"
        drift = "29-11_22-00-00Z_1h19m19s_15w"

        meta(good)
        report(good)
        meta(dirty, ok=False)
        report(dirty)
        meta(short, requested=13, observed=13)
        report(short)
        meta(unreplayed)
        meta(failed)
        report(failed, passed=False)
        meta(drift)
        report(drift, identical=False)

        result = capture_rejections(root)
        assert result[good] == []
        assert result[dirty] == ["integrity_ok_false"]
        # Amendment 4: a partial capture is admissible, since its broken windows
        # were dropped one at a time by the outcome-blind capture filter.
        assert result[short] == []
        assert result[unreplayed] == ["no_paired_verification"]
        assert result[failed] == ["all_passed_false"]
        assert result[drift] == ["baseline_not_reproducible"]


def test_capture_filter_drops_reports_reasons_per_capture() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / "metadata").mkdir()
        (root / "reports").mkdir()

        def meta(cap: str, drops: dict[str, str]) -> None:
            payload = {
                "capture_id": cap,
                "integrity_ok": True,
                "truncation": {"excluded_window_reasons": drops},
            }
            (root / "metadata" / f"{cap}.metadata.json").write_text(
                json.dumps(payload), encoding="utf-8")

        kept = "29-11_14-20-42Z_1h19m19s_13w"
        dirty = "28-11_18-30-52Z_1h19m28s_15w.incomplete"
        meta(kept, {
            "btc-updown-5m-1795963800": "feed_gap_events(disconnects=1,stale_timeouts=1)",
            "btc-updown-5m-1795966500": "feed_gap_events(disconnects=1)",
        })
        meta(dirty, {"btc-updown-5m-1": "ring_overflow_events=3"})

        drops = capture_filter_drops(root)
        assert drops["total"] == 3
        assert drops["by_reason"] == {"feed_gap_events": 2, "ring_overflow_events": 1}
        assert drops["captures"] == [dirty, kept]


def test_partial_capture_windows_are_used() -> None:
    rows = _campaign(0.02)
    short = "29-11_14-20-42Z_1h19m19s_13w"
    partial = [_row("20-11", i, 0.02) for i in range(13)]
    for row in partial:
        row["capture"] = short
    rejections = {r["capture"]: [] for r in rows}
    rejections[short] = []

    report = build_report(
        rows + partial, None, notional_per_window=5.09, rejections=rejections
    )
    assert report["windows_used"] == len(rows) + 13
    assert report["captures_used"] == len({r["capture"] for r in rows}) + 1
    assert report["windows_excluded_by_reason"] == {}


def test_rejected_capture_windows_are_excluded() -> None:
    rows = _campaign(0.02)
    dirty = "28-11_18-30-52Z_1h19m28s_15w.incomplete"
    bad = [_row("18-11", i, 0.02) for i in range(15)]
    for row in bad:
        row["capture"] = dirty
    rejections = {r["capture"]: [] for r in rows}
    rejections[dirty] = ["integrity_ok_false"]

    report = build_report(rows + bad, None, notional_per_window=5.09, rejections=rejections)
    assert report["windows_used"] == 400
    assert report["windows_excluded"] == 15
    assert report["windows_excluded_by_reason"] == {"integrity_ok_false": 15}
    assert report["captures_used"] == 10
    assert report["captures_rejected"] == [
        {"capture": dirty, "windows": 15, "reasons": ["integrity_ok_false"]}
    ]


def test_unknown_capture_is_excluded() -> None:
    rows = _campaign(0.02)
    extra = _row("10-11", 999, 0.02)
    extra["capture"] = "30-11_00-00-00Z_1h19m19s_15w"
    rejections = {r["capture"]: [] for r in rows}

    report = build_report(rows + [extra], None, notional_per_window=5.09, rejections=rejections)
    assert report["windows_used"] == 400
    assert report["windows_excluded_by_reason"] == {"capture_unknown": 1}


def test_bootstrap_is_deterministic_for_a_seed() -> None:
    values = [0.5, -0.2, 0.0, 1.4, 0.0, -0.6]
    first = bootstrap_mean_ci(values, 500, 7)
    second = bootstrap_mean_ci(values, 500, 7)
    assert first == second
    assert first[0] < first[1]
