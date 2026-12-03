#!/usr/bin/env python3
"""Unit tests for scripts/data_clean_gate.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_clean_gate as gate
import data_guard as guard


def _dumps(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode("utf-8")


def _write_1w_jsonl(
    path: Path,
    *,
    start_ts: int = 1796087100000,
    out_of_order: bool = False,
    partial_line: bool = False,
    silence_ms: int = 1000,
) -> None:
    expiry_ts = start_ts + 300_000
    lines: list[bytes] = []
    lines.append(
        _dumps(
            {
                "ts_unix_ms": start_ts,
                "mono_ns": 1000,
                "event": "market_discovered",
                "payload": {"slug": "btc-updown-5m-test"},
            }
        )
        + b"\n"
    )
    # Book events spaced by silence_ms, covering edges within 500ms.
    ts = start_ts + 500
    mono = 2000
    while ts <= expiry_ts - 500:
        lines.append(
            _dumps(
                {
                    "ts_unix_ms": ts,
                    "mono_ns": mono,
                    "event": "poly_book",
                    "payload": {"side": "up"},
                }
            )
            + b"\n"
        )
        if out_of_order and ts == start_ts + 500 + silence_ms:
            lines.append(
                _dumps(
                    {
                        "ts_unix_ms": ts - 10,
                        "mono_ns": mono + 1,
                        "event": "poly_book",
                        "payload": {"side": "up"},
                    }
                )
                + b"\n"
            )
        ts += silence_ms
        mono += silence_ms * 1_000_000
    if partial_line:
        lines.append(
            _dumps(
                {
                    "ts_unix_ms": expiry_ts - 200,
                    "mono_ns": mono + 10,
                    "event": "binance_tick",
                }
            )[:-3]
            + b"\n"
        )
    lines.append(
        _dumps(
            {
                "ts_unix_ms": expiry_ts + 100,
                "mono_ns": mono + 100,
                "event": "feeds_summary",
                "payload": {
                    "windows": [
                        {
                            "window_index": 1,
                            "slug": "btc-updown-5m-test",
                            "start_ts_ms": start_ts,
                            "expiry_ts_ms": expiry_ts,
                            "complete": True,
                            "reached_expiry": True,
                            "events_count": len(lines),
                        }
                    ]
                },
            }
        )
        + b"\n"
    )
    path.write_bytes(b"".join(lines))


def test_clean_1w_passes_strict_pristine(tmp_path: Path) -> None:
    p = tmp_path / "clean_1w.jsonl"
    _write_1w_jsonl(p, silence_ms=1500)
    assert gate.main(["--input", str(p), "--strict-pristine"]) == 0


def test_out_of_order_fails_strict_pristine(tmp_path: Path) -> None:
    p = tmp_path / "ooo_1w.jsonl"
    _write_1w_jsonl(p, out_of_order=True, silence_ms=1500)
    out_json = tmp_path / "report.json"
    rc = gate.main(["--input", str(p), "--strict-pristine", "--json", str(out_json)])
    assert rc == 1
    rep = json.loads(out_json.read_text(encoding="utf-8"))
    row = rep["captures"][0]["rows"][0]
    assert row["pass"] is False
    assert row["out_of_order"] == 1
    assert any(r.startswith("out_of_order_") for r in row["reasons"])


def test_partial_line_fails_strict_pristine(tmp_path: Path) -> None:
    p = tmp_path / "partial_1w.jsonl"
    _write_1w_jsonl(p, partial_line=True, silence_ms=1500)
    out_json = tmp_path / "report.json"
    rc = gate.main(["--input", str(p), "--strict-pristine", "--json", str(out_json)])
    assert rc == 1
    rep = json.loads(out_json.read_text(encoding="utf-8"))
    row = rep["captures"][0]["rows"][0]
    assert row["pass"] is False
    assert row["partial_lines"] == 1
    assert any(r.startswith("partial_lines_") for r in row["reasons"])


def test_minor_book_silence_warns_but_passes(tmp_path: Path) -> None:
    p = tmp_path / "silence_1w.jsonl"
    # silence_ms=3200 > max_silence_ms=3000, but <= max_line_gap_ms=4000 override
    _write_1w_jsonl(p, silence_ms=3200)
    out_json = tmp_path / "report.json"
    rc = gate.main(
        [
            "--input",
            str(p),
            "--strict-pristine",
            "--max-line-gap-ms",
            "4000",
            "--json",
            str(out_json),
        ]
    )
    assert rc == 0
    rep = json.loads(out_json.read_text(encoding="utf-8"))
    row = rep["captures"][0]["rows"][0]
    assert row["pass"] is True
    assert row["max_book_silence_ms"] >= 3200
    assert any(w.startswith("book_silence_") for w in row["warn"])


def test_sealed_holdout_input_is_rejected() -> None:
    with pytest.raises(guard.DatasetGuardError, match="Holdout"):
        gate.main(["--input", "data/holdout-sealed/26-11_07-40-00Z_1h15m_15w.jsonl"])
