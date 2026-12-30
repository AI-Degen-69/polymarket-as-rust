"""Unit tests for scripts/latency_probe.py."""

from __future__ import annotations

import json
import struct
import threading
from typing import Any

import latency_probe as lp
import pytest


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


class _FakeSocket:
    """Minimal socket double for testing StdlibWebSocket.recv_frame timeouts."""

    def __init__(self, chunks: list[bytes | Exception]) -> None:
        self._chunks = list(chunks)
        self.timeouts: list[float | None] = []

    def settimeout(self, timeout: float | None) -> None:
        self.timeouts.append(timeout)

    def recv(self, _bufsize: int) -> bytes:
        if not self._chunks:
            return b""
        item = self._chunks.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _build_unmasked_text_frame(payload: bytes) -> bytes:
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + payload


def test_recv_frame_extends_timeout_after_header(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"x" * 200
    raw_frame = _build_unmasked_text_frame(payload)
    # Split right after the 2-byte header so _read_exact performs a second recv
    # after settimeout(max(timeout, 10.0)).
    fake_sock = _FakeSocket([raw_frame[:2], raw_frame[2:]])
    ws = lp.StdlibWebSocket("wss://example.test/ws", timeout=10.0)
    monkeypatch.setattr(ws, "sock", fake_sock)

    frame = ws.recv_frame(timeout=0.5)
    assert frame == (0x1, payload)
    assert fake_sock.timeouts == [0.5, 10.0]

    # A caller timeout larger than 10s must not be shortened after the header.
    long_sock = _FakeSocket([raw_frame[:2], raw_frame[2:]])
    monkeypatch.setattr(ws, "sock", long_sock)
    frame = ws.recv_frame(timeout=15.0)
    assert frame == (0x1, payload)
    assert long_sock.timeouts == [15.0, 15.0]


def test_recv_frame_returns_none_on_header_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_sock = _FakeSocket([TimeoutError("timed out")])
    ws = lp.StdlibWebSocket("wss://example.test/ws", timeout=10.0)
    monkeypatch.setattr(ws, "sock", fake_sock)

    assert ws.recv_frame(timeout=0.5) is None
    assert fake_sock.timeouts == [0.5]


def test_run_ws_worker_unsubscribes_before_subscribing_on_rollover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_texts: list[str] = []
    stop_event = threading.Event()
    # Initial connect at t=310 (bucket 1). Loop iteration 1: t=605 (bucket 2)
    # with stale tokens (retry without sending). Loop iteration 2: t=606
    # (bucket 2) with fresh tokens (unsubscribe old, subscribe new).
    clock_values = iter([310.0, 605.0, 606.0])
    discoveries = iter(
        [
            ("btc-updown-5m-300", ["tok-up-1", "tok-dn-1"]),
            ("btc-updown-5m-300", ["tok-up-1", "tok-dn-1"]),
            ("btc-updown-5m-600", ["tok-up-2", "tok-dn-2"]),
        ]
    )

    class _FakeWS:
        def __init__(self, _url: str, timeout: float = 10.0) -> None:
            self.timeout = timeout
            self.remote_ip = "127.0.0.1"
            self.tcp_connect_ms = 1.0
            self.tls_handshake_ms = 1.0
            self.ws_upgrade_ms = 1.0
            self._polls = 0

        def connect(self) -> None:
            return None

        def send_text(self, text: str) -> None:
            sent_texts.append(text)

        def recv_frame(self, timeout: float = 1.0) -> tuple[int, bytes] | None:
            del timeout
            self._polls += 1
            if self._polls >= 2:
                stop_event.set()
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(lp, "StdlibWebSocket", _FakeWS)
    monkeypatch.setattr(lp, "discover_active_5m_btc_tokens", lambda: next(discoveries))
    monkeypatch.setattr(lp.time, "time", lambda: next(clock_values))

    rtt_rows: list[dict[str, Any]] = []
    msg_rows: list[dict[str, Any]] = []
    stats_out: dict[str, Any] = {}
    lp.run_ws_worker(
        endpoint_name="polymarket_clob_ws",
        ws_url="wss://example.test/ws/market",
        stop_event=stop_event,
        ping_interval_secs=3600.0,
        rtt_rows=rtt_rows,
        msg_rows=msg_rows,
        stats_out=stats_out,
        is_polymarket=True,
    )

    json_msgs = [json.loads(msg) for msg in sent_texts if msg != "PING"]
    assert json_msgs == [
        {"assets_ids": ["tok-up-1", "tok-dn-1"], "type": "market"},
        {"assets_ids": ["tok-up-1", "tok-dn-1"], "operation": "unsubscribe"},
        {"assets_ids": ["tok-up-2", "tok-dn-2"], "operation": "subscribe"},
    ]
    assert stats_out["last_subscribed_slug"] == "btc-updown-5m-600"
    assert stats_out["drops_reconnects"] == 0


def test_run_ws_worker_skips_unsubscribe_when_initial_tokens_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_texts: list[str] = []
    stop_event = threading.Event()
    clock_values = iter([310.0, 605.0])
    discoveries = iter(
        [
            (None, []),
            ("btc-updown-5m-600", ["tok-up-2", "tok-dn-2"]),
        ]
    )

    class _FakeWS:
        def __init__(self, _url: str, timeout: float = 10.0) -> None:
            self.timeout = timeout
            self.remote_ip = "127.0.0.1"
            self.tcp_connect_ms = 1.0
            self.tls_handshake_ms = 1.0
            self.ws_upgrade_ms = 1.0

        def connect(self) -> None:
            return None

        def send_text(self, text: str) -> None:
            sent_texts.append(text)

        def recv_frame(self, timeout: float = 1.0) -> tuple[int, bytes] | None:
            del timeout
            stop_event.set()
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(lp, "StdlibWebSocket", _FakeWS)
    monkeypatch.setattr(lp, "discover_active_5m_btc_tokens", lambda: next(discoveries))
    monkeypatch.setattr(lp.time, "time", lambda: next(clock_values))

    rtt_rows: list[dict[str, Any]] = []
    msg_rows: list[dict[str, Any]] = []
    stats_out: dict[str, Any] = {}
    lp.run_ws_worker(
        endpoint_name="polymarket_clob_ws",
        ws_url="wss://example.test/ws/market",
        stop_event=stop_event,
        ping_interval_secs=3600.0,
        rtt_rows=rtt_rows,
        msg_rows=msg_rows,
        stats_out=stats_out,
        is_polymarket=True,
    )

    json_msgs = [json.loads(msg) for msg in sent_texts if msg != "PING"]
    assert json_msgs == [
        {"assets_ids": ["tok-up-2", "tok-dn-2"], "operation": "subscribe"},
    ]
    assert stats_out["last_subscribed_slug"] == "btc-updown-5m-600"
    assert stats_out["drops_reconnects"] == 0
