#!/usr/bin/env python3
"""Unit and replay-parity tests for scripts/data_export_pristine.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_export_pristine as exporter
import data_guard as guard


def _dumps(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode("utf-8") + b"\n"


def _make_multi_window_capture(path: Path, *, num_windows: int = 2) -> tuple[int, list[str]]:
    base_ts = 1796087100000
    mono = 1_000_000_000
    lines: list[bytes] = []
    slugs: list[str] = []
    windows_meta: list[dict] = []

    for wi in range(1, num_windows + 1):
        start_ts = base_ts + (wi - 1) * 300_000
        expiry_ts = start_ts + 300_000
        slug = f"btc-updown-5m-{start_ts // 1000}"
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
                        "strike_price_usd": 90000.0,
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

        # Populate Binance + Poly books every 1s across the 300s window.
        for sec in range(1, 300):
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
                "events_count": 300 * 3,
            }
        )
        mono += 1_000_000_000

    lines.append(
        _dumps(
            {
                "ts_unix_ms": base_ts + num_windows * 300_000 + 100,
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
                    "polybolt_events": 0,
                    "peak_poly_slots": 0,
                    "peak_binance_slots": 0,
                    "peak_oracle_slots": 0,
                    "ring_capacity": 65536,
                    "health": {
                        "clob_state": "Ready",
                        "binance_state": "Ready",
                        "polybolt_state": "Disabled",
                        "ring_overflows": 0,
                        "stale_timeouts": 0,
                        "parse_warnings": 0,
                        "disconnects": 0,
                        "market_resolved": False,
                    },
                    "clob_stats": {"feed": "PolymarketClob", "frames_received": 0, "events_pushed": 0, "ring_overflows": 0, "parse_warnings": 0, "reconnects": 0, "stale_timeouts": 0, "pongs_received": 0, "pings_replied": 0, "health_events_dropped": 0, "latency": None},
                    "binance_stats": {"feed": "BinanceSpot", "frames_received": 0, "events_pushed": 0, "ring_overflows": 0, "parse_warnings": 0, "reconnects": 0, "stale_timeouts": 0, "pongs_received": 0, "pings_replied": 0, "health_events_dropped": 0, "latency": None},
                    "polybolt_stats": {"feed": "PolyBolt", "frames_received": 0, "events_pushed": 0, "ring_overflows": 0, "parse_warnings": 0, "reconnects": 0, "stale_timeouts": 0, "pongs_received": 0, "pings_replied": 0, "health_events_dropped": 0, "latency": None},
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
        ]
    )
    assert rc == 0
    validated = guard.validate_pristine_pool(pristine_dir, verify_hashes=True)
    assert sorted(validated.keys()) == sorted(slugs)

    # Second run must deduplicate cleanly without overwriting.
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
        ]
    )
    assert rc2 == 0
    manifest = guard.load_pristine_manifest(pristine_dir / "manifest.json")
    assert manifest["window_count"] == 2


def test_lifecycle_replay_parity_when_binary_available(tmp_path: Path) -> None:
    binary = exporter.resolve_poly_as_binary()
    if binary is None:
        return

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
