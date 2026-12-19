"""Unit tests for scripts/latency_probe.py."""

from __future__ import annotations

import latency_probe as lp


def test_percentile_and_summary() -> None:
    vals = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert lp.percentile(vals, 50.0) == 30.0
    assert lp.percentile(vals, 0.0) == 10.0
    assert lp.percentile(vals, 100.0) == 50.0
    s = lp.summarize_series(vals)
    assert s["count"] == 5
    assert s["min"] == 10.0
    assert s["p50"] == 30.0
    assert s["max"] == 50.0
    assert s["jitter_stdev"] is not None and s["jitter_stdev"] > 0

    empty = lp.summarize_series([])
    assert empty["count"] == 0
    assert empty["p50"] is None


def test_bounded_series_caps_memory_and_keeps_distribution() -> None:
    series = lp.BoundedSeries(cap=1000)
    for i in range(100_000):
        series.append(float(i % 500))
    assert len(series) <= 1000
    assert series.seen == 100_000
    summary = lp.summarize_series(series.values)
    assert summary["count"] == len(series)
    assert 200.0 < summary["p50"] < 300.0
    assert summary["p95"] > summary["p50"]


def test_parse_chronyc_tracking() -> None:
    sample = """
Reference ID    : A29FC87B (time.cloudflare.com)
Stratum         : 3
Ref time (UTC)  : Mon Dec 14 05:10:00 2026
System time     : 0.000245123 seconds slow of NTP time
Last offset     : -0.000112345 seconds
RMS offset      : 0.000198000 seconds
Frequency       : 12.345 ppm fast
Residual freq   : +0.001 ppm
Skew            : 0.050 ppm
Root delay      : 0.001250000 seconds
Root dispersion : 0.000410000 seconds
"""
    parsed = lp.parse_chronyc_tracking(sample)
    assert parsed["tool"] == "chronyc"
    assert parsed["stratum"] == 3
    assert parsed["offset_ms"] == -0.2451
    assert parsed["last_offset_ms"] == -0.1123
    assert parsed["root_delay_ms"] == 1.25
    assert parsed["root_dispersion_ms"] == 0.41


def test_parse_w32tm_output() -> None:
    status = """
Leap Indicator: 0(no warning)
Stratum: 2 (secondary reference - syncd by (S)NTP)
Root Delay: 0.0585191s
Root Dispersion: 0.1447552s
Source: time.google.com,0x9
"""
    strip = """
Tracking time.google.com [216.239.35.0:123].
07:20:01, +00.0041234s
07:20:03, +00.0038100s
07:20:05, +00.0050000s
"""
    parsed = lp.parse_w32tm_output(status, strip)
    assert parsed["tool"] == "w32tm"
    assert parsed["stratum"] == 2
    assert parsed["source"] == "time.google.com,0x9"
    assert parsed["offset_ms"] == 4.1234
    assert parsed["root_delay_ms"] == 58.5191


def test_extract_exchange_timestamps() -> None:
    assert lp.extract_polymarket_event_ts_ms({"timestamp": "1797225611123"}) == 1797225611123.0
    assert lp.extract_polymarket_event_ts_ms([{"timestamp": 1797225611999}]) == 1797225611999.0
    assert lp.extract_polymarket_event_ts_ms({"timestamp": 1797225611}) is None
    assert (
        lp.extract_binance_event_ts_ms({"stream": "btcusdt@aggTrade", "data": {"E": 1797225611456}})
        == 1797225611456.0
    )
    assert lp.extract_binance_event_ts_ms({"stream": "btcusdt@bookTicker", "data": {"b": "90000"}}) is None
