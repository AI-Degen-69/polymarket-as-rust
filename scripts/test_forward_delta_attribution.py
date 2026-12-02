#!/usr/bin/env python3
"""Unit tests for the forward delta attribution script."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from forward_delta_attribution import build_attribution  # noqa: E402


def _row(capture: str, index: int, delta_usd: float, *, complete: bool = True) -> dict:
    return {
        "capture": capture,
        "market_slug": f"btc-updown-5m-{index}",
        "window_index": index,
        "base_complete": complete,
        "cand_complete": complete,
        "paired_realized_diff_micro": int(round(delta_usd * 1e6)),
    }


def test_removal_uses_absolute_delta_and_drops_incomplete_rows() -> None:
    rows = [
        _row("28-11_04-22-10Z_1h17m51s_15w", 0, 10.0),
        _row("28-11_04-22-10Z_1h17m51s_15w", 1, -9.0),
        _row("29-11_04-22-10Z_1h17m51s_15w", 2, 1.0),
        _row("29-11_04-22-10Z_1h17m51s_15w", 3, 0.0),
        _row("29-11_04-22-10Z_1h17m51s_15w", 4, 99.0, complete=False),
    ]
    report = build_attribution(rows, 7.7427)

    assert report["rows_read"] == 5
    assert report["usable"]["windows"] == 4
    assert report["usable"]["total_usd"] == 2.0
    # The -9.0 window outranks the +1.0 window, so abs ordering decides.
    assert report["top"][1]["delta_usd"] == -9.0
    assert report["without_largest"]["total_usd"] == -8.0
    assert report["without_top_two"]["total_usd"] == 1.0
    assert report["usable"]["ties"] == 1
    assert report["by_date"]["11-28"]["windows"] == 2
