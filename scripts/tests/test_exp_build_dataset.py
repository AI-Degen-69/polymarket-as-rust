#!/usr/bin/env python3
"""Unit tests for the paired dataset rebuild script."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exp_build_dataset import build_dataset

CAPTURE = "29-11_12-21-34Z_1h18m27s_15w"


def _window(index: int, slug: str, *, net: int, realized: int, fills: int) -> dict:
    return {
        "market_slug": slug,
        "window_index": index,
        "complete": True,
        "winning_outcome": "Up",
        "net_pnl_micro": net,
        "realized_pnl_micro": realized,
        "unrealized_pnl_micro": 0,
        "settlement_pnl_delta_micro": 0,
        "fees_paid_micro": 0,
        "estimated_rebate_micro": 0,
        "fills_count": fills,
        "merges_count": 0,
        "total_pairs_merged_micro": 0,
        "flatten_attempts": 0,
        "flattens_executed": 0,
        "residual_dust_ticks": 0,
        "residual_q_up_micro": 0,
        "residual_q_dn_micro": 0,
        "max_abs_unpaired_micro": 0,
        "residual_dust_shares_micro": 0,
        "residual_stranded_shares_micro": 0,
        "entry_gate_evals": 0,
        "entry_gate_activations": 0,
        "entry_gate_suppressions": 0,
        "entry_gate_cancels": 0,
    }


def _write_run(path: Path, windows: list[dict], *, fills=(), gates=()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for window in windows:
            fh.write(json.dumps({"event": "window_end", "payload": window}) + "\n")
        for gate in gates:
            fh.write(json.dumps({"event": "entry_gate", "payload": gate}) + "\n")
        for fill in fills:
            fh.write(json.dumps({"event": "fill", "payload": fill}) + "\n")
        fh.write(json.dumps({
            "event": "summary",
            "payload": {"realized_pnl_micro": 7, "net_pnl_micro": 7},
        }) + "\n")


def _fill(side: str) -> dict:
    return {
        "market_slug": "btc-updown-5m-1",
        "outcome": "Up",
        "side": side,
        "price_micro": 500000,
        "filled_shares_micro": 2000000,
        "is_partial_fill": False,
        "fill_ts_ms": 1,
    }


def _report(root: Path, capture: str = CAPTURE, *, passed: bool = True) -> None:
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    runs = {
        tag: {"jsonl_path": str(root / "manifests" / capture / f"{tag}.jsonl")}
        for tag in ("baseline_run1", "candidate_run1", "baseline_run2")
    }
    (reports / f"{capture}.paired_verification.json").write_text(
        json.dumps({"capture_id": capture, "all_passed": passed, "runs": runs}),
        encoding="utf-8",
    )


def _campaign(root: Path) -> None:
    _report(root)
    manifest = root / "manifests" / CAPTURE
    base = [
        _window(1, "btc-updown-5m-1", net=0, realized=0, fills=1),
        _window(2, "btc-updown-5m-2", net=-100, realized=-100, fills=0),
    ]
    cand = [
        _window(1, "btc-updown-5m-1", net=500, realized=500, fills=2),
        _window(2, "btc-updown-5m-2", net=-100, realized=-100, fills=0),
    ]
    for tag in ("baseline_run1", "baseline_run2"):
        _write_run(manifest / f"{tag}.jsonl", base,
                   fills=[_fill("base")], gates=[{"market_slug": "btc-updown-5m-1"}])
    _write_run(manifest / "candidate_run1.jsonl", cand, fills=[_fill("cand")],
               gates=[{"market_slug": "btc-updown-5m-1", "activated": True}])


def test_rebuild_pairs_windows_and_writes_companion_tables() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _campaign(root)
        out = root / "analysis"

        counts = build_dataset(root, out)

        assert counts == {"captures": 1, "windows": 2, "gates": 1,
                          "fills": 2, "merges": 0, "tiers": 0}
        rows = json.loads((out / "windows_paired.json").read_text(encoding="utf-8"))
        assert len(rows) == 2
        assert rows[0]["capture"] == CAPTURE
        assert rows[0]["market_slug"] == "btc-updown-5m-1"
        assert rows[0]["base_net_pnl_micro"] == 0
        assert rows[0]["cand_net_pnl_micro"] == 500
        assert rows[0]["paired_realized_diff_micro"] == 500
        assert rows[1]["paired_realized_diff_micro"] == 0

        fills = json.loads((out / "fills.json").read_text(encoding="utf-8"))
        assert [f["side"] for f in fills] == ["cand", "base"]
        assert [f["run"] for f in fills] == ["candidate_run1", "baseline_run1"]

        # Gates come from the candidate run only, so the baseline gate is ignored.
        gates = json.loads((out / "gates.json").read_text(encoding="utf-8"))
        assert gates == [{
            "capture": CAPTURE,
            "market_slug": "btc-updown-5m-1",
            "outcome": None,
            "evaluated": None,
            "activated": True,
            "is_flat": None,
            "entry_suppressed": None,
            "resting_quote_canceled": None,
            "spread_micro": None,
            "trailing_signed_flow_micro": None,
        }]

        consistency = json.loads((out / "consistency.json").read_text(encoding="utf-8"))
        assert consistency[0]["all_passed"] is True
        assert consistency[0]["baseline_repeat_identical_per_window"] is True


def test_window_count_mismatch_aborts() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _campaign(root)
        manifest = root / "manifests" / CAPTURE
        _write_run(manifest / "baseline_run2.jsonl",
                   [_window(1, "btc-updown-5m-1", net=0, realized=0, fills=1)])

        with pytest.raises(SystemExit, match="window count mismatch"):
            build_dataset(root, root / "analysis")


def test_slug_mismatch_aborts() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _campaign(root)
        manifest = root / "manifests" / CAPTURE
        _write_run(manifest / "candidate_run1.jsonl", [
            _window(1, "btc-updown-5m-1", net=500, realized=500, fills=2),
            _window(2, "btc-updown-5m-9", net=-100, realized=-100, fills=0),
        ])

        with pytest.raises(SystemExit, match="slug mismatch"):
            build_dataset(root, root / "analysis")


def test_missing_run_artifact_aborts() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _campaign(root)
        (root / "manifests" / CAPTURE / "candidate_run1.jsonl").unlink()

        with pytest.raises(SystemExit, match="missing replay jsonl"):
            build_dataset(root, root / "analysis")


def test_report_without_runs_aborts() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        reports = root / "reports"
        reports.mkdir()
        (reports / f"{CAPTURE}.paired_verification.json").write_text(
            json.dumps({"capture_id": CAPTURE, "runs": {"baseline_run1": {}}}),
            encoding="utf-8",
        )

        with pytest.raises(SystemExit, match="lacks runs"):
            build_dataset(root, root / "analysis")


def test_build_dataset_exposes_window_merge_markout_and_merge_provenance() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _report(root)
        manifest = root / "manifests" / CAPTURE
        w_base = {
            **_window(1, "btc-updown-5m-1", net=100, realized=100, fills=2),
            "merge_gain_micro": 150,
            "positive_merge_gain_micro": 200,
            "negative_merge_loss_micro": 50,
            "markout_1s_bps": -10.0,
            "markout_5s_bps": 20.0,
            "markout_1s_samples": 2,
            "markout_5s_samples": 2,
        }
        w_cand = {
            **_window(1, "btc-updown-5m-1", net=300, realized=300, fills=2),
            "merge_gain_micro": 300,
            "positive_merge_gain_micro": 300,
            "negative_merge_loss_micro": 0,
            "markout_1s_bps": 15.0,
            "markout_5s_bps": 35.0,
            "markout_1s_samples": 2,
            "markout_5s_samples": 2,
        }
        m_cand = {
            "market_slug": "btc-updown-5m-1",
            "merged_pairs_micro": 5_000_000,
            "avg_cost_up_micro": 450_000,
            "avg_cost_dn_micro": 490_000,
            "pair_cost_micro": 940_000,
            "realized_gain_micro": 300,
            "source": "taker_flatten",
            "is_maker": False,
            "flatten_fee_micro": 12_340,
        }
        for tag in ("baseline_run1", "baseline_run2"):
            _write_run(manifest / f"{tag}.jsonl", [w_base], fills=[_fill("base")])
        cand_path = manifest / "candidate_run1.jsonl"
        _write_run(cand_path, [w_cand], fills=[_fill("cand")])
        with cand_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"event": "merge", "payload": m_cand}) + "\n")

        out = root / "analysis"
        build_dataset(root, out)
        rows = json.loads((out / "windows_paired.json").read_text(encoding="utf-8"))
        assert rows[0]["base_merge_gain_micro"] == 150
        assert rows[0]["cand_merge_gain_micro"] == 300
        assert rows[0]["paired_merge_gain_diff_micro"] == 150
        assert rows[0]["cand_markout_1s_bps"] == 15.0
        assert rows[0]["cand_markout_5s_bps"] == 35.0
        merges = json.loads((out / "merges.json").read_text(encoding="utf-8"))
        assert merges[0]["source"] == "taker_flatten"
        assert merges[0]["is_maker"] is False
        assert merges[0]["flatten_fee_micro"] == 12_340
