#!/usr/bin/env python3
"""Unit tests for capture-id parsing in scripts/exp_deep_dive.py."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exp_deep_dive as dive


def test_capture_parts_and_date_legacy_capture_id() -> None:
    assert dive.capture_parts("01-12_01-04-08Z_1h53s_12w") == (0, 12, 1, 1, 4, 8)
    assert dive.capture_date("01-12_01-04-08Z_1h53s_12w") == "12-01"


def test_capture_parts_and_date_standalone_1w_id() -> None:
    # 1796087100 = 2026-12-01T01:05:00Z
    capture = "2026-12-01_btc-updown-5m-1796087100_1w"
    assert dive.capture_parts(capture) == (2026, 12, 1, 1, 5, 0)
    assert dive.capture_date(capture) == "12-01"


def test_capture_parts_standalone_1w_orders_chronologically() -> None:
    dec_2026 = "2026-12-31_btc-updown-5m-1798761300_1w"
    jan_2027 = "2027-01-01_btc-updown-5m-1798761600_1w"
    assert dive.capture_parts(dec_2026) < dive.capture_parts(jan_2027)


def test_capture_parts_standalone_1w_falls_back_without_timestamp() -> None:
    assert dive.capture_parts("2026-12-01_weird-slug_1w") == (2026, 12, 1, 0, 0, 0)
