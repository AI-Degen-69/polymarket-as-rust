#!/usr/bin/env python3
"""Unit tests for `scripts/forward_test_pipeline.py`."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import forward_test_pipeline as ftp  # noqa: E402


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _base_manifest(
    *,
    exp_id: str,
    input_sha: str,
    cand_settings: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "experiment_id": exp_id,
        "runtime_mode": "replay",
        "git_commit_sha": "1fb95901893ff152ee7d8daf9c66dead7ac67d12",
        "git_dirty": False,
        "binary_sha256": "a" * 64,
        "strategy_config_sha256": "b" * 64,
        "simulator_config_sha256": "c" * 64,
        "dataset_or_session_id": "cap_smoke",
        "input_capture_sha256": input_sha,
        "start_utc": "2026-11-27T09:00:00Z",
        "feed_health_policy": "organic(poly_stale=3000ms,binance_stale=2000ms,binance_required=true,replay_clock=true)",
        "queue_model_version": "fifo-v2-full-depth-conservative-unknown",
        "latency_model": "wire=40ms,cancel=40ms,fak_flatten=90ms(taker_delay=50ms),queue_decay=Conservative",
        "fee_config": {
            "fee_rate_e6": 200000,
            "maker_fee_zero": True,
            "maker_rebate_floor_bps": 0,
            "estimated_rebate_info_bps": 300,
        },
        "candidate_settings": cand_settings,
    }


def _sample_summary(
    *,
    complete: int = 1,
    incomplete: int = 0,
    gate_evals: int = 10,
    gate_acts: int = 1,
) -> dict[str, Any]:
    return {
        "source": "replay",
        "market_slug": "btc-updown-5m-1795800000",
        "ticks_evaluated": 100,
        "phase_transitions": 3,
        "orders_submitted": 2,
        "orders_replaced": 0,
        "orders_canceled": 1,
        "orders_held": 50,
        "flattens_executed": 0,
        "flatten_attempts": 0,
        "flatten_shares_filled_micro": 0,
        "flatten_unavailable_ticks": 0,
        "residual_dust_ticks": 0,
        "breaker_trips": 0,
        "fills_count": 2,
        "merges_count": 1,
        "total_pairs_merged_micro": 20_000_000,
        "total_shares_bought_micro": 40_000_000,
        "volume_in_micro": 19_600_000,
        "total_merge_gain_micro": 400_000,
        "positive_merge_gain_micro": 400_000,
        "negative_merge_loss_micro": 0,
        "q_up_micro": 0,
        "q_dn_micro": 0,
        "net_delta_micro": 0,
        "realized_pnl_micro": 400_000,
        "unrealized_pnl_micro": 0,
        "net_pnl_micro": 400_000,
        "settlement_pnl_micro": 0,
        "fees_paid_micro": 0,
        "estimated_rebate_micro": 1500,
        "epochs_completed": complete,
        "epoch_rollovers": 0,
        "rpm_60s": 2,
        "fill_ratio": 1.0,
        "markout_1s_bps": 0.0,
        "markout_5s_bps": 0.0,
        "entry_gate_evals": gate_evals,
        "entry_gate_activations": gate_acts,
        "entry_gate_suppressions": 0,
        "entry_gate_cancels": gate_acts,
        "partial_fills_count": 1,
        "full_fills_count": 1,
        "unknown_depth_submissions": 0,
        "cancel_latency_samples": 1,
        "max_cancel_latency_ms": 40,
        "feed_stale_trips": 0,
        "feed_disconnect_events": 0,
        "out_of_order_events": 0,
        "incomplete_window_mtm_pnl_micro": 0,
        "windows_total": complete + incomplete,
        "windows_complete": complete,
        "windows_incomplete": incomplete,
        "residual_dust_shares_micro": 0,
        "residual_stranded_shares_micro": 0,
        "reconciliation_diff_micro": 0,
        "pricing_latency": {"p50_ns": 100},
        "risk_latency": {"p50_ns": 100},
        "total_latency": {"p50_ns": 200},
    }


def _write_valid_lifecycle_bundle(
    base_dir: Path,
    prefix: str,
    *,
    input_sha: str,
    cand_settings: dict[str, Any],
    summary_latency_ns: int = 100,
) -> Path:
    jsonl_path = base_dir / f"{prefix}.jsonl"
    manifest_path = base_dir / f"{prefix}.manifest.json"
    fin_path = base_dir / f"{prefix}.finalization.json"

    is_cand = bool(cand_settings["enabled"])
    summary = _sample_summary(
        gate_evals=10 if is_cand else 0,
        gate_acts=1 if is_cand else 0,
    )
    summary["pricing_latency"] = {"p50_ns": summary_latency_ns}

    events = [
        {
            "ts_unix_ms": 1795800010000,
            "mono_ns": 1000,
            "event": "order_lifecycle",
            "payload": {
                "market_slug": "btc-updown-5m-1795800000",
                "event_kind": "submitted",
                "sim_id": 1,
                "outcome": "Up",
                "side": "Buy",
                "price_micro": 490_000,
                "size_micro": 20_000_000,
                "submitted_at_ms": 1795800010000,
                "ack_at_ms": None,
                "cancel_requested_at_ms": None,
                "cancel_ack_at_ms": None,
                "cancel_latency_ms": None,
                "queue_depth_state": "Known",
                "volume_ahead_micro": 10_000_000,
            },
        },
        {
            "ts_unix_ms": 1795800010100,
            "mono_ns": 2000,
            "event": "order_lifecycle",
            "payload": {
                "market_slug": "btc-updown-5m-1795800000",
                "event_kind": "cancel_ack",
                "sim_id": 1,
                "outcome": "Up",
                "side": "Buy",
                "price_micro": 490_000,
                "size_micro": 20_000_000,
                "submitted_at_ms": 1795800010000,
                "ack_at_ms": 1795800010040,
                "cancel_requested_at_ms": 1795800010060,
                "cancel_ack_at_ms": 1795800010100,
                "cancel_latency_ms": 40,
                "queue_depth_state": "Known",
                "volume_ahead_micro": 10_000_000,
            },
        },
        {
            "ts_unix_ms": 1795800020000,
            "mono_ns": 3000,
            "event": "fill",
            "payload": {
                "market_slug": "btc-updown-5m-1795800000",
                "sim_id": 1,
                "outcome": "Up",
                "side": "Buy",
                "price_micro": 490_000,
                "filled_shares_micro": 10_000_000,
                "fill_ts_ms": 1795800020000,
                "is_maker": True,
                "submitted_at_ms": 1795800010000,
                "ack_at_ms": 1795800010040,
                "cancel_requested_at_ms": None,
                "is_partial_fill": True,
                "order_original_size_micro": 20_000_000,
                "order_remaining_size_micro": 10_000_000,
                "queue_depth_state": "Known",
                "volume_ahead_at_submit_micro": 10_000_000,
            },
        },
        {
            "ts_unix_ms": 1795800025000,
            "mono_ns": 4000,
            "event": "fill",
            "payload": {
                "market_slug": "btc-updown-5m-1795800000",
                "sim_id": 2,
                "outcome": "Down",
                "side": "Buy",
                "price_micro": 490_000,
                "filled_shares_micro": 20_000_000,
                "fill_ts_ms": 1795800025000,
                "is_maker": True,
                "submitted_at_ms": 1795800010000,
                "ack_at_ms": 1795800010040,
                "cancel_requested_at_ms": None,
                "is_partial_fill": False,
                "order_original_size_micro": 20_000_000,
                "order_remaining_size_micro": 0,
                "queue_depth_state": "Known",
                "volume_ahead_at_submit_micro": 5_000_000,
            },
        },
        {
            "ts_unix_ms": 1795800025000,
            "mono_ns": 4001,
            "event": "merge",
            "payload": {
                "market_slug": "btc-updown-5m-1795800000",
                "merged_pairs_micro": 20_000_000,
                "avg_cost_up_micro": 490_000,
                "avg_cost_dn_micro": 490_000,
                "pair_cost_micro": 980_000,
                "realized_gain_micro": 400_000,
                "total_merged_micro": 20_000_000,
            },
        },
        {
            "ts_unix_ms": 1795800300000,
            "mono_ns": 5000,
            "event": "window_end",
            "payload": {
                "market_slug": "btc-updown-5m-1795800000",
                "window_index": 1,
                "complete": True,
                "winning_outcome": "Up",
                "net_pnl_micro": 400_000,
                "realized_pnl_micro": 400_000,
                "unrealized_pnl_micro": 0,
                "settlement_pnl_delta_micro": 0,
                "fees_paid_micro": 0,
                "estimated_rebate_micro": 1500,
                "fills_count": 2,
                "merges_count": 1,
                "total_pairs_merged_micro": 20_000_000,
                "flatten_attempts": 0,
                "flattens_executed": 0,
                "flatten_shares_filled_micro": 0,
                "flatten_unavailable_ticks": 0,
                "residual_dust_ticks": 0,
                "residual_q_up_micro": 0,
                "residual_q_dn_micro": 0,
                "max_abs_unpaired_micro": 10_000_000,
                "incomplete_window_mtm_pnl_micro": 0,
                "residual_dust_shares_micro": 0,
                "residual_stranded_shares_micro": 0,
                "entry_gate_evals": 10 if is_cand else 0,
                "entry_gate_activations": 1 if is_cand else 0,
                "entry_gate_suppressions": 0,
                "entry_gate_cancels": 1 if is_cand else 0,
            },
        },
    ]
    if is_cand:
        events.append(
            {
                "ts_unix_ms": 1795800015000,
                "mono_ns": 2500,
                "event": "entry_gate",
                "payload": {
                    "market_slug": "btc-updown-5m-1795800000",
                    "evaluated": True,
                    "activated": True,
                    "spread_micro": 40_000,
                    "trailing_signed_flow_micro": 5_000_000,
                    "eval_ts_ms": 1795800015000,
                    "outcome": "Up",
                    "is_flat": True,
                    "entry_suppressed": False,
                    "resting_quote_canceled": True,
                    "mode": "admit-cancel",
                    "threshold_spread_micro": 30_000,
                    "flow_window_ms": 5_000,
                },
            }
        )
    events.append(
        {
            "ts_unix_ms": 1795800300001,
            "mono_ns": 6000,
            "event": "summary",
            "payload": summary,
        }
    )

    jsonl_bytes = "".join(json.dumps(e) + "\n" for e in events).encode("utf-8")
    jsonl_path.write_bytes(jsonl_bytes)

    manifest = _base_manifest(
        exp_id=f"replay-{'admit-cancel' if is_cand else 'baseline'}-cap_smoke-bbbbbbbbbbbb",
        input_sha=input_sha,
        cand_settings=cand_settings,
    )
    manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)

    fin = {
        "schema_version": 1,
        "experiment_id": manifest["experiment_id"],
        "manifest_sha256": _sha256_bytes(manifest_bytes),
        "end_utc": "2026-11-27T09:05:00Z",
        "output_jsonl_sha256": _sha256_bytes(jsonl_bytes),
        "windows_total": 1,
        "windows_complete": 1,
        "windows_incomplete": 0,
        "reconciliation_ok": True,
        "reconciliation_diff_micro": 0,
        "feed_stale_trips": 0,
        "feed_disconnect_events": 0,
        "out_of_order_events": 0,
        "session_valid": True,
        "invalidation_reasons": [],
    }
    fin_path.write_bytes(json.dumps(fin, indent=2).encode("utf-8"))
    return jsonl_path


def test_build_safe_env_strips_secrets_and_overrides() -> None:
    dirty = {
        "PATH": "/usr/bin",
        "POLY_SIG_TYPE": "3",
        "POLYMARKET_PRIVATE_KEY": "0xsecret",
        "SIGNER_SECRET_KEY": "secret",
        "CLOB_API_KEY": "secret",
        "RELAYER_API_KEY": "secret",
        "CHAINLINK_API_KEY": "secret",
        "EXECUTION_MODE": "canary-live",
        "DRY_RUN": "false",
        "POLYBOLT_ENABLED": "true",
        "ENGINE_GAMMA": "0.99",
        "MAX_ENTRY_PRICE": "0.90",
    }
    safe = ftp.build_safe_env(dirty)
    assert safe["PATH"] == "/usr/bin"
    assert safe["EXECUTION_MODE"] == "paper"
    assert safe["DRY_RUN"] == "true"
    assert safe["POLYBOLT_ENABLED"] == "false"
    for forbidden in (
        "POLY_SIG_TYPE",
        "POLYMARKET_PRIVATE_KEY",
        "SIGNER_SECRET_KEY",
        "CLOB_API_KEY",
        "RELAYER_API_KEY",
        "CHAINLINK_API_KEY",
        "ENGINE_GAMMA",
        "MAX_ENTRY_PRICE",
    ):
        assert forbidden not in safe


def test_holdout_and_dev_dir_guard_blocks_forbidden_paths(tmp_path: Path) -> None:
    for stem in ftp.HOLDOUT_FORBIDDEN_STEMS:
        with pytest.raises(ftp.PipelineError, match="Holdout"):
            ftp.assert_not_holdout_or_dev_path(tmp_path / f"{stem}.jsonl")

    with pytest.raises(ftp.PipelineError, match="Development/Holdout"):
        ftp.assert_not_holdout_or_dev_path(ftp.DEV_CAPTURES_DIR / "any.jsonl")

    with pytest.raises(ftp.PipelineError, match="in-progress"):
        ftp.assert_not_holdout_or_dev_path(tmp_path / "cap.inprogress.jsonl", allow_inprogress=False)


def test_paired_verification_passes_and_catches_tampering_and_nondeterminism(
    tmp_path: Path,
) -> None:
    capture = tmp_path / "cap_smoke.jsonl"
    capture.write_text('{"ts_unix_ms":1,"mono_ns":1,"event":"market_discovered","payload":{}}\n', encoding="utf-8")
    input_sha = ftp.sha256_file(capture)

    b1_jsonl = _write_valid_lifecycle_bundle(
        tmp_path,
        "b1",
        input_sha=input_sha,
        cand_settings=ftp.FROZEN_BASELINE_SETTINGS,
        summary_latency_ns=100,
    )
    b2_jsonl = _write_valid_lifecycle_bundle(
        tmp_path,
        "b2",
        input_sha=input_sha,
        cand_settings=ftp.FROZEN_BASELINE_SETTINGS,
        summary_latency_ns=999,
    )
    c1_jsonl = _write_valid_lifecycle_bundle(
        tmp_path,
        "c1",
        input_sha=input_sha,
        cand_settings=ftp.FROZEN_CANDIDATE_SETTINGS,
        summary_latency_ns=250,
    )

    def _load(p: Path, variant: str) -> dict[str, Any]:
        mp = p.with_suffix(".manifest.json")
        fp = p.with_suffix(".finalization.json")
        errs, m, f = ftp.verify_finalization_integrity(mp, fp, p)
        return {
            "variant": variant,
            "elapsed_secs": 0.1,
            "jsonl_path": str(p),
            "manifest_path": str(mp),
            "finalization_path": str(fp),
            "manifest": m,
            "finalization": f,
            "finalization_errors": errs,
            "parsed": ftp.parse_and_reconcile_lifecycle_jsonl(p, variant),
        }

    bundle_ok = ftp.verify_paired_replay_bundle(
        capture_path=capture,
        baseline1=_load(b1_jsonl, "baseline"),
        candidate=_load(c1_jsonl, "candidate"),
        baseline2=_load(b2_jsonl, "baseline"),
    )
    assert bundle_ok["all_passed"] is True, bundle_ok["errors"]
    assert bundle_ok["deterministic_baseline_repeat"]["identical"] is True

    # Tamper candidate output JSONL -> fails finalization SHA check.
    c1_jsonl.write_text(c1_jsonl.read_text(encoding="utf-8") + " ", encoding="utf-8")
    bundle_tamper = ftp.verify_paired_replay_bundle(
        capture_path=capture,
        baseline1=_load(b1_jsonl, "baseline"),
        candidate=_load(c1_jsonl, "candidate"),
        baseline2=_load(b2_jsonl, "baseline"),
    )
    assert bundle_tamper["all_passed"] is False
    assert any("output_jsonl_sha256 mismatch" in e for e in bundle_tamper["errors"])

    # Introduce non-profiling diff in b2 -> fails deterministic repeat.
    b2_rows = [json.loads(line) for line in b2_jsonl.read_text(encoding="utf-8").splitlines() if line]
    b2_rows[0]["mono_ns"] = 123456
    b2_jsonl.write_text("".join(json.dumps(r) + "\n" for r in b2_rows), encoding="utf-8")
    repeat_errs = ftp.verify_deterministic_repeat(
        _load(b1_jsonl, "baseline")["parsed"]["rows"],
        ftp.parse_and_reconcile_lifecycle_jsonl(b2_jsonl, "baseline")["rows"],
    )
    assert any("differs between baseline runs" in e for e in repeat_errs)


def test_experiment_identity_refuses_binary_or_commit_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-test-v1")
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"binary-v1")

    monkeypatch.setattr(ftp, "resolve_git_state", lambda _cwd=None: ("deadbeef" * 5, False))
    ident = ftp.ensure_or_verify_experiment_identity(dirs, "exp-test-v1", fake_bin, cwd=tmp_path)
    assert ident["experiment_id"] == "exp-test-v1"

    fake_bin.write_bytes(b"binary-v2")
    with pytest.raises(ftp.PipelineError, match="binary_sha256"):
        ftp.ensure_or_verify_experiment_identity(dirs, "exp-test-v1", fake_bin, cwd=tmp_path)


def test_progress_report_detects_duplicates_overlaps_and_gates_performance(
    tmp_path: Path,
) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-prog-v1")
    meta1 = {
        "capture_id": "cap_1",
        "capture_sha256": "1" * 64,
        "utc_days": ["2026-11-27"],
        "window_slugs": ["btc-updown-5m-100", "btc-updown-5m-400"],
        "completed_windows": 2,
        "incomplete_windows": 0,
        "stale_timeouts": 0,
        "disconnects": 0,
        "integrity_ok": True,
    }
    meta2 = {
        "capture_id": "cap_2",
        "capture_sha256": "1" * 64,
        "utc_days": ["2026-11-28"],
        "window_slugs": ["btc-updown-5m-400"],
        "completed_windows": 1,
        "incomplete_windows": 1,
        "stale_timeouts": 1,
        "disconnects": 0,
        "integrity_ok": False,
    }
    ftp.write_immutable_json(dirs.metadata / "cap_1.metadata.json", meta1)
    ftp.write_immutable_json(dirs.metadata / "cap_2.metadata.json", meta2)

    report = ftp.build_progress_report(dirs, include_performance=False)
    assert report["totals"]["total_recordings"] == 2
    assert report["totals"]["distinct_captures"] == 1
    assert report["totals"]["duplicate_captures"] == 1
    assert report["totals"]["overlapping_window_slugs"] == 1
    assert report["totals"]["complete_5m_windows"] == 2
    assert report["totals"]["raw_complete_5m_windows_all_recordings"] == 3
    assert report["totals"]["incomplete_5m_windows"] == 1
    assert report["totals"]["distinct_utc_days"] == 1
    assert report["totals"]["data_quality_failures"] == 1

    with pytest.raises(ftp.PipelineError, match="zero sessions have passed paired verification"):
        ftp.build_progress_report(dirs, include_performance=True)


def test_verify_capture_file_rejects_incomplete_and_truncated_captures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "partial.jsonl"
    rows = [
        {
            "ts_unix_ms": 1795800000000,
            "mono_ns": 100,
            "event": "market_discovered",
            "payload": {"slug": "btc-updown-5m-1795800000", "start_ts_ms": 1795800000000},
        },
        {
            "ts_unix_ms": 1795800000100,
            "mono_ns": 200,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "PolymarketClob"}},
        },
        {
            "ts_unix_ms": 1795800000200,
            "mono_ns": 300,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "BinanceSpot"}},
        },
        {
            "ts_unix_ms": 1795800301000,
            "mono_ns": 400,
            "event": "feeds_summary",
            "payload": {
                "requested_windows": 4,
                "observed_windows": 2,
                "completed_windows": 1,
                "incomplete_windows": 1,
                "shutdown_reason": "interrupted",
                "health": {"ring_overflows": 0, "stale_timeouts": 0, "disconnects": 0},
            },
        },
    ]
    capture.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"bin")
    monkeypatch.setattr(ftp, "assert_no_dotenv", lambda _cwd=None: None)
    monkeypatch.setattr(
        ftp.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
    )

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)
    assert meta["integrity_ok"] is False
    assert any("incomplete_windows=1" in i for i in meta["issues"])
    assert any("completed_lt_requested(1<4)" in i for i in meta["issues"])
    assert any("unexpected_shutdown_reason=interrupted" in i for i in meta["issues"])


def test_record_lock_blocks_live_pid_and_recovers_from_dead_pid(tmp_path: Path) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-lock-v1")
    lock_path = ftp.acquire_record_lock(dirs, "exp-lock-v1")
    assert lock_path.is_file()

    # Live current PID must block a second concurrent acquirer.
    with pytest.raises(ftp.PipelineError, match="refusing concurrent recording"):
        ftp.acquire_record_lock(dirs, "exp-lock-v1")

    ftp.release_record_lock(lock_path)
    assert not lock_path.exists()

    # Stale lock holding a guaranteed-dead PID must be cleaned up automatically.
    lock_path.write_text(
        json.dumps({"pid": 999_999_999, "started_utc": "2026-11-27T00:00:00Z", "experiment_id": "exp-lock-v1"}),
        encoding="utf-8",
    )
    reacquired = ftp.acquire_record_lock(dirs, "exp-lock-v1")
    assert reacquired.is_file()
    assert json.loads(reacquired.read_text(encoding="utf-8"))["pid"] == os.getpid()
    ftp.release_record_lock(reacquired)


def test_atomic_progress_report_writes_cleanly_without_tmp_leftovers(tmp_path: Path) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-atomic-v1")
    report = ftp.write_or_refresh_progress_reports(dirs, include_performance=False)
    assert report["totals"]["total_recordings"] == 0
    assert (dirs.reports / "collection_progress.json").is_file()
    assert (dirs.reports / "collection_progress.md").is_file()
    assert not list(dirs.reports.glob("*.tmp.*"))


def test_verify_capture_accepts_reserved_zero_byte_placeholder_and_protects_nonempty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-replay-placeholder-v1")
    capture = dirs.raw / "cap.jsonl"
    rows = [
        {
            "ts_unix_ms": 1795800000000,
            "mono_ns": 100,
            "event": "market_discovered",
            "payload": {"slug": "btc-updown-5m-1795800000", "start_ts_ms": 1795800000000},
        },
        {
            "ts_unix_ms": 1795800000100,
            "mono_ns": 200,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "PolymarketClob"}},
        },
        {
            "ts_unix_ms": 1795800000200,
            "mono_ns": 300,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "BinanceSpot"}},
        },
        {
            "ts_unix_ms": 1795800301000,
            "mono_ns": 400,
            "event": "feeds_summary",
            "payload": {
                "requested_windows": 1,
                "observed_windows": 1,
                "completed_windows": 1,
                "incomplete_windows": 0,
                "shutdown_reason": "completed_requested_windows",
                "windows": [
                    {
                        "window_index": 1,
                        "slug": "btc-updown-5m-1795800000",
                        "start_ts_ms": 1795800000000,
                        "expiry_ts_ms": 1795800300000,
                        "complete": True,
                    }
                ],
                "health": {"ring_overflows": 0, "stale_timeouts": 0, "disconnects": 0},
            },
        },
    ]
    capture.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"bin")
    monkeypatch.setattr(ftp, "assert_no_dotenv", lambda _cwd=None: None)

    def _fake_feeds_replay(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        out_idx = cmd.index("--replay-out") + 1
        out_path = Path(cmd[out_idx])
        out_path.write_text(
            json.dumps(
                {
                    "ts_unix_ms": 1795800302000,
                    "mono_ns": 500,
                    "event": "replay_verified",
                    "payload": {"total_lines": 4, "non_monotonic_rows": 0},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(ftp.subprocess, "run", _fake_feeds_replay)

    reserved = ftp.reserve_unique_path(dirs.metadata, "cap", ".feeds_replay.jsonl")
    assert reserved.name == "cap.feeds_replay.jsonl"
    assert reserved.exists()
    assert reserved.stat().st_size == 0

    meta = ftp.verify_capture_file(
        capture, binary=fake_bin, feeds_replay_out=reserved, cwd=tmp_path
    )
    assert meta["integrity_ok"] is True
    assert meta["feeds_replay_ok"] is True
    assert meta["feeds_replay_report"] == {"total_lines": 4, "non_monotonic_rows": 0}
    assert reserved.stat().st_size > 0
    populated_content = reserved.read_text(encoding="utf-8")

    # Non-empty existing replay report must still fail closed and never be overwritten.
    with pytest.raises(ftp.PipelineError, match="Refusing to overwrite existing feeds replay report"):
        ftp.verify_capture_file(
            capture, binary=fake_bin, feeds_replay_out=reserved, cwd=tmp_path
        )
    assert reserved.read_text(encoding="utf-8") == populated_content

    # Unique-path reservation allocates -2 alongside the populated report.
    second = ftp.reserve_unique_path(dirs.metadata, "cap", ".feeds_replay.jsonl")
    assert second.name == "cap-2.feeds_replay.jsonl"
    assert second.exists()
    assert second.stat().st_size == 0


def test_experiment_identity_allows_only_allowlisted_tooling_drift_with_same_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-drift-v1")
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"binary-v1")
    base_sha = "4" * 40
    head_sha = "5" * 40

    monkeypatch.setattr(ftp, "resolve_git_state", lambda _cwd=None: (base_sha, False))
    created = ftp.ensure_or_verify_experiment_identity(dirs, "exp-drift-v1", fake_bin, cwd=tmp_path)
    assert created["git_commit_sha"] == base_sha
    identity_path = dirs.metadata / "experiment_identity.json"
    original_identity_bytes = identity_path.read_bytes()

    def _mock_git_run(diff_files: list[str], ancestor_rc: int = 0):
        def _runner(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            if cmd[:3] == ["git", "merge-base", "--is-ancestor"]:
                return subprocess.CompletedProcess(args=cmd, returncode=ancestor_rc, stdout="", stderr="")
            if cmd[:3] == ["git", "diff", "--name-only"]:
                return subprocess.CompletedProcess(
                    args=cmd, returncode=0, stdout="\n".join(diff_files) + "\n", stderr=""
                )
            raise AssertionError(f"unexpected subprocess command: {cmd}")

        return _runner

    # Case A: Allowlisted tooling-only diff + identical binary -> passes & preserves original identity.
    monkeypatch.setattr(ftp, "resolve_git_state", lambda _cwd=None: (head_sha, False))
    monkeypatch.setattr(
        ftp.subprocess,
        "run",
        _mock_git_run(
            ["scripts/forward_test_pipeline.py", "scripts/test_forward_test_pipeline.py"]
        ),
    )
    reused = ftp.ensure_or_verify_experiment_identity(dirs, "exp-drift-v1", fake_bin, cwd=tmp_path)
    assert reused["git_commit_sha"] == base_sha
    assert identity_path.read_bytes() == original_identity_bytes

    # Case B: Diff touching any non-allowlisted file (even in scripts/ or crates/) must fail closed.
    for forbidden_file in ("crates/cli/src/main.rs", "scripts/run_entry_selection_replay.py", "DEFAULTS.json"):
        monkeypatch.setattr(
            ftp.subprocess,
            "run",
            _mock_git_run(["scripts/forward_test_pipeline.py", forbidden_file]),
        )
        with pytest.raises(ftp.PipelineError, match="git_commit_sha"):
            ftp.ensure_or_verify_experiment_identity(dirs, "exp-drift-v1", fake_bin, cwd=tmp_path)

    # Non-ancestor base commit must also fail closed.
    monkeypatch.setattr(
        ftp.subprocess,
        "run",
        _mock_git_run(["scripts/forward_test_pipeline.py"], ancestor_rc=1),
    )
    with pytest.raises(ftp.PipelineError, match="git_commit_sha"):
        ftp.ensure_or_verify_experiment_identity(dirs, "exp-drift-v1", fake_bin, cwd=tmp_path)

    # Case C: Allowlisted diff but changed binary_sha256 must fail closed.
    monkeypatch.setattr(
        ftp.subprocess,
        "run",
        _mock_git_run(["scripts/forward_test_pipeline.py"]),
    )
    fake_bin.write_bytes(b"binary-v2")
    with pytest.raises(ftp.PipelineError, match="binary_sha256"):
        ftp.ensure_or_verify_experiment_identity(dirs, "exp-drift-v1", fake_bin, cwd=tmp_path)

    # Case D: Dirty working tree must fail closed.
    fake_bin.write_bytes(b"binary-v1")
    monkeypatch.setattr(ftp, "resolve_git_state", lambda _cwd=None: (head_sha, True))
    with pytest.raises(ftp.PipelineError, match="uncommitted changes"):
        ftp.ensure_or_verify_experiment_identity(dirs, "exp-drift-v1", fake_bin, cwd=tmp_path)


def test_paired_replay_parser_stream_output_default_and_flag() -> None:
    parser = ftp.build_arg_parser()
    default_args = parser.parse_args(
        ["paired-replay", "--experiment-id", "exp1", "--capture", "cap.jsonl"]
    )
    assert default_args.stream_output is False

    stream_args = parser.parse_args(
        ["paired-replay", "--experiment-id", "exp1", "--capture", "cap.jsonl", "--stream-output"]
    )
    assert stream_args.stream_output is True


def test_run_replay_variant_stream_output_mode_and_failure_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "cap_smoke.jsonl"
    capture.write_text('{"ts_unix_ms":1,"mono_ns":1,"event":"market_discovered","payload":{}}\n', encoding="utf-8")
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"bin")
    monkeypatch.setattr(ftp, "assert_no_dotenv", lambda _cwd=None: None)

    recorded_calls: list[tuple[list[str], dict[str, Any]]] = []

    def _fake_fail(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        recorded_calls.append((cmd, kwargs))
        if kwargs.get("capture_output"):
            return subprocess.CompletedProcess(
                args=cmd, returncode=3, stdout="out-tail", stderr="err-tail"
            )
        return subprocess.CompletedProcess(args=cmd, returncode=3, stdout=None, stderr=None)

    monkeypatch.setattr(ftp.subprocess, "run", _fake_fail)

    with pytest.raises(ftp.PipelineError, match="STDOUT tail:\nout-tail\nSTDERR tail:\nerr-tail"):
        ftp.run_replay_variant(
            binary=fake_bin,
            capture_path=capture,
            out_jsonl=tmp_path / "b_default.jsonl",
            variant="baseline",
            stream_output=False,
            cwd=tmp_path,
        )

    with pytest.raises(ftp.PipelineError, match="see streamed terminal output above"):
        ftp.run_replay_variant(
            binary=fake_bin,
            capture_path=capture,
            out_jsonl=tmp_path / "b_stream.jsonl",
            variant="baseline",
            stream_output=True,
            cwd=tmp_path,
        )

    assert len(recorded_calls) == 2
    default_cmd, default_kwargs = recorded_calls[0]
    stream_cmd, stream_kwargs = recorded_calls[1]
    assert default_kwargs.get("capture_output") is True
    assert default_kwargs.get("text") is True
    assert "capture_output" not in stream_kwargs
    assert default_cmd[:-1] == stream_cmd[:-1] or len(default_cmd) == len(stream_cmd)
    # Identical CLI flags apart from output --jsonl path.
    assert [a for a in default_cmd if "b_default" not in a] == [
        a for a in stream_cmd if "b_stream" not in a
    ]


def test_cmd_paired_replay_prints_stage_progress_and_forwards_stream_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"binary-v1")
    monkeypatch.setattr(ftp, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(ftp, "resolve_git_state", lambda _cwd=None: ("1" * 40, False))

    for exp_id, stream_flag in (("exp-default-v1", False), ("exp-stream-v1", True)):
        out_root = tmp_path / "out"
        dirs = ftp.prepare_experiment_dirs(out_root, exp_id)
        capture = dirs.raw / "cap_smoke.jsonl"
        capture.write_text(
            '{"ts_unix_ms":1,"mono_ns":1,"event":"market_discovered","payload":{}}\n',
            encoding="utf-8",
        )
        input_sha = ftp.sha256_file(capture)

        seen_kwargs: list[dict[str, Any]] = []

        def _fake_replay(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
            seen_kwargs.append(kwargs)
            out_jsonl = Path(cmd[cmd.index("--jsonl") + 1])
            is_cand = "--exp-entry-toxic-mode" in cmd
            _write_valid_lifecycle_bundle(
                out_jsonl.parent,
                out_jsonl.stem,
                input_sha=input_sha,
                cand_settings=(
                    ftp.FROZEN_CANDIDATE_SETTINGS if is_cand else ftp.FROZEN_BASELINE_SETTINGS
                ),
            )
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout=None if stream_flag else "",
                stderr=None if stream_flag else "",
            )

        monkeypatch.setattr(ftp.subprocess, "run", _fake_replay)

        argv = [
            "paired-replay",
            "--experiment-id",
            exp_id,
            "--capture",
            str(capture),
            "--repeat-baseline",
            "--binary",
            str(fake_bin),
            "--out-root",
            str(out_root),
        ]
        if stream_flag:
            argv.append("--stream-output")

        args = ftp.build_arg_parser().parse_args(argv)
        rc = ftp.cmd_paired_replay(args)
        assert rc == 0

        captured = capsys.readouterr().out
        expected_markers = [
            f"[paired-replay] cap_smoke | stage=baseline_run1 | starting (stream_output={stream_flag})...",
            "[paired-replay] cap_smoke | stage=baseline_run1 | done in ",
            f"[paired-replay] cap_smoke | stage=candidate_run1 | starting (stream_output={stream_flag})...",
            "[paired-replay] cap_smoke | stage=candidate_run1 | done in ",
            "gate_acts=1",
            f"[paired-replay] cap_smoke | stage=baseline_run2 | starting (stream_output={stream_flag})...",
            "[paired-replay] cap_smoke | stage=baseline_run2 | done in ",
            "[paired-replay] cap_smoke | stage=verify_bundle | starting...",
            "[paired-replay] cap_smoke | stage=verify_bundle | done | all_passed=True errors=0",
            "[paired-replay] cap_smoke | all_passed=True | report=",
        ]
        positions = [captured.find(marker) for marker in expected_markers]
        assert all(pos >= 0 for pos in positions), f"Missing marker in output:\n{captured}"
        assert positions == sorted(positions), f"Out-of-order markers in output:\n{captured}"

        assert len(seen_kwargs) == 3
        if stream_flag:
            assert all("capture_output" not in kw for kw in seen_kwargs)
        else:
            assert all(kw.get("capture_output") is True for kw in seen_kwargs)

def _write_partial_capture(path: Path, *, ring_overflows: int = 0) -> list[int]:
    base = 1795800000000
    step = 300_000
    starts = [base + i * step for i in range(3)]
    rows: list[dict[str, Any]] = []
    mono = 100
    for idx, start in enumerate(starts):
        rows.append(
            {
                "ts_unix_ms": start,
                "mono_ns": mono,
                "event": "market_discovered",
                "payload": {
                    "slug": f"btc-updown-5m-{start}",
                    "start_ts_ms": start,
                    "expiry_ts_ms": start + step,
                },
            }
        )
        mono += 100
        rows.append(
            {
                "ts_unix_ms": start + 50,
                "mono_ns": mono,
                "event": "book",
                "payload": {"mid_micro": 500_000},
            }
        )
        mono += 100
        rows.append(
            {
                "ts_unix_ms": start + 60,
                "mono_ns": mono,
                "event": "feed_health",
                "payload": {"Ready": {"feed": "PolymarketClob"}},
            }
        )
        mono += 100
    rows.append(
        {
            "ts_unix_ms": base + 100,
            "mono_ns": mono,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "PolymarketClob"}},
        }
    )
    mono += 100
    rows.append(
        {
            "ts_unix_ms": base + 200,
            "mono_ns": mono,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "BinanceSpot"}},
        }
    )
    mono += 100
    windows = [
        {
            "window_index": idx + 1,
            "slug": f"btc-updown-5m-{starts[idx]}",
            "start_ts_ms": starts[idx],
            "expiry_ts_ms": starts[idx] + step,
            "first_event_ts_ms": starts[idx] + 50,
            "last_event_ts_ms": starts[idx] + 50,
            "events_count": 1,
            "post_expiry_events": 0,
            "market_resolved_seen": False,
            "reached_expiry": idx < 2,
            "complete": idx < 2,
            "truncation_reason": None if idx < 2 else "interrupted_before_expiry",
        }
        for idx in range(3)
    ]
    rows.append(
        {
            "ts_unix_ms": starts[2] + 1000,
            "mono_ns": mono,
            "event": "feeds_summary",
            "payload": {
                "requested_windows": 3,
                "observed_windows": 3,
                "completed_windows": 2,
                "incomplete_windows": 1,
                "shutdown_reason": "interrupted",
                "windows": windows,
                "health": {
                    "ring_overflows": ring_overflows,
                    "stale_timeouts": 0,
                    "disconnects": 0,
                    "parse_warnings": 0,
                },
            },
        }
    )
    path.write_text("".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8")
    return starts


def _stub_verify_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"bin")
    monkeypatch.setattr(ftp, "assert_no_dotenv", lambda _cwd=None: None)
    monkeypatch.setattr(
        ftp.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
    )
    return fake_bin


def test_verify_capture_file_keeps_complete_windows_and_flags_incomplete_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "partial.jsonl"
    starts = _write_partial_capture(capture)
    fake_bin = _stub_verify_environment(monkeypatch, tmp_path)

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)

    assert meta["integrity_ok"] is True
    assert meta["hard_issues"] == []
    assert meta["accepted_windows"] == 2
    assert meta["excluded_window_reasons"] == {
        f"btc-updown-5m-{starts[2]}": "incomplete_window"
    }
    assert any("incomplete_windows=1" in i for i in meta["truncation_issues"])
    assert any("completed_lt_requested(2<3)" in i for i in meta["truncation_issues"])
    assert any("unexpected_shutdown_reason=interrupted" in i for i in meta["truncation_issues"])


def test_verify_capture_file_rejects_unattributed_ring_overflows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "degraded.jsonl"
    _write_partial_capture(capture, ring_overflows=13)
    fake_bin = _stub_verify_environment(monkeypatch, tmp_path)

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)

    assert meta["integrity_ok"] is False
    assert any("ring_overflows_unattributed" in i for i in meta["hard_issues"])


def test_truncate_capture_to_retained_windows_keeps_complete_windows_only(tmp_path: Path) -> None:
    capture = tmp_path / "partial.jsonl"
    starts = _write_partial_capture(capture)
    rows = [
        json.loads(line)
        for line in capture.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = rows[-1]["payload"]
    records = [w for w in summary["windows"] if w["complete"]]
    assert len(records) == 2

    dest = tmp_path / "retained.jsonl"
    stats = ftp.truncate_capture_to_retained_windows(capture, dest, records, summary)

    assert stats["accepted_windows"] == 2
    assert stats["excluded_windows"] == 1
    assert stats["excluded_window_slugs"] == [f"btc-updown-5m-{starts[2]}"]

    kept = [
        json.loads(line)
        for line in dest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert kept[-1]["event"] == "feeds_summary"
    assert all(rec["ts_unix_ms"] < starts[2] for rec in kept[:-1])

    payload = kept[-1]["payload"]
    assert payload["requested_windows"] == 2
    assert payload["observed_windows"] == 2
    assert payload["completed_windows"] == 2
    assert payload["incomplete_windows"] == 0
    assert payload["shutdown_reason"] == "completed_requested_windows"
    assert len(payload["windows"]) == 2
    assert [w["slug"] for w in payload["windows"]] == [
        f"btc-updown-5m-{starts[0]}",
        f"btc-updown-5m-{starts[1]}",
    ]

def test_cmd_record_truncates_partial_capture_and_writes_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_root = tmp_path / "logs"
    exp_id = "exp-record-v1"
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_bytes(b"binary-v1")

    monkeypatch.setattr(ftp, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(ftp, "assert_no_dotenv", lambda _cwd=None: None)
    monkeypatch.setattr(ftp, "resolve_git_state", lambda _cwd=None: ("deadbeef" * 5, False))
    monkeypatch.setattr(
        ftp.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
    )

    class _FakeFeeds:
        def __init__(self, cmd: list[str]) -> None:
            self._cmd = cmd

        def wait(self, timeout: float | None = None) -> int:
            out = Path(self._cmd[self._cmd.index("--jsonl") + 1])
            _write_partial_capture(out)
            return 0

    monkeypatch.setattr(ftp.subprocess, "Popen", lambda cmd, **kw: _FakeFeeds(cmd))

    args = argparse.Namespace(
        experiment_id=exp_id,
        windows=3,
        sessions=1,
        gap_secs=0,
        binary=fake_bin,
        out_root=out_root,
    )
    assert ftp.cmd_record(args) == 0

    dirs = ftp.prepare_experiment_dirs(out_root, exp_id)
    raw_names = sorted(p.name for p in dirs.raw.iterdir())
    assert len(raw_names) == 1
    assert raw_names[0].endswith("_2w.jsonl"), raw_names
    assert not raw_names[0].endswith(".incomplete.jsonl")
    assert not any(name.endswith(".trunc.jsonl") for name in raw_names)
    assert not (dirs.root / ".record.lock").exists()

    stem = raw_names[0][: -len(".jsonl")]
    meta = json.loads((dirs.metadata / (stem + ".metadata.json")).read_text(encoding="utf-8"))
    assert meta["integrity_ok"] is True
    assert meta["requested_windows"] == 2
    assert meta["observed_windows"] == 2
    assert meta["completed_windows"] == 2
    assert meta["incomplete_windows"] == 0

    truncation = meta["truncation"]
    assert truncation["accepted_windows"] == 2
    assert truncation["excluded_windows"] == 1
    assert truncation["observed_windows_before_truncation"] == 3
    assert truncation["excluded_window_slugs"] == ["btc-updown-5m-1795800600000"]
    assert truncation["dropped_events"] > 0

    report = ftp.build_progress_report(dirs, include_performance=False)
    assert report["totals"]["complete_5m_windows"] == 2
    assert report["totals"]["truncated_captures"] == 1
    assert report["totals"]["truncated_windows_dropped"] == 1
    assert "Truncated captures | 1" in ftp.render_progress_markdown(report)


def test_progress_report_counts_only_retained_truncations(tmp_path: Path) -> None:
    dirs = ftp.prepare_experiment_dirs(tmp_path, "exp-trunc-v1")
    retained = {
        "capture_id": "cap_retained",
        "capture_sha256": "2" * 64,
        "utc_days": ["2026-11-29"],
        "window_slugs": ["btc-updown-5m-100", "btc-updown-5m-400"],
        "completed_windows": 2,
        "incomplete_windows": 0,
        "stale_timeouts": 0,
        "disconnects": 0,
        "integrity_ok": True,
        "truncation": {"accepted_windows": 2, "excluded_windows": 1},
    }
    rejected = {
        "capture_id": "cap_rejected",
        "capture_sha256": "3" * 64,
        "utc_days": ["2026-11-29"],
        "window_slugs": ["btc-updown-5m-700"],
        "completed_windows": 0,
        "incomplete_windows": 0,
        "stale_timeouts": 0,
        "disconnects": 0,
        "integrity_ok": False,
        "truncation": {
            "accepted_windows": 1,
            "excluded_windows": 1,
            "retained_issues": ["ring_overflows=1"],
        },
    }
    ftp.write_immutable_json(dirs.metadata / "cap_retained.metadata.json", retained)
    ftp.write_immutable_json(dirs.metadata / "cap_rejected.metadata.json", rejected)

    report = ftp.build_progress_report(dirs, include_performance=False)

    assert report["totals"]["complete_5m_windows"] == 2
    assert report["totals"]["truncated_captures"] == 1
    assert report["totals"]["truncated_windows_dropped"] == 1
    assert report["totals"]["data_quality_failures"] == 1

def _write_overflow_capture(
    path: Path, *, window_count: int, overflow_windows: tuple[int, ...]
) -> list[int]:
    base = 1795800000000
    step = 300_000
    starts = [base + i * step for i in range(window_count)]
    rows: list[dict[str, Any]] = []
    mono = 100
    for idx, start in enumerate(starts, start=1):
        rows.append(
            {
                "ts_unix_ms": start,
                "mono_ns": mono,
                "event": "market_discovered",
                "payload": {
                    "slug": f"btc-updown-5m-{start}",
                    "start_ts_ms": start,
                    "expiry_ts_ms": start + step,
                },
            }
        )
        mono += 100
        rows.append(
            {
                "ts_unix_ms": start + 50,
                "mono_ns": mono,
                "event": "book",
                "payload": {"mid_micro": 500_000},
            }
        )
        mono += 100
        rows.append(
            {
                "ts_unix_ms": start + 60,
                "mono_ns": mono,
                "event": "feed_health",
                "payload": {"Ready": {"feed": "PolymarketClob"}},
            }
        )
        mono += 100
        if idx in overflow_windows:
            rows.append(
                {
                    "ts_unix_ms": start + 100,
                    "mono_ns": mono,
                    "event": "feed_health",
                    "payload": {
                        "RingOverflow": {
                            "feed": "BinanceSpot",
                            "dropped_count": 5,
                            "ts_unix_ms": start + 100,
                        }
                    },
                }
            )
            mono += 100
    rows.append(
        {
            "ts_unix_ms": base + 10,
            "mono_ns": mono,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "PolymarketClob"}},
        }
    )
    mono += 100
    rows.append(
        {
            "ts_unix_ms": base + 20,
            "mono_ns": mono,
            "event": "feed_health",
            "payload": {"Ready": {"feed": "BinanceSpot"}},
        }
    )
    mono += 100
    windows = [
        {
            "window_index": idx + 1,
            "slug": f"btc-updown-5m-{starts[idx]}",
            "start_ts_ms": starts[idx],
            "expiry_ts_ms": starts[idx] + step,
            "first_event_ts_ms": starts[idx] + 50,
            "last_event_ts_ms": starts[idx] + 50,
            "events_count": 1,
            "post_expiry_events": 0,
            "market_resolved_seen": False,
            "reached_expiry": True,
            "complete": True,
            "truncation_reason": None,
        }
        for idx in range(window_count)
    ]
    rows.append(
        {
            "ts_unix_ms": starts[-1] + step + 1000,
            "mono_ns": mono,
            "event": "feeds_summary",
            "payload": {
                "requested_windows": window_count,
                "observed_windows": window_count,
                "completed_windows": window_count,
                "incomplete_windows": 0,
                "shutdown_reason": "completed_requested_windows",
                "windows": windows,
                "health": {
                    "ring_overflows": len(overflow_windows),
                    "stale_timeouts": 0,
                    "disconnects": 0,
                    "parse_warnings": 0,
                },
            },
        }
    )
    path.write_text("".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8")
    return starts


def test_verify_capture_file_excludes_overflow_windows_mid_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "overflow.jsonl"
    starts = _write_overflow_capture(capture, window_count=5, overflow_windows=(2, 4))
    fake_bin = _stub_verify_environment(monkeypatch, tmp_path)

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)

    assert meta["integrity_ok"] is True
    assert meta["hard_issues"] == []
    assert meta["accepted_windows"] == 3
    assert meta["excluded_window_reasons"] == {
        f"btc-updown-5m-{starts[1]}": "ring_overflow_events=1",
        f"btc-updown-5m-{starts[3]}": "ring_overflow_events=1",
    }


def _inject_health_event(capture: Path, ts_ms: int, variant: str, feed: str) -> None:
    rows = [
        json.loads(line)
        for line in capture.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = rows.pop()
    rows.append(
        {
            "ts_unix_ms": ts_ms,
            "mono_ns": summary["mono_ns"] - 50,
            "event": "feed_health",
            "payload": {
                variant: {"feed": feed, "reason": "test", "ts_unix_ms": ts_ms}
            },
        }
    )
    rows.append(summary)
    capture.write_text(
        "".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("variant", "feed", "reason"),
    [
        ("Disconnected", "PolymarketClob", "feed_gap_events(disconnects=1)"),
        ("StaleTimeout", "BinanceSpot", "feed_gap_events(stale_timeouts=1)"),
    ],
)
def test_verify_capture_file_excludes_window_with_feed_gap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variant: str,
    feed: str,
    reason: str,
) -> None:
    capture = tmp_path / "gap.jsonl"
    starts = _write_overflow_capture(capture, window_count=4, overflow_windows=())
    _inject_health_event(capture, starts[2] + 1000, variant, feed)
    fake_bin = _stub_verify_environment(monkeypatch, tmp_path)

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)

    assert meta["integrity_ok"] is True
    assert meta["hard_issues"] == []
    assert meta["accepted_windows"] == 3
    assert meta["excluded_window_reasons"] == {f"btc-updown-5m-{starts[2]}": reason}


def test_verify_capture_file_requires_window_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "nowindows.jsonl"
    _write_partial_capture(capture)
    rows = [
        json.loads(line)
        for line in capture.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = rows.pop()
    summary["payload"].pop("windows")
    rows.append(summary)
    capture.write_text(
        "".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8"
    )
    fake_bin = _stub_verify_environment(monkeypatch, tmp_path)

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)

    assert meta["accepted_windows"] == 0
    assert "no_complete_windows_retained" in meta["hard_issues"]


def test_verify_capture_file_excludes_window_without_clob_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "noready.jsonl"
    starts = _write_overflow_capture(capture, window_count=4, overflow_windows=())
    rows = [
        json.loads(line)
        for line in capture.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = rows.pop()
    span_start, span_end = starts[2], starts[2] + 300_000
    rows = [
        rec
        for rec in rows
        if not (
            rec.get("event") == "feed_health"
            and "Ready" in (rec.get("payload") or {})
            and (rec["payload"]["Ready"] or {}).get("feed") == "PolymarketClob"
            and span_start <= int(rec["ts_unix_ms"]) < span_end
        )
    ]
    rows.append(summary)
    capture.write_text(
        "".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8"
    )
    fake_bin = _stub_verify_environment(monkeypatch, tmp_path)

    meta = ftp.verify_capture_file(capture, binary=fake_bin, cwd=tmp_path)

    assert meta["integrity_ok"] is True
    assert meta["hard_issues"] == []
    assert meta["accepted_windows"] == 3
    assert meta["excluded_window_reasons"] == {
        f"btc-updown-5m-{starts[2]}": "clob_ready_missing"
    }


def test_truncate_capture_to_retained_windows_drops_interior_windows(tmp_path: Path) -> None:
    capture = tmp_path / "overflow.jsonl"
    starts = _write_overflow_capture(capture, window_count=5, overflow_windows=(2, 4))
    rows = [
        json.loads(line)
        for line in capture.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = rows[-1]["payload"]
    retained = [
        w for w in summary["windows"] if w["window_index"] not in (2, 4)
    ]

    dest = tmp_path / "retained.jsonl"
    stats = ftp.truncate_capture_to_retained_windows(
        capture, dest, retained, summary, {"w2": "ring_overflow_events=1"}
    )

    assert stats["accepted_windows"] == 3
    assert stats["excluded_windows"] == 2
    assert stats["excluded_window_slugs"] == [
        f"btc-updown-5m-{starts[1]}",
        f"btc-updown-5m-{starts[3]}",
    ]
    assert stats["excluded_window_reasons"] == {"w2": "ring_overflow_events=1"}

    kept = [
        json.loads(line)
        for line in dest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    dropped_spans = [
        (starts[1], starts[2]),
        (starts[3], starts[4]),
    ]
    for rec in kept[:-1]:
        ts_ms = rec["ts_unix_ms"]
        assert not any(begin <= ts_ms < end for begin, end in dropped_spans), ts_ms

    payload = kept[-1]["payload"]
    assert payload["requested_windows"] == 3
    assert payload["observed_windows"] == 3
    assert payload["completed_windows"] == 3
    assert payload["incomplete_windows"] == 0
    assert payload["shutdown_reason"] == "completed_requested_windows"
    assert [w["window_index"] for w in payload["windows"]] == [1, 2, 3]
    assert [w["slug"] for w in payload["windows"]] == [
        f"btc-updown-5m-{starts[0]}",
        f"btc-updown-5m-{starts[2]}",
        f"btc-updown-5m-{starts[4]}",
    ]
