#!/usr/bin/env python3
"""Unit tests for the pristine gate recomputation.

Every tape here is synthetic and lives in a temporary directory. No real
pristine file, and no sealed Holdout file, is opened.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_verify_gates as verify

START_MS = 1_000_000_000_000
SPAN_MS = 300_000
EXPIRY_MS = START_MS + SPAN_MS


def _line(ts: int, *, event: str = "poly_book", partial: bool = False) -> bytes:
    body = b'{"ts_unix_ms":%d,"event":"%s","payload":{}}' % (ts, event.encode())
    # A partial line is a torn write: it ends mid-object, never on `}`.
    return body if not partial else body.rstrip(b"}\n")


def _build_tape(tmp_path: Path) -> Path:
    """Book lines plus one non-book line, so line gap and book silence differ.

    Line gaps run over every prefixed line. Book silence runs over book events
    only. The non-book line at `EXPIRY - 200` widens the first and not the second.
    """
    tape = tmp_path / "2026-12-01_btc-updown-5m-1_1w.jsonl"
    lines = [
        _line(START_MS + 100),
        _line(START_MS + 200),
        _line(START_MS + 150),
        _line(START_MS + 250, partial=True),
        _line(EXPIRY_MS - 200, event="poly_trade"),
        _line(EXPIRY_MS - 100),
    ]
    tape.write_bytes(b"\n".join(lines) + b"\n")
    return tape


def _entry(gate: dict | None = None) -> dict:
    recorded = {
        "out_of_order": 1,
        "partial_lines": 1,
        "head_ms": 100,
        "tail_ms": 100,
        "max_line_gap_ms": 299_550,
        "max_book_silence_ms": 299_650,
    }
    if gate:
        recorded.update(gate)
    return {
        "slug": "btc-updown-5m-1",
        "filename": "2026-12-01_btc-updown-5m-1_1w.jsonl",
        "utc_date": "2026-12-01",
        "start_ts_ms": START_MS,
        "expiry_ts_ms": EXPIRY_MS,
        "gate": recorded,
    }


def test_recompute_matches_recorded_values(tmp_path: Path) -> None:
    tape = _build_tape(tmp_path)

    result = verify.recompute_window(tape, _entry(), window_ms=SPAN_MS)

    assert result["slug"] == "btc-updown-5m-1"
    assert result["mismatches"] == {}


def test_recompute_reports_each_wrong_field(tmp_path: Path) -> None:
    tape = _build_tape(tmp_path)
    entry = _entry({"head_ms": 101, "max_line_gap_ms": 0})

    result = verify.recompute_window(tape, entry, window_ms=SPAN_MS)

    assert result["mismatches"] == {
        "head_ms": {"recorded": 101, "recomputed": 100},
        "max_line_gap_ms": {"recorded": 0, "recomputed": 299_550},
    }


def test_recompute_does_not_swap_line_gap_with_book_silence(tmp_path: Path) -> None:
    """Guards the `max_line_gap_ms` <- `line_gap_ms` mapping."""
    tape = _build_tape(tmp_path)
    swapped = _entry({"max_line_gap_ms": 299_650, "max_book_silence_ms": 299_550})

    result = verify.recompute_window(tape, swapped, window_ms=SPAN_MS)

    assert result["mismatches"] == {
        "max_line_gap_ms": {"recorded": 299_650, "recomputed": 299_550},
        "max_book_silence_ms": {"recorded": 299_550, "recomputed": 299_650},
    }


def test_recompute_rejects_missing_tape(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        verify.recompute_window(tmp_path / "absent.jsonl", _entry(), window_ms=SPAN_MS)


def test_summarize_groups_mismatches_by_field() -> None:
    results = [
        {"slug": "a", "filename": "a.jsonl", "mismatches": {}},
        {
            "slug": "b",
            "filename": "b.jsonl",
            "mismatches": {"head_ms": {"recorded": 1, "recomputed": 2}},
        },
        {
            "slug": "c",
            "filename": "c.jsonl",
            "mismatches": {"head_ms": {"recorded": 1, "recomputed": 2}, "partial_lines": {}},
        },
    ]

    summary = verify.summarize(results)

    assert summary["windows"] == 3
    assert summary["mismatched_windows"] == 2
    assert summary["by_field"] == {"head_ms": 2, "partial_lines": 1}
    assert [failure["slug"] for failure in summary["failures"]] == ["b", "c"]


def test_main_returns_two_when_manifest_is_absent(tmp_path: Path) -> None:
    assert verify.main(["--pristine-dir", str(tmp_path), "--no-progress"]) == 2
