#!/usr/bin/env python3
"""Unit and replay-parity tests for scripts/data_export_pristine.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_export_pristine as exporter
import data_guard as guard


def _dumps(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode("utf-8") + b"\n"


def _make_multi_window_capture(
    path: Path,
    *,
    num_windows: int = 2,
    interval: str = "5m",
    base_ts: int = 1796087100000,
) -> tuple[int, list[str]]:
    span_ms = guard.interval_window_ms(interval)
    span_secs = span_ms // 1000
    step_secs = 2 if span_secs > 300 else 1
    mono = 1_000_000_000
    lines: list[bytes] = []
    slugs: list[str] = []
    windows_meta: list[dict] = []

    for wi in range(1, num_windows + 1):
        start_ts = base_ts + (wi - 1) * span_ms
        expiry_ts = start_ts + span_ms
        slug = f"btc-updown-{interval}-{start_ts // 1000}"
        slugs.append(slug)
        lines.append(
            _dumps(
                {
                    "ts_unix_ms": start_ts,
                    "mono_ns": mono,
                    "event": "market_discovered",
                    "payload": {
                        "condition_id": f"0xcond{wi}",
                        "slug": slug,
                        "question": f"Will BTC go up in window {wi}?",
                        "version": "PolyV2",
                        "neg_risk": False,
                        "asset_id_up": f"up{wi}",
                        "asset_id_dn": f"dn{wi}",
                        "tick_size_micro": 10_000,
                        "min_order_size_micro": 5_000_000,
                        "taker_delay_ms": 50,
                        "fee_schedule": {"fee_rate_e6": 50_000, "maker_fee_zero": True},
                        "start_ts_ms": start_ts,
                        "expiry_ts_ms": expiry_ts,
                    },
                }
            )
        )
        if wi == 1:
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": start_ts,
                        "mono_ns": mono + 100,
                        "event": "clock_sync",
                        "payload": {
                            "source": "binance_rest_ms",
                            "local_unix_ms": start_ts,
                            "exchange_unix_ms": start_ts,
                            "offset_ms": 0,
                            "clob_offset_ms": 0,
                            "binance_offset_ms": 0,
                            "binance_error": None,
                            "clob_error": None,
                            "drift_exceeded": False,
                        },
                    }
                )
            )
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": start_ts,
                        "mono_ns": mono + 200,
                        "event": "feed_health",
                        "payload": {
                            "Ready": {
                                "feed": "BinanceSpot",
                                "ts_unix_ms": start_ts,
                                "mono_ns": mono + 200,
                            }
                        },
                    }
                )
            )
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": start_ts,
                        "mono_ns": mono + 300,
                        "event": "feed_health",
                        "payload": {
                            "Ready": {
                                "feed": "PolymarketClob",
                                "ts_unix_ms": start_ts,
                                "mono_ns": mono + 300,
                            }
                        },
                    }
                )
            )

        # Populate Binance + Poly books across the window within max_line_gap_ms.
        for sec in range(1, span_secs, step_secs):
            ts = start_ts + sec * 1000
            mono += 1_000_000_000
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": ts,
                        "mono_ns": mono,
                        "event": "binance_tick",
                        "payload": {
                            "BookTicker": {
                                "bid_e8": 9_000_000_000_000 + sec * 1000,
                                "ask_e8": 9_000_000_100_000 + sec * 1000,
                                "bid_qty_e8": 100_000_000,
                                "ask_qty_e8": 100_000_000,
                                "update_id": wi * 10_000 + sec,
                                "rx_mono_ns": mono,
                            }
                        },
                    }
                )
            )
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": ts,
                        "mono_ns": mono + 10_000,
                        "event": "poly_book",
                        "payload": {
                            "BookSnapshot": {
                                "outcome": "Up",
                                "book": {
                                    "outcome": "Up",
                                    "bids": [{"price": 500_000, "size": 10_000_000}],
                                    "asks": [{"price": 520_000, "size": 10_000_000}],
                                    "last_update_ns": mono + 10_000,
                                    "exchange_ts_ms": ts,
                                },
                                "rx_mono_ns": mono + 10_000,
                                "exch_ts_ms": ts,
                                "epoch": wi - 1,
                            }
                        },
                    }
                )
            )
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": ts,
                        "mono_ns": mono + 20_000,
                        "event": "poly_book",
                        "payload": {
                            "BookSnapshot": {
                                "outcome": "Down",
                                "book": {
                                    "outcome": "Down",
                                    "bids": [{"price": 480_000, "size": 10_000_000}],
                                    "asks": [{"price": 500_000, "size": 10_000_000}],
                                    "last_update_ns": mono + 20_000,
                                    "exchange_ts_ms": ts,
                                },
                                "rx_mono_ns": mono + 20_000,
                                "exch_ts_ms": ts,
                                "epoch": wi - 1,
                            }
                        },
                    }
                )
            )

        # Post-expiry settlement tick for the last window.
        if wi == num_windows:
            mono += 1_000_000_000
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": expiry_ts + 50,
                        "mono_ns": mono,
                        "event": "binance_tick",
                        "payload": {
                            "BookTicker": {
                                "bid_e8": 9_000_300_000_000,
                                "ask_e8": 9_000_300_100_000,
                                "bid_qty_e8": 100_000_000,
                                "ask_qty_e8": 100_000_000,
                                "update_id": 999999,
                                "rx_mono_ns": mono,
                            }
                        },
                    }
                )
            )

        windows_meta.append(
            {
                "window_index": wi,
                "slug": slug,
                "start_ts_ms": start_ts,
                "expiry_ts_ms": expiry_ts,
                "complete": True,
                "reached_expiry": True,
                "events_count": len(range(1, span_secs, step_secs)) * 3,
            }
        )
        mono += 1_000_000_000

    lines.append(
        _dumps(
            {
                "ts_unix_ms": base_ts + num_windows * span_ms + 100,
                "mono_ns": mono + 100,
                "event": "feeds_summary",
                "payload": {
                    "market_slug": slugs[0],
                    "poly_books": 0,
                    "poly_price_changes": 0,
                    "poly_trades": 0,
                    "poly_tick_changes": 0,
                    "poly_bba": 0,
                    "binance_tickers": 0,
                    "binance_trades": 0,
                    "peak_poly_slots": 0,
                    "peak_binance_slots": 0,
                    "ring_capacity": 65536,
                    "health": {
                        "clob_state": "Ready",
                        "binance_state": "Ready",
                        "ring_overflows": 0,
                        "stale_timeouts": 0,
                        "parse_warnings": 0,
                        "disconnects": 0,
                        "market_resolved": False,
                    },
                    "clob_stats": {"feed": "PolymarketClob", "frames_received": 0, "events_pushed": 0, "ring_overflows": 0, "parse_warnings": 0, "reconnects": 0, "stale_timeouts": 0, "pongs_received": 0, "pings_replied": 0, "health_events_dropped": 0, "latency": None},
                    "binance_stats": {"feed": "BinanceSpot", "frames_received": 0, "events_pushed": 0, "ring_overflows": 0, "parse_warnings": 0, "reconnects": 0, "stale_timeouts": 0, "pongs_received": 0, "pings_replied": 0, "health_events_dropped": 0, "latency": None},
                    "requested_windows": num_windows,
                    "observed_windows": num_windows,
                    "completed_windows": num_windows,
                    "incomplete_windows": 0,
                    "shutdown_reason": "completed_requested_windows",
                    "windows": windows_meta,
                },
            }
        )
    )
    path.write_bytes(b"".join(lines))
    return base_ts, slugs


def test_export_and_dedup(tmp_path: Path) -> None:
    cap = tmp_path / "synthetic_2w.jsonl"
    _, slugs = _make_multi_window_capture(cap, num_windows=2)
    pristine_dir = tmp_path / "pristine"
    quarantine_dir = tmp_path / "quarantine"
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")

    ok_proc = mock.MagicMock(returncode=0, stdout="", stderr="")
    with mock.patch("subprocess.run", return_value=ok_proc):
        rc = exporter.main(
            [
                "--capture",
                str(cap),
                "--source-origin",
                "unit-test",
                "--pristine-dir",
                str(pristine_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--binary",
                str(fake_bin),
                "--no-seal",
            ]
        )
    assert rc == 0
    validated = guard.validate_pristine_pool(pristine_dir, verify_hashes=True)
    assert sorted(validated.keys()) == sorted(slugs)

    # Second run must deduplicate cleanly without overwriting.
    with mock.patch("subprocess.run", return_value=ok_proc):
        rc2 = exporter.main(
            [
                "--capture",
                str(cap),
                "--source-origin",
                "unit-test",
                "--pristine-dir",
                str(pristine_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--binary",
                str(fake_bin),
                "--no-seal",
            ]
        )
    assert rc2 == 0
    manifest = guard.load_pristine_manifest(pristine_dir / "manifest.json")
    assert manifest["window_count"] == 2


def test_lifecycle_replay_parity_when_binary_available(tmp_path: Path) -> None:
    binary = exporter.resolve_poly_as_binary()
    assert binary is not None, (
        "poly-as binary not found; build with `cargo build -p cli` before running pytest scripts"
    )

    cap = tmp_path / "parity_2w.jsonl"
    _, slugs = _make_multi_window_capture(cap, num_windows=2)
    pristine_dir = tmp_path / "pristine"
    quarantine_dir = tmp_path / "quarantine"

    assert (
        exporter.main(
            [
                "--capture",
                str(cap),
                "--source-origin",
                "parity-test",
                "--pristine-dir",
                str(pristine_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--binary",
                str(binary),
                "--no-seal",
            ]
        )
        == 0
    )

    multi_log = tmp_path / "multi_lifecycle.jsonl"
    proc_multi = subprocess.run(
        [
            str(binary),
            "lifecycle",
            "--source",
            "replay",
            "--input",
            str(cap),
            "--jsonl",
            str(multi_log),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_multi.returncode == 0, proc_multi.stderr
    multi_ends = _window_ends(multi_log)
    assert sorted(multi_ends) == sorted(slugs)

    validated = guard.validate_pristine_pool(pristine_dir, verify_hashes=True)
    for slug in slugs:
        one_log = tmp_path / f"{slug}_lifecycle.jsonl"
        proc_one = subprocess.run(
            [
                str(binary),
                "lifecycle",
                "--source",
                "replay",
                "--input",
                str(validated[slug]),
                "--jsonl",
                str(one_log),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc_one.returncode == 0, proc_one.stderr
        assert one_log.is_file()
        one_ends = _window_ends(one_log)
        assert list(one_ends) == [slug]
        multi_end, one_end = multi_ends[slug], one_ends[slug]
        assert multi_end["complete"] is True
        assert one_end["complete"] is True
        assert one_end["winning_outcome"] == multi_end["winning_outcome"]
        assert one_end["fills_count"] == multi_end["fills_count"]
        assert one_end["realized_pnl_micro"] == multi_end["realized_pnl_micro"]


def _window_ends(lifecycle_log: Path) -> dict[str, dict]:
    ends: dict[str, dict] = {}
    for line in lifecycle_log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("event") == "window_end":
            payload = rec["payload"]
            ends[payload["market_slug"]] = payload
    return ends


def test_settlement_tick_captured_after_intervening_book_event(tmp_path: Path) -> None:
    cap = tmp_path / "settle_1w.jsonl"
    base_ts, slugs = _make_multi_window_capture(cap, num_windows=1)
    expiry_ts = base_ts + 300_000
    lines = cap.read_bytes().splitlines(keepends=True)
    tick_idx = next(
        i for i, ln in enumerate(lines) if json.loads(ln)["ts_unix_ms"] == expiry_ts + 50
    )
    tick_mono = json.loads(lines[tick_idx])["mono_ns"]
    stray_book = _dumps(
        {
            "ts_unix_ms": expiry_ts + 10,
            "mono_ns": tick_mono - 1_000,
            "event": "poly_book",
            "payload": {
                "BookSnapshot": {
                    "outcome": "Up",
                    "book": {
                        "outcome": "Up",
                        "bids": [{"price": 500_000, "size": 10_000_000}],
                        "asks": [{"price": 520_000, "size": 10_000_000}],
                        "last_update_ns": tick_mono - 1_000,
                        "exchange_ts_ms": expiry_ts + 10,
                    },
                    "rx_mono_ns": tick_mono - 1_000,
                    "exch_ts_ms": expiry_ts + 10,
                    "epoch": 0,
                }
            },
        }
    )
    lines.insert(tick_idx, stray_book)
    cap.write_bytes(b"".join(lines))

    _, windows = exporter.gate.load_windows_from_jsonl(cap)
    pristine_dir = tmp_path / "pristine"
    manifest = exporter.load_or_init_manifest(pristine_dir / "manifest.json")
    res = exporter.export_capture(
        cap.stem,
        cap,
        windows,
        source_origin="unit-test",
        pristine_dir=pristine_dir,
        quarantine_dir=tmp_path / "quarantine",
        manifest=manifest,
        binary=None,
        seal_files=False,
    )
    assert res["exported"] == 1, res
    out = pristine_dir / manifest["windows_by_slug"][slugs[0]]["filename"]
    ts_events = [
        (json.loads(ln)["ts_unix_ms"], json.loads(ln)["event"])
        for ln in out.read_bytes().splitlines()
    ]
    assert (expiry_ts + 50, "binance_tick") in ts_events
    assert (expiry_ts + 10, "poly_book") not in ts_events


def test_export_fails_closed_when_binary_missing(tmp_path: Path) -> None:
    cap = tmp_path / "nobin_2w.jsonl"
    _make_multi_window_capture(cap, num_windows=2)
    rc = exporter.main(
        [
            "--capture",
            str(cap),
            "--binary",
            str(tmp_path / "missing-poly-as.exe"),
            "--pristine-dir",
            str(tmp_path / "pristine"),
            "--quarantine-dir",
            str(tmp_path / "quarantine"),
        ]
    )
    assert rc == 1
    assert not (tmp_path / "pristine" / "manifest.json").exists()


def test_write_manifest_atomic_merges_external_entries(tmp_path: Path) -> None:
    pristine_dir = tmp_path / "pristine"
    manifest_path = pristine_dir / "manifest.json"
    external_entry = {
        "slug": "btc-updown-5m-1796086800",
        "filename": "2026-12-01_btc-updown-5m-1796086800_1w.jsonl",
        "utc_date": "2026-12-01",
        "start_ts_ms": 1796086800000,
        "expiry_ts_ms": 1796087100000,
        "byte_size": 100,
        "sha256": "a" * 64,
        "source_capture_id": "cap-ext",
        "source_window_index": 1,
        "source_origin": "external",
        "gate": {
            "span_ms": 300_000,
            "head_ms": 100,
            "tail_ms": 100,
            "max_book_silence_ms": 100,
            "max_line_gap_ms": 100,
            "out_of_order": 0,
            "partial_lines": 0,
            "warn": [],
        },
        "exported_utc": "2026-12-03T00:00:00Z",
    }
    local_entry = dict(external_entry)
    local_entry["slug"] = "btc-updown-5m-1796087100"
    local_entry["filename"] = "2026-12-01_btc-updown-5m-1796087100_1w.jsonl"
    local_entry["start_ts_ms"] = 1796087100000
    local_entry["expiry_ts_ms"] = 1796087400000

    exporter.write_manifest_atomic(
        manifest_path,
        {
            "schema_version": 1,
            "updated_utc": "2026-12-03T00:00:00Z",
            "window_count": 1,
            "windows_by_slug": {external_entry["slug"]: external_entry},
        },
    )
    exporter.write_manifest_atomic(
        manifest_path,
        {
            "schema_version": 1,
            "updated_utc": "2026-12-03T00:00:00Z",
            "window_count": 1,
            "windows_by_slug": {local_entry["slug"]: local_entry},
        },
    )
    merged = guard.load_pristine_manifest(manifest_path)
    assert merged["window_count"] == 2
    assert external_entry["slug"] in merged["windows_by_slug"]
    assert local_entry["slug"] in merged["windows_by_slug"]


def test_export_rejects_source_missing_ready_or_clock_drift(tmp_path: Path) -> None:
    no_ready = tmp_path / "no_ready.jsonl"
    _make_multi_window_capture(no_ready, num_windows=1)
    kept = [
        ln
        for ln in no_ready.read_text(encoding="utf-8").splitlines()
        if json.loads(ln)["event"] != "feed_health"
    ]
    no_ready.write_text("\n".join(kept) + "\n", encoding="utf-8")

    drift = tmp_path / "drift.jsonl"
    _make_multi_window_capture(drift, num_windows=1)
    drift_lines = []
    for ln in drift.read_text(encoding="utf-8").splitlines():
        rec = json.loads(ln)
        if rec["event"] == "clock_sync":
            rec["payload"]["drift_exceeded"] = True
        drift_lines.append(json.dumps(rec, separators=(",", ":")))
    drift.write_text("\n".join(drift_lines) + "\n", encoding="utf-8")

    for bad_cap, expected_prefix in (
        (no_ready, "source_feed_ready_missing"),
        (drift, "source_clock_drift_exceeded"),
    ):
        pristine_dir = tmp_path / f"p_{bad_cap.stem}"
        manifest = exporter.load_or_init_manifest(pristine_dir / "manifest.json")
        _, windows = exporter.gate.load_windows_from_jsonl(bad_cap)
        res = exporter.export_capture(
            bad_cap.stem,
            bad_cap,
            windows,
            source_origin="unit-test",
            pristine_dir=pristine_dir,
            quarantine_dir=tmp_path / "quarantine",
            manifest=manifest,
            binary=None,
            seal_files=False,
        )
        assert res["exported"] == 0
        assert any(
            r.startswith(expected_prefix) for q in res["quarantined"] for r in q["reasons"]
        )
        assert not list(pristine_dir.glob("*.jsonl"))


def test_export_15m_real_poly_as_replay_parity_and_pool_isolation(tmp_path: Path) -> None:
    binary = exporter.resolve_poly_as_binary()
    assert binary is not None, "poly-as binary must be built before running replay parity test"

    cap_15m = tmp_path / "05-12_03-45-00Z_15m_1w.jsonl"
    _, slugs_15m = _make_multi_window_capture(cap_15m, num_windows=1, interval="15m")

    pristine_15m = tmp_path / "pristine-15m"
    quarantine_15m = tmp_path / "quarantine-15m"
    rc = exporter.main(
        [
            "--capture",
            str(cap_15m),
            "--interval",
            "15m",
            "--pristine-dir",
            str(pristine_15m),
            "--quarantine-dir",
            str(quarantine_15m),
            "--source-origin",
            "unit-test-15m",
            "--no-seal",
        ]
    )
    assert rc == 0
    manifest = guard.load_pristine_manifest(pristine_15m / "manifest.json", expected_span_ms=900_000)
    assert manifest["window_span_ms"] == 900_000
    assert manifest["window_count"] == 1
    assert slugs_15m[0] in manifest["windows_by_slug"]
    validated = guard.validate_pristine_pool(
        pristine_15m, verify_hashes=True, expected_span_ms=900_000
    )
    assert len(validated) == 1

    # Exporting a 5m capture into the 15m pristine pool must fail closed.
    cap_5m = tmp_path / "05-12_04-00-00Z_5m_1w.jsonl"
    _make_multi_window_capture(cap_5m, num_windows=1, interval="5m")
    try:
        exporter.main(
            [
                "--capture",
                str(cap_5m),
                "--interval",
                "5m",
                "--pristine-dir",
                str(pristine_15m),
                "--quarantine-dir",
                str(quarantine_15m),
            ]
        )
        raise AssertionError("expected DatasetGuardError when mixing 5m into 15m pool")
    except guard.DatasetGuardError:
        pass


def test_load_or_init_manifest_preserves_15m_span_on_empty_legacy_manifest(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_utc": "2026-12-03T00:00:00Z",
                "window_count": 0,
                "windows_by_slug": {},
            }
        ),
        encoding="utf-8",
    )
    loaded = exporter.load_or_init_manifest(manifest_path, window_ms=900_000)
    assert loaded["window_span_ms"] == 900_000


def test_export_delete_raw_removes_source_and_sidecar_after_verified_export(
    tmp_path: Path,
) -> None:
    cap = tmp_path / "raw_2w.jsonl"
    _, slugs = _make_multi_window_capture(cap, num_windows=2)
    sidecar = cap.with_suffix(".metadata.json")
    sidecar.write_text('{"capture_id": "raw_2w"}\n', encoding="utf-8")
    pristine_dir = tmp_path / "pristine"
    quarantine_dir = tmp_path / "quarantine"
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")

    ok_proc = mock.MagicMock(returncode=0, stdout="", stderr="")
    with mock.patch("subprocess.run", return_value=ok_proc):
        rc = exporter.main(
            [
                "--capture",
                str(cap),
                "--source-origin",
                "unit-test",
                "--pristine-dir",
                str(pristine_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--binary",
                str(fake_bin),
                "--delete-raw",
                "--no-seal",
            ]
        )
    assert rc == 0
    assert not cap.exists()
    assert not sidecar.exists()
    validated = guard.validate_pristine_pool(pristine_dir, verify_hashes=True)
    assert sorted(validated.keys()) == sorted(slugs)


def test_export_delete_raw_noop_on_dry_run_and_keeps_raw_when_zero_exported(
    tmp_path: Path,
) -> None:
    cap_dry = tmp_path / "dry_1w.jsonl"
    _make_multi_window_capture(cap_dry, num_windows=1)
    rc_dry = exporter.main(
        [
            "--capture",
            str(cap_dry),
            "--pristine-dir",
            str(tmp_path / "pristine_dry"),
            "--quarantine-dir",
            str(tmp_path / "quarantine_dry"),
            "--dry-run",
            "--delete-raw",
        ]
    )
    assert rc_dry == 0
    assert cap_dry.is_file()

    cap_bad = tmp_path / "drift_1w.jsonl"
    _make_multi_window_capture(cap_bad, num_windows=1)
    drift_lines = []
    for ln in cap_bad.read_text(encoding="utf-8").splitlines():
        rec = json.loads(ln)
        if rec["event"] == "clock_sync":
            rec["payload"]["drift_exceeded"] = True
        drift_lines.append(json.dumps(rec, separators=(",", ":")))
    cap_bad.write_text("\n".join(drift_lines) + "\n", encoding="utf-8")

    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")
    ok_proc = mock.MagicMock(returncode=0, stdout="", stderr="")
    with mock.patch("subprocess.run", return_value=ok_proc):
        rc_bad = exporter.main(
            [
                "--capture",
                str(cap_bad),
                "--pristine-dir",
                str(tmp_path / "pristine_bad"),
                "--quarantine-dir",
                str(tmp_path / "quarantine_bad"),
                "--binary",
                str(fake_bin),
                "--delete-raw",
                "--no-seal",
            ]
        )
    assert rc_bad == 0
    assert cap_bad.is_file()


def test_cleanup_exported_raw_refuses_missing_pristine_file_or_inside_pristine_dir(
    tmp_path: Path,
) -> None:
    pristine_dir = tmp_path / "pristine"
    pristine_dir.mkdir()
    manifest_path = pristine_dir / "manifest.json"

    inside = pristine_dir / "2026-12-01_btc-updown-5m-1796087100_1w.jsonl"
    inside.write_text("{}", encoding="utf-8")
    res_inside = exporter.cleanup_exported_raw(
        inside,
        exported_slugs=["btc-updown-5m-1796087100"],
        skipped_slugs=[],
        pristine_dir=pristine_dir,
        manifest_path=manifest_path,
    )
    assert res_inside["deleted"] is False
    assert res_inside["reason"] == "inside_pristine_dir"
    assert inside.is_file()

    raw_cap = tmp_path / "raw.jsonl"
    raw_cap.write_text("{}", encoding="utf-8")
    exporter.write_manifest_atomic(
        manifest_path,
        {
            "schema_version": 1,
            "updated_utc": "2026-12-03T00:00:00Z",
            "window_count": 1,
            "windows_by_slug": {
                "btc-updown-5m-1796087100": {
                    "slug": "btc-updown-5m-1796087100",
                    "filename": "2026-12-01_btc-updown-5m-1796087100_1w.jsonl",
                    "utc_date": "2026-12-01",
                    "start_ts_ms": 1796087100000,
                    "expiry_ts_ms": 1796087400000,
                    "byte_size": 100,
                    "sha256": "a" * 64,
                    "source_capture_id": "raw",
                    "source_window_index": 1,
                    "source_origin": "unit-test",
                    "gate": {
                        "span_ms": 300_000,
                        "head_ms": 100,
                        "tail_ms": 100,
                        "max_book_silence_ms": 100,
                        "max_line_gap_ms": 100,
                        "out_of_order": 0,
                        "partial_lines": 0,
                        "warn": [],
                    },
                    "exported_utc": "2026-12-03T00:00:00Z",
                }
            },
        },
    )
    res_missing = exporter.cleanup_exported_raw(
        raw_cap,
        exported_slugs=["btc-updown-5m-1796087100"],
        skipped_slugs=[],
        pristine_dir=pristine_dir,
        manifest_path=manifest_path,
    )
    assert res_missing["deleted"] is False
    assert res_missing["reason"] == "unverified_pristine_window:btc-updown-5m-1796087100"
    assert raw_cap.is_file()


def test_export_capture_seals_files_and_allows_subsequent_append(tmp_path: Path) -> None:
    cap1 = tmp_path / "cap1.jsonl"
    _, slugs1 = _make_multi_window_capture(cap1, num_windows=1, base_ts=1796087100000)
    cap2 = tmp_path / "cap2.jsonl"
    _, slugs2 = _make_multi_window_capture(cap2, num_windows=1, base_ts=1796087400000)
    pristine_dir = tmp_path / "pristine"
    quarantine_dir = tmp_path / "quarantine"
    manifest_path = pristine_dir / "manifest.json"

    try:
        manifest1 = exporter.load_or_init_manifest(manifest_path)
        _, win1 = exporter.gate.load_windows_from_jsonl(cap1)
        res1 = exporter.export_capture(
            cap1.stem,
            cap1,
            win1,
            source_origin="unit-test-seal-1",
            pristine_dir=pristine_dir,
            quarantine_dir=quarantine_dir,
            manifest=manifest1,
            binary=None,
            seal_files=True,
        )
        assert res1["exported"] == 1
        exporter.write_manifest_atomic(manifest_path, manifest1)
        file1 = pristine_dir / manifest1["windows_by_slug"][slugs1[0]]["filename"]
        assert guard.is_pristine_file_sealed(file1) is True
        if os.name == "nt":
            with pytest.raises(PermissionError):
                file1.unlink()
        assert file1.read_bytes()

        # Second export must append cleanly into the already-sealed pristine_dir.
        manifest2 = exporter.load_or_init_manifest(manifest_path)
        _, win2 = exporter.gate.load_windows_from_jsonl(cap2)
        res2 = exporter.export_capture(
            cap2.stem,
            cap2,
            win2,
            source_origin="unit-test-seal-2",
            pristine_dir=pristine_dir,
            quarantine_dir=quarantine_dir,
            manifest=manifest2,
            binary=None,
            seal_files=True,
        )
        assert res2["exported"] == 1
        exporter.write_manifest_atomic(manifest_path, manifest2)
        file2 = pristine_dir / manifest2["windows_by_slug"][slugs2[0]]["filename"]

        final_manifest = guard.load_pristine_manifest(manifest_path)
        assert final_manifest["window_count"] == 2
        assert guard.is_pristine_file_sealed(file1) is True
        assert guard.is_pristine_file_sealed(file2) is True
    finally:
        for fp in pristine_dir.glob("*_1w.jsonl"):
            guard.unseal_pristine_path(fp)
        if pristine_dir.exists():
            guard.unseal_pristine_path(pristine_dir)


def test_write_manifest_atomic_refuses_to_overwrite_existing_slug(tmp_path: Path) -> None:
    pristine_dir = tmp_path / "pristine"
    manifest_path = pristine_dir / "manifest.json"
    entry = {
        "slug": "btc-updown-5m-1796086800",
        "filename": "2026-12-01_btc-updown-5m-1796086800_1w.jsonl",
        "utc_date": "2026-12-01",
        "start_ts_ms": 1796086800000,
        "expiry_ts_ms": 1796087100000,
        "byte_size": 100,
        "sha256": "a" * 64,
        "source_capture_id": "cap-ext",
        "source_window_index": 1,
        "source_origin": "external",
        "gate": {
            "span_ms": 300_000,
            "head_ms": 100,
            "tail_ms": 100,
            "max_book_silence_ms": 100,
            "max_line_gap_ms": 100,
            "out_of_order": 0,
            "partial_lines": 0,
            "warn": [],
        },
        "exported_utc": "2026-12-03T00:00:00Z",
    }
    exporter.write_manifest_atomic(
        manifest_path,
        {
            "schema_version": 1,
            "updated_utc": "2026-12-03T00:00:00Z",
            "window_count": 1,
            "windows_by_slug": {entry["slug"]: entry},
        },
    )
    tampered = dict(entry)
    tampered["sha256"] = "b" * 64
    with pytest.raises(guard.DatasetGuardError, match="Refusing to overwrite existing manifest"):
        exporter.write_manifest_atomic(
            manifest_path,
            {
                "schema_version": 1,
                "updated_utc": "2026-12-03T00:00:00Z",
                "window_count": 1,
                "windows_by_slug": {tampered["slug"]: tampered},
            },
        )
    assert guard.load_pristine_manifest(manifest_path)["windows_by_slug"][entry["slug"]]["sha256"] == "a" * 64


def test_export_capture_refuses_to_overwrite_existing_pristine_file(tmp_path: Path) -> None:
    cap = tmp_path / "cap.jsonl"
    base_ts, slugs = _make_multi_window_capture(cap, num_windows=1)
    pristine_dir = tmp_path / "pristine"
    pristine_dir.mkdir()
    utc_date = exporter._utc_date_from_ms(base_ts)
    existing = pristine_dir / f"{utc_date}_{slugs[0]}_1w.jsonl"
    sentinel = b'{"sentinel":"do-not-overwrite"}\n'
    existing.write_bytes(sentinel)

    manifest = exporter.load_or_init_manifest(pristine_dir / "manifest.json")
    _, windows = exporter.gate.load_windows_from_jsonl(cap)
    with pytest.raises(guard.DatasetGuardError, match="Refusing to overwrite"):
        exporter.export_capture(
            cap.stem,
            cap,
            windows,
            source_origin="unit-test-overwrite",
            pristine_dir=pristine_dir,
            quarantine_dir=tmp_path / "quarantine",
            manifest=manifest,
            binary=None,
            seal_files=False,
        )
    assert existing.read_bytes() == sentinel
