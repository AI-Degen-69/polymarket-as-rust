#!/usr/bin/env python3
"""Cross-platform, stdlib-only latency & compatibility probe for Polymarket & Binance.

Read-only market data only. No credentials, no order placement, no third-party deps.
Separates RTT measurements (no clock sync required) from one-way event delay
measurements (requires local chrony/w32time offset correction).

Usage:
    # 5-minute baseline test
    python scripts/latency_probe.py --label baseline-win --duration-secs 300 --out-dir logs/aws-eu-west-1-latency/baseline

    # 24-hour synchronized UTC run
    python scripts/latency_probe.py --label aws-eu-west-1 --duration-secs 86400 --out-dir logs/aws-eu-west-1-latency/ireland
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import hashlib
import http.client
import json
import math
import os
import platform
import re
import socket
import ssl
import statistics
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "poly-as-latency-probe/1.0"
CLOB_REST_HOST = "clob.polymarket.com"
CLOB_REST_PATH = "/time"
GAMMA_EVENTS_URL = "https://gamma-api.polymarket.com/events"
GEOBLOCK_URL = "https://polymarket.com/api/geoblock"
CLOB_WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
BINANCE_WS_URL = (
    "wss://stream.binance.com:9443/stream?streams=btcusdt@bookTicker/btcusdt@aggTrade"
)
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def utc_now_ms() -> float:
    return time.time() * 1000.0


class BoundedSeries:
    """Float series with a hard memory cap, for multi-hour WS streams.

    Uniform deterministic thinning keeps p50/p95/p99 representative; a 24h run
    otherwise holds tens of millions of samples and dies of OOM on a 4 GiB host.
    shortcut: thinned min/max are approximate, upgrade to a t-digest if exact extremes matter.
    """

    def __init__(self, cap: int = 1_000_000) -> None:
        self.cap = cap
        self.stride = 1
        self.seen = 0
        self.values: list[float] = []

    def append(self, value: float) -> None:
        self.seen += 1
        if self.seen % self.stride:
            return
        self.values.append(value)
        if len(self.values) >= self.cap:
            self.values = self.values[::2]
            self.stride *= 2

    def __len__(self) -> int:
        return len(self.values)


def percentile(values: list[float], pct: float) -> float | None:
    """Linear-interpolated percentile (0..100) matching numpy/exp_window_verdict."""
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    if n == 1:
        return s[0]
    pos = (pct / 100.0) * (n - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return s[lo] + frac * (s[hi] - s[lo])


def summarize_series(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {
            "count": 0,
            "min": None,
            "p50": None,
            "p95": None,
            "p99": None,
            "max": None,
            "mean": None,
            "jitter_stdev": None,
        }
    return {
        "count": len(values),
        "min": round(min(values), 3),
        "p50": round(percentile(values, 50.0) or 0.0, 3),
        "p95": round(percentile(values, 95.0) or 0.0, 3),
        "p99": round(percentile(values, 99.0) or 0.0, 3),
        "max": round(max(values), 3),
        "mean": round(statistics.fmean(values), 3),
        "jitter_stdev": round(statistics.stdev(values), 3) if len(values) >= 2 else 0.0,
    }


def resolve_dns_snapshot(hosts: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for host in hosts:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            out[host] = sorted({str(info[4][0]) for info in infos})
        except OSError as exc:
            out[host] = [f"error:{exc}"]
    return out


def fetch_geoblock() -> dict[str, Any]:
    req = urllib.request.Request(
        GEOBLOCK_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and "ip" in data:
                data["ip"] = "<redacted>"
            return data
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def discover_active_5m_btc_tokens() -> tuple[str | None, list[str]]:
    """Read-only discovery of current 5-minute BTC UP/DOWN CLOB token IDs."""
    now_s = int(time.time())
    epoch = (now_s // 300) * 300
    for candidate_epoch in (epoch, epoch - 300, epoch + 300):
        slug = f"btc-updown-5m-{candidate_epoch}"
        url = f"{GAMMA_EVENTS_URL}?slug={urllib.parse.quote(slug)}"
        req = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                events = json.loads(resp.read().decode("utf-8"))
        except (OSError, ValueError, urllib.error.URLError):
            events = []
        if not isinstance(events, list) or not events:
            continue
        markets = events[0].get("markets") or []
        for market in markets:
            raw_tokens = market.get("clobTokenIds")
            if isinstance(raw_tokens, str):
                try:
                    tokens = json.loads(raw_tokens)
                except json.JSONDecodeError:
                    tokens = []
            elif isinstance(raw_tokens, list):
                tokens = raw_tokens
            else:
                tokens = []
            tokens = [str(t) for t in tokens if t]
            if tokens:
                return slug, tokens
    return None, []


def parse_chronyc_tracking(text: str) -> dict[str, Any]:
    """Parse `chronyc tracking` output into millisecond metrics."""
    result: dict[str, Any] = {"tool": "chronyc", "offset_ms": None}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, val = [part.strip() for part in line.split(":", 1)]
        low = key.lower()
        if low == "reference id":
            result["reference_id"] = val
        elif low == "stratum":
            try:
                result["stratum"] = int(val)
            except ValueError:
                result["stratum"] = val
        elif low == "system time":
            m = re.search(r"([0-9.]+)\s+seconds\s+(fast|slow)", val, re.IGNORECASE)
            if m:
                secs = float(m.group(1))
                sign = 1.0 if m.group(2).lower() == "fast" else -1.0
                result["offset_ms"] = round(sign * secs * 1000.0, 4)
        elif low == "last offset":
            m = re.search(r"([+-]?[0-9.]+)\s+seconds", val, re.IGNORECASE)
            if m:
                result["last_offset_ms"] = round(float(m.group(1)) * 1000.0, 4)
        elif low == "root delay":
            m = re.search(r"([0-9.]+)\s+seconds", val, re.IGNORECASE)
            if m:
                result["root_delay_ms"] = round(float(m.group(1)) * 1000.0, 4)
        elif low == "root dispersion":
            m = re.search(r"([0-9.]+)\s+seconds", val, re.IGNORECASE)
            if m:
                result["root_dispersion_ms"] = round(float(m.group(1)) * 1000.0, 4)
    return result


def parse_w32tm_output(status_text: str, stripchart_text: str) -> dict[str, Any]:
    """Parse Windows `w32tm /query /status` and `/stripchart` into millisecond metrics."""
    result: dict[str, Any] = {"tool": "w32tm", "offset_ms": None}
    for line in status_text.splitlines():
        if ":" not in line:
            continue
        key, val = [part.strip() for part in line.split(":", 1)]
        low = key.lower()
        if low == "source":
            result["source"] = val
        elif low == "stratum":
            m = re.match(r"(\d+)", val)
            if m:
                result["stratum"] = int(m.group(1))
        elif low == "root delay":
            m = re.search(r"([0-9.]+)s", val)
            if m:
                result["root_delay_ms"] = round(float(m.group(1)) * 1000.0, 4)
        elif low == "root dispersion":
            m = re.search(r"([0-9.]+)s", val)
            if m:
                result["root_dispersion_ms"] = round(float(m.group(1)) * 1000.0, 4)

    offsets_ms: list[float] = []
    for line in stripchart_text.splitlines():
        m = re.search(r"([+-][0-9.]+)s\b", line)
        if m:
            offsets_ms.append(float(m.group(1)) * 1000.0)
    if offsets_ms:
        result["offset_samples_ms"] = [round(v, 4) for v in offsets_ms]
        result["offset_ms"] = round(statistics.median(offsets_ms), 4)
    return result


def sample_local_clock_offset() -> dict[str, Any]:
    ts = utc_now_iso()
    if platform.system() == "Windows":
        status_text = ""
        strip_text = ""
        try:
            status_text = subprocess.check_output(
                ["w32tm", "/query", "/status"],
                stderr=subprocess.STDOUT,
                text=True,
                timeout=10,
            )
        except Exception as exc:  # noqa: BLE001
            status_text = f"error: {exc}"
        try:
            strip_text = subprocess.check_output(
                [
                    "w32tm",
                    "/stripchart",
                    "/computer:time.google.com",
                    "/dataonly",
                    "/samples:3",
                ],
                stderr=subprocess.STDOUT,
                text=True,
                timeout=15,
            )
        except Exception as exc:  # noqa: BLE001
            strip_text = f"error: {exc}"
        parsed = parse_w32tm_output(status_text, strip_text)
        parsed["ts_utc"] = ts
        return parsed

    try:
        out = subprocess.check_output(
            ["chronyc", "tracking"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=10,
        )
        parsed = parse_chronyc_tracking(out)
        parsed["ts_utc"] = ts
        return parsed
    except Exception as exc:  # noqa: BLE001
        return {"ts_utc": ts, "tool": "chronyc", "offset_ms": None, "error": str(exc)}


def run_host_compat_check() -> dict[str, Any]:
    """Collect host architecture, OS/libc/OpenSSL versions, RAM, CPU, and temp disk IOPS."""
    info: dict[str, Any] = {
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
    }
    if platform.system() == "Linux":
        for name, cmd in (
            ("glibc", ["ldd", "--version"]),
            ("openssl", ["openssl", "version"]),
            ("chrony", ["chronyc", "tracking"]),
        ):
            try:
                out = subprocess.check_output(
                    cmd, stderr=subprocess.STDOUT, text=True, timeout=5
                )
                info[name] = out.splitlines()[0].strip() if out.splitlines() else ""
            except Exception as exc:  # noqa: BLE001
                info[name] = f"unavailable:{exc}"
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith(("MemTotal:", "MemAvailable:")):
                    k, v = line.split(":", 1)
                    info[k] = v.strip()

    # Tiny disposable 4KB random-sync write IOPS + 16MB sequential write check
    with tempfile.TemporaryDirectory(prefix="poly_as_disk_") as td:
        seq_file = Path(td) / "seq.bin"
        block = os.urandom(1024 * 1024)
        t0 = time.perf_counter()
        with seq_file.open("wb") as fh:
            for _ in range(16):
                fh.write(block)
            fh.flush()
            os.fsync(fh.fileno())
        seq_s = max(time.perf_counter() - t0, 1e-6)
        info["disk_seq_write_16mb_mbs"] = round(16.0 / seq_s, 2)

        iops_file = Path(td) / "iops.bin"
        chunk = os.urandom(4096)
        ops = 100
        t1 = time.perf_counter()
        with iops_file.open("wb") as fh:
            for _ in range(ops):
                fh.write(chunk)
                fh.flush()
                os.fsync(fh.fileno())
        iops_s = max(time.perf_counter() - t1, 1e-6)
        info["disk_4k_fsync_iops"] = round(ops / iops_s, 1)
    return info


class StdlibWebSocket:
    """Minimal stdlib-only RFC 6455 TLS WebSocket client for read-only probing."""

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "wss":
            raise ValueError(f"Only wss:// URLs are supported, got {url}")
        self.url = url
        self.host = parsed.hostname or ""
        self.port = parsed.port or 443
        self.path = parsed.path or "/"
        if parsed.query:
            self.path += f"?{parsed.query}"
        self.timeout = timeout
        self.sock: ssl.SSLSocket | None = None
        self.remote_ip: str = ""
        self.tcp_connect_ms: float = 0.0
        self.tls_handshake_ms: float = 0.0
        self.ws_upgrade_ms: float = 0.0
        self._buf = bytearray()

    def connect(self) -> None:
        t0 = time.perf_counter()
        raw = socket.create_connection((self.host, self.port), timeout=self.timeout)
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        t1 = time.perf_counter()
        self.remote_ip = str(raw.getpeername()[0])

        ctx = ssl.create_default_context()
        ssock = ctx.wrap_socket(raw, server_hostname=self.host)
        t2 = time.perf_counter()

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        expected_accept = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        req = (
            f"GET {self.path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"User-Agent: {USER_AGENT}\r\n\r\n"
        )
        ssock.sendall(req.encode("ascii"))

        header_buf = bytearray()
        while b"\r\n\r\n" not in header_buf:
            chunk = ssock.recv(4096)
            if not chunk:
                ssock.close()
                raise ConnectionError("EOF during WebSocket HTTP upgrade")
            header_buf.extend(chunk)
        idx = header_buf.index(b"\r\n\r\n")
        head_bytes = bytes(header_buf[:idx])
        self._buf = bytearray(header_buf[idx + 4 :])
        t3 = time.perf_counter()

        lines = head_bytes.decode("iso-8859-1").split("\r\n")
        if not lines or " 101 " not in lines[0]:
            ssock.close()
            raise ConnectionError(f"WebSocket upgrade rejected: {lines[:1]}")
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        if headers.get("sec-websocket-accept") != expected_accept:
            ssock.close()
            raise ConnectionError("Invalid Sec-WebSocket-Accept header")

        self.sock = ssock
        self.tcp_connect_ms = (t1 - t0) * 1000.0
        self.tls_handshake_ms = (t2 - t1) * 1000.0
        self.ws_upgrade_ms = (t3 - t2) * 1000.0

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self.sock is None:
            raise ConnectionError("WebSocket not connected")
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x80 | (opcode & 0x0F)])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def send_ping(self, payload: bytes) -> None:
        self._send_frame(0x9, payload)

    def send_pong(self, payload: bytes) -> None:
        self._send_frame(0xA, payload)

    def _read_exact(self, n: int) -> bytes:
        assert self.sock is not None
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket closed by peer")
            self._buf.extend(chunk)
        data = bytes(self._buf[:n])
        del self._buf[:n]
        return data

    def recv_frame(self, timeout: float = 1.0) -> tuple[int, bytes] | None:
        if self.sock is None:
            raise ConnectionError("WebSocket not connected")
        self.sock.settimeout(timeout)
        try:
            b1, b2 = self._read_exact(2)
        except TimeoutError:
            return None
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        length = b2 & 0x7F
        # The short poll timeout applies only to waiting for a new frame. Once a
        # header arrived, give the rest of the frame a longer budget so a slow
        # tail is not reported as a disconnect.
        self.sock.settimeout(max(timeout, 10.0))
        if length == 126:
            (length,) = struct.unpack("!H", self._read_exact(2))
        elif length == 127:
            (length,) = struct.unpack("!Q", self._read_exact(8))
        mask = self._read_exact(4) if masked else b""
        payload = self._read_exact(length)
        if masked:
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        return opcode, payload

    def close(self) -> None:
        if self.sock is not None:
            try:
                self._send_frame(0x8, b"")
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


def probe_clob_rest_cold(ctx: ssl.SSLContext, timeout: float = 10.0) -> dict[str, Any]:
    """Cold TCP + TLS + HTTP GET /time on clob.polymarket.com."""
    ts = utc_now_iso()
    t0 = time.perf_counter()
    raw: socket.socket | None = None
    ssock: ssl.SSLSocket | None = None
    try:
        raw = socket.create_connection((CLOB_REST_HOST, 443), timeout=timeout)
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        t1 = time.perf_counter()
        remote_ip = str(raw.getpeername()[0])

        ssock = ctx.wrap_socket(raw, server_hostname=CLOB_REST_HOST)
        t2 = time.perf_counter()

        req = (
            f"GET {CLOB_REST_PATH} HTTP/1.1\r\n"
            f"Host: {CLOB_REST_HOST}\r\n"
            f"User-Agent: {USER_AGENT}\r\n"
            f"Connection: close\r\n\r\n"
        )
        ssock.sendall(req.encode("ascii"))
        chunks: list[bytes] = []
        while True:
            part = ssock.recv(4096)
            if not part:
                break
            chunks.append(part)
        t3 = time.perf_counter()
        data = b"".join(chunks)
        head_raw, _, body_raw = data.partition(b"\r\n\r\n")
        head_lines = head_raw.decode("iso-8859-1", errors="replace").split("\r\n")
        status = int(head_lines[0].split()[1]) if head_lines and len(head_lines[0].split()) > 1 else 0
        cf_ray = ""
        for line in head_lines[1:]:
            if line.lower().startswith("cf-ray:"):
                cf_ray = line.split(":", 1)[1].strip()
                break
        return {
            "ts_utc": ts,
            "mode": "cold",
            "ok": status == 200,
            "status": status,
            "remote_ip": remote_ip,
            "cf_ray": cf_ray,
            "tcp_connect_ms": round((t1 - t0) * 1000.0, 3),
            "tls_handshake_ms": round((t2 - t1) * 1000.0, 3),
            "http_get_ms": round((t3 - t2) * 1000.0, 3),
            "total_rtt_ms": round((t3 - t0) * 1000.0, 3),
            "server_time_s": body_raw.decode("utf-8", errors="replace").strip(),
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ts_utc": ts,
            "mode": "cold",
            "ok": False,
            "status": 0,
            "remote_ip": "",
            "cf_ray": "",
            "tcp_connect_ms": None,
            "tls_handshake_ms": None,
            "http_get_ms": None,
            "total_rtt_ms": None,
            "server_time_s": "",
            "error": str(exc),
        }
    finally:
        for s in (ssock, raw):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass


def run_rest_worker(
    stop_event: threading.Event,
    interval_secs: float,
    rows: list[dict[str, Any]],
    drops: list[int],
) -> None:
    ctx = ssl.create_default_context()
    conn: http.client.HTTPSConnection | None = None
    warm_drops = 0

    def open_warm() -> http.client.HTTPSConnection:
        c = http.client.HTTPSConnection(CLOB_REST_HOST, 443, timeout=10.0, context=ctx)
        c.connect()
        if c.sock is not None:
            c.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return c

    try:
        conn = open_warm()
    except Exception:  # noqa: BLE001
        conn = None

    while not stop_event.is_set():
        loop_start = time.perf_counter()

        # 1. Cold handshake + GET
        rows.append(probe_clob_rest_cold(ctx))

        # 2. Warm keep-alive GET
        ts_warm = utc_now_iso()
        ok_warm = False
        status_warm = 0
        cf_ray_warm = ""
        body_warm = ""
        err_warm = ""
        warm_ms: float | None = None
        remote_ip = ""

        for attempt in range(2):
            try:
                if conn is None:
                    conn = open_warm()
                if conn.sock is not None:
                    remote_ip = str(conn.sock.getpeername()[0])
                t0 = time.perf_counter()
                conn.request(
                    "GET",
                    CLOB_REST_PATH,
                    headers={"User-Agent": USER_AGENT, "Connection": "keep-alive"},
                )
                resp = conn.getresponse()
                body_warm = resp.read().decode("utf-8", errors="replace").strip()
                warm_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                status_warm = resp.status
                cf_ray_warm = resp.getheader("cf-ray") or ""
                ok_warm = status_warm == 200
                break
            except Exception as exc:  # noqa: BLE001
                err_warm = str(exc)
                warm_drops += 1
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass
                conn = None
                if attempt == 1:
                    break

        rows.append(
            {
                "ts_utc": ts_warm,
                "mode": "warm",
                "ok": ok_warm,
                "status": status_warm,
                "remote_ip": remote_ip,
                "cf_ray": cf_ray_warm,
                "tcp_connect_ms": None,
                "tls_handshake_ms": None,
                "http_get_ms": warm_ms,
                "total_rtt_ms": warm_ms,
                "server_time_s": body_warm,
                "error": err_warm if not ok_warm else "",
            }
        )

        elapsed = time.perf_counter() - loop_start
        remaining = max(0.0, interval_secs - elapsed)
        stop_event.wait(remaining)

    if conn is not None:
        try:
            conn.close()
        except OSError:
            pass
    drops.append(warm_drops)


def extract_polymarket_event_ts_ms(payload: Any) -> float | None:
    """Extract exchange millisecond timestamp from Polymarket WS JSON payload if present."""
    if isinstance(payload, list) and payload:
        return extract_polymarket_event_ts_ms(payload[0])
    if not isinstance(payload, dict):
        return None
    raw = payload.get("timestamp")
    if raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    # Reject seconds-scale values or implausible timestamps
    if val > 1e12:
        return val
    return None


def extract_binance_event_ts_ms(payload: Any) -> float | None:
    """Extract Binance event time `E` (ms) from combined stream payload."""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if isinstance(data, dict) and "E" in data:
        try:
            val = float(data["E"])
            if val > 1e12:
                return val
        except (TypeError, ValueError):
            return None
    return None


def run_ws_worker(
    endpoint_name: str,
    ws_url: str,
    stop_event: threading.Event,
    ping_interval_secs: float,
    rtt_rows: list[dict[str, Any]],
    msg_rows: list[dict[str, Any]],
    stats_out: dict[str, Any],
    is_polymarket: bool,
    max_msg_rows: int = 50000,
    parse_stream: bool = True,
) -> None:
    reconnects = 0
    connect_attempts = 0
    total_msgs = 0
    inter_arrivals_ms = BoundedSeries()
    one_way_ms = BoundedSeries()
    connect_totals_ms: list[float] = []
    last_msg_mono: float | None = None
    last_epoch_bucket: int | None = None

    while not stop_event.is_set():
        ws = StdlibWebSocket(ws_url, timeout=10.0)
        connect_attempts += 1
        try:
            ws.connect()
        except Exception as exc:  # noqa: BLE001
            reconnects += 1
            rtt_rows.append(
                {
                    "ts_utc": utc_now_iso(),
                    "endpoint": endpoint_name,
                    "metric": "connect_error",
                    "rtt_ms": None,
                    "remote_ip": "",
                    "detail": str(exc),
                }
            )
            stop_event.wait(2.0)
            continue

        total_connect_ms = round(
            ws.tcp_connect_ms + ws.tls_handshake_ms + ws.ws_upgrade_ms, 3
        )
        connect_totals_ms.append(total_connect_ms)
        rtt_rows.append(
            {
                "ts_utc": utc_now_iso(),
                "endpoint": endpoint_name,
                "metric": "ws_connect",
                "rtt_ms": total_connect_ms,
                "remote_ip": ws.remote_ip,
                "detail": (
                    f"tcp={ws.tcp_connect_ms:.2f}ms "
                    f"tls={ws.tls_handshake_ms:.2f}ms "
                    f"upg={ws.ws_upgrade_ms:.2f}ms"
                ),
            }
        )

        if is_polymarket:
            active_tokens: list[str] = []
            slug, tokens = discover_active_5m_btc_tokens()
            last_epoch_bucket = int(time.time()) // 300
            if tokens:
                sub_msg = json.dumps({"assets_ids": tokens, "type": "market"})
                try:
                    ws.send_text(sub_msg)
                except OSError:
                    ws.close()
                    reconnects += 1
                    continue
                stats_out["last_subscribed_slug"] = slug
                stats_out["last_subscribed_tokens"] = len(tokens)
                active_tokens = list(tokens)

        next_ping = time.perf_counter() + 1.0
        pending_ping_id: bytes | None = None
        pending_ping_sent: float = 0.0
        pending_app_ping_sent: float | None = None
        last_msg_mono = None

        try:
            while not stop_event.is_set():
                now_mono = time.perf_counter()

                # Roll subscription on 5m epoch change for Polymarket
                if is_polymarket:
                    cur_bucket = int(time.time()) // 300
                    if cur_bucket != last_epoch_bucket:
                        slug, tokens = discover_active_5m_btc_tokens()
                        if tokens and tokens != active_tokens:
                            # Mirror poly-as apply_rollover: drop the resolved
                            # pair first. Without this the server closes the
                            # socket ~28s after each epoch boundary.
                            if active_tokens:
                                ws.send_text(
                                    json.dumps(
                                        {
                                            "assets_ids": active_tokens,
                                            "operation": "unsubscribe",
                                        }
                                    )
                                )
                            ws.send_text(
                                json.dumps(
                                    {"assets_ids": tokens, "operation": "subscribe"}
                                )
                            )
                            active_tokens = list(tokens)
                            last_epoch_bucket = cur_bucket
                            stats_out["last_subscribed_slug"] = slug

                if now_mono >= next_ping:
                    if is_polymarket:
                        # Polymarket supports text "PING" -> "PONG" as well as WS control PING
                        pending_app_ping_sent = time.perf_counter()
                        ws.send_text("PING")
                    else:
                        pending_ping_id = f"p{int(time.time() * 1000)}".encode("ascii")
                        pending_ping_sent = time.perf_counter()
                        ws.send_ping(pending_ping_id)
                    next_ping = now_mono + ping_interval_secs

                frame = ws.recv_frame(timeout=0.5)
                if frame is None:
                    continue
                opcode, payload = frame
                recv_mono = time.perf_counter()
                recv_unix_ms = utc_now_ms()

                if opcode == 0x9:  # server PING -> PONG
                    ws.send_pong(payload)
                    continue
                if opcode == 0xA:  # PONG
                    if pending_ping_id is not None and payload == pending_ping_id:
                        rtt_ms = round((recv_mono - pending_ping_sent) * 1000.0, 3)
                        rtt_rows.append(
                            {
                                "ts_utc": utc_now_iso(),
                                "endpoint": endpoint_name,
                                "metric": "ws_ping_pong_rtt",
                                "rtt_ms": rtt_ms,
                                "remote_ip": ws.remote_ip,
                                "detail": "rfc6455_pong",
                            }
                        )
                        pending_ping_id = None
                    continue
                if opcode == 0x8:  # CLOSE
                    raise ConnectionError("Server sent WebSocket CLOSE frame")
                if opcode != 0x1:  # ignore binary/continuation
                    continue

                text = payload.decode("utf-8", errors="replace").strip()
                if is_polymarket and text == "PONG":
                    if pending_app_ping_sent is not None:
                        rtt_ms = round((recv_mono - pending_app_ping_sent) * 1000.0, 3)
                        rtt_rows.append(
                            {
                                "ts_utc": utc_now_iso(),
                                "endpoint": endpoint_name,
                                "metric": "ws_ping_pong_rtt",
                                "rtt_ms": rtt_ms,
                                "remote_ip": ws.remote_ip,
                                "detail": "polymarket_text_pong",
                            }
                        )
                        pending_app_ping_sent = None
                    continue

                total_msgs += 1
                ia_ms: float | None = None
                if last_msg_mono is not None:
                    ia_ms = round((recv_mono - last_msg_mono) * 1000.0, 3)
                    inter_arrivals_ms.append(ia_ms)
                last_msg_mono = recv_mono

                ow_ms: float | None = None
                if parse_stream:
                    try:
                        parsed_json = json.loads(text)
                        ev_ts = (
                            extract_polymarket_event_ts_ms(parsed_json)
                            if is_polymarket
                            else extract_binance_event_ts_ms(parsed_json)
                        )
                        if ev_ts is not None:
                            ow_ms = round(recv_unix_ms - ev_ts, 3)
                            one_way_ms.append(ow_ms)
                    except json.JSONDecodeError:
                        pass

                if len(msg_rows) < max_msg_rows:
                    msg_rows.append(
                        {
                            "ts_utc": utc_now_iso(),
                            "endpoint": endpoint_name,
                            "inter_arrival_ms": ia_ms,
                            "one_way_uncorrected_ms": ow_ms,
                            "bytes": len(payload),
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            if not stop_event.is_set():
                reconnects += 1
                rtt_rows.append(
                    {
                        "ts_utc": utc_now_iso(),
                        "endpoint": endpoint_name,
                        "metric": "disconnect",
                        "rtt_ms": None,
                        "remote_ip": ws.remote_ip,
                        "detail": str(exc),
                    }
                )
        finally:
            ws.close()
        if not stop_event.is_set():
            stop_event.wait(1.0)

    ping_rtts = [
        float(r["rtt_ms"])
        for r in rtt_rows
        if r["metric"] == "ws_ping_pong_rtt" and r["rtt_ms"] is not None
    ]
    stats_out.update(
        {
            "endpoint": endpoint_name,
            "url": ws_url,
            "connect_attempts": connect_attempts,
            "drops_reconnects": reconnects,
            "total_messages": total_msgs,
            "connect_rtt_ms": summarize_series(connect_totals_ms),
            "ping_pong_rtt_ms": summarize_series(ping_rtts),
            "inter_arrival_ms": summarize_series(inter_arrivals_ms.values),
            "one_way_uncorrected_ms": summarize_series(one_way_ms.values),
        }
    )


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def format_markdown_table(summary: dict[str, Any]) -> str:
    lines = [
        f"### Latency Probe Summary — `{summary['label']}`",
        "",
        (
            f"- **UTC Window:** `{summary['utc_start']}` -> `{summary['utc_end']}` "
            f"(`{summary['duration_actual_secs']}s`)"
        ),
        (
            f"- **Host:** `{summary['host']['system']} {summary['host']['machine']}` "
            f"| **Geoblock:** `{summary['geoblock']}`"
        ),
        (
            f"- **Clock Offset (start -> end):** "
            f"`{summary['clock_start'].get('offset_ms')} ms` -> "
            f"`{summary['clock_end'].get('offset_ms')} ms` "
            f"(`{summary['clock_start'].get('tool')}`)"
        ),
        "",
        "| Endpoint & Metric | Type | n | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Jitter sd (ms) | Drops |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    def add_row(name: str, kind: str, s: dict[str, Any], drops: int) -> None:
        lines.append(
            f"| {name} | {kind} | {s['count']} | {s['p50']} | {s['p95']} | "
            f"{s['p99']} | {s['max']} | {s['jitter_stdev']} | {drops} |"
        )

    rest = summary["polymarket_clob_rest"]
    add_row("Polymarket CLOB REST (cold total)", "RTT", rest["cold_total_rtt_ms"], rest["cold_failures"])
    add_row("Polymarket CLOB REST (cold TCP)", "RTT", rest["cold_tcp_connect_ms"], rest["cold_failures"])
    add_row("Polymarket CLOB REST (cold TLS)", "RTT", rest["cold_tls_handshake_ms"], rest["cold_failures"])
    add_row("Polymarket CLOB REST (warm GET)", "RTT", rest["warm_rtt_ms"], rest["warm_drops"])

    pws = summary["polymarket_clob_ws"]
    add_row("Polymarket CLOB WS (PING/PONG)", "RTT", pws["ping_pong_rtt_ms"], pws["drops_reconnects"])
    add_row("Polymarket CLOB WS (inter-arrival)", "Stream", pws["inter_arrival_ms"], pws["drops_reconnects"])
    add_row("Polymarket CLOB WS (local - ev_ts)", "One-Way*", pws["one_way_uncorrected_ms"], pws["drops_reconnects"])

    bws = summary["binance_ws"]
    add_row("Binance WS (PING/PONG)", "RTT", bws["ping_pong_rtt_ms"], bws["drops_reconnects"])
    add_row("Binance WS (inter-arrival)", "Stream", bws["inter_arrival_ms"], bws["drops_reconnects"])
    add_row("Binance WS (local - E)", "One-Way*", bws["one_way_uncorrected_ms"], bws["drops_reconnects"])

    lines.append("")
    lines.append(
        "*One-Way values are raw `local_recv_ms - exchange_event_ms` and MUST be "
        "adjusted by the measured local clock offset (`chrony`/`w32time`) before comparison."
    )
    return "\n".join(lines)


def run_probe(args: argparse.Namespace) -> dict[str, Any]:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    utc_start = utc_now_iso()
    t_start = time.perf_counter()

    dns_snapshot = resolve_dns_snapshot(
        [CLOB_REST_HOST, "ws-subscriptions-clob.polymarket.com", "stream.binance.com"]
    )
    geoblock = fetch_geoblock()
    clock_start = sample_local_clock_offset()
    compat_info = run_host_compat_check() if args.compat_check else None

    stop_event = threading.Event()
    rest_rows: list[dict[str, Any]] = []
    rest_drops: list[int] = []
    poly_rtt_rows: list[dict[str, Any]] = []
    poly_msg_rows: list[dict[str, Any]] = []
    poly_stats: dict[str, Any] = {}
    bin_rtt_rows: list[dict[str, Any]] = []
    bin_msg_rows: list[dict[str, Any]] = []
    bin_stats: dict[str, Any] = {}
    clock_rows: list[dict[str, Any]] = [clock_start]

    threads = [
        threading.Thread(
            target=run_rest_worker,
            args=(stop_event, args.rest_interval_secs, rest_rows, rest_drops),
            daemon=True,
            name="clob-rest",
        ),
        threading.Thread(
            target=run_ws_worker,
            args=(
                "polymarket_clob_ws",
                CLOB_WS_URL,
                stop_event,
                args.ws_ping_interval_secs,
                poly_rtt_rows,
                poly_msg_rows,
                poly_stats,
                True,
                args.max_msg_rows,
                args.parse_stream,
            ),
            daemon=True,
            name="poly-ws",
        ),
        threading.Thread(
            target=run_ws_worker,
            args=(
                "binance_ws",
                BINANCE_WS_URL,
                stop_event,
                args.ws_ping_interval_secs,
                bin_rtt_rows,
                bin_msg_rows,
                bin_stats,
                False,
                args.max_msg_rows,
                args.parse_stream,
            ),
            daemon=True,
            name="binance-ws",
        ),
    ]
    for th in threads:
        th.start()

    next_clock_poll = time.perf_counter() + args.clock_interval_secs
    deadline = t_start + args.duration_secs
    try:
        while time.perf_counter() < deadline:
            now = time.perf_counter()
            if now >= next_clock_poll and (deadline - now) > 15.0:
                clock_rows.append(sample_local_clock_offset())
                next_clock_poll = now + args.clock_interval_secs
            sleep_for = min(1.0, max(0.0, deadline - time.perf_counter()))
            time.sleep(sleep_for)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        for th in threads:
            th.join(timeout=15.0)

    clock_end = sample_local_clock_offset()
    clock_rows.append(clock_end)
    utc_end = utc_now_iso()
    actual_secs = round(time.perf_counter() - t_start, 2)

    cold_ok = [r for r in rest_rows if r["mode"] == "cold" and r["ok"]]
    cold_fail = sum(1 for r in rest_rows if r["mode"] == "cold" and not r["ok"])
    warm_ok = [r for r in rest_rows if r["mode"] == "warm" and r["ok"]]
    warm_fail = sum(1 for r in rest_rows if r["mode"] == "warm" and not r["ok"])
    cf_pops = sorted(
        {r["cf_ray"].split("-")[-1] for r in rest_rows if r.get("cf_ray") and "-" in r["cf_ray"]}
    )

    rest_summary = {
        "url": f"https://{CLOB_REST_HOST}{CLOB_REST_PATH}",
        "interval_secs": args.rest_interval_secs,
        "cf_pops_observed": cf_pops,
        "cold_failures": cold_fail,
        "warm_failures": warm_fail,
        "warm_drops": rest_drops[0] if rest_drops else 0,
        "cold_tcp_connect_ms": summarize_series([float(r["tcp_connect_ms"]) for r in cold_ok]),
        "cold_tls_handshake_ms": summarize_series([float(r["tls_handshake_ms"]) for r in cold_ok]),
        "cold_http_get_ms": summarize_series([float(r["http_get_ms"]) for r in cold_ok]),
        "cold_total_rtt_ms": summarize_series([float(r["total_rtt_ms"]) for r in cold_ok]),
        "warm_rtt_ms": summarize_series([float(r["total_rtt_ms"]) for r in warm_ok]),
    }

    # Compute offset-corrected one-way median estimate if clock offset is available
    clock_offsets = [
        float(c["offset_ms"]) for c in clock_rows if c.get("offset_ms") is not None
    ]
    median_clock_offset_ms = (
        round(statistics.median(clock_offsets), 4) if clock_offsets else None
    )

    summary = {
        "schema_version": 1,
        "label": args.label,
        "utc_start": utc_start,
        "utc_end": utc_end,
        "duration_requested_secs": args.duration_secs,
        "duration_actual_secs": actual_secs,
        "rest_interval_secs": args.rest_interval_secs,
        "ws_ping_interval_secs": args.ws_ping_interval_secs,
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "dns_snapshot": dns_snapshot,
        "geoblock": geoblock,
        "clock_start": clock_start,
        "clock_end": clock_end,
        "clock_median_offset_ms": median_clock_offset_ms,
        "compat_check": compat_info,
        "polymarket_clob_rest": rest_summary,
        "polymarket_clob_ws": poly_stats,
        "binance_ws": bin_stats,
    }

    write_csv(
        out_dir / "rest_samples.csv",
        [
            "ts_utc",
            "mode",
            "ok",
            "status",
            "remote_ip",
            "cf_ray",
            "tcp_connect_ms",
            "tls_handshake_ms",
            "http_get_ms",
            "total_rtt_ms",
            "server_time_s",
            "error",
        ],
        rest_rows,
    )
    write_csv(
        out_dir / "ws_rtt_samples.csv",
        ["ts_utc", "endpoint", "metric", "rtt_ms", "remote_ip", "detail"],
        poly_rtt_rows + bin_rtt_rows,
    )
    write_csv(
        out_dir / "ws_msg_samples.csv",
        ["ts_utc", "endpoint", "inter_arrival_ms", "one_way_uncorrected_ms", "bytes"],
        poly_msg_rows + bin_msg_rows,
    )
    write_csv(
        out_dir / "clock_samples.csv",
        ["ts_utc", "tool", "offset_ms", "stratum", "root_delay_ms", "root_dispersion_ms", "error"],
        clock_rows,
    )
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    md = format_markdown_table(summary)
    (out_dir / "summary.md").write_text(md + "\n", encoding="utf-8")
    print(md)
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Read-only latency & compatibility probe for Polymarket CLOB and Binance WS."
    )
    p.add_argument("--label", default="baseline", help="Run label (e.g. baseline-win or aws-ie)")
    p.add_argument(
        "--duration-secs",
        type=float,
        default=300.0,
        help="Total measurement duration in seconds (default 300; use 86400 for 24h)",
    )
    p.add_argument(
        "--rest-interval-secs",
        type=float,
        default=5.0,
        help="Seconds between CLOB REST cold+warm sample pairs (default 5)",
    )
    p.add_argument(
        "--ws-ping-interval-secs",
        type=float,
        default=10.0,
        help="Seconds between WebSocket PING/PONG RTT probes (default 10)",
    )
    p.add_argument(
        "--clock-interval-secs",
        type=float,
        default=3600.0,
        help="Seconds between intermediate clock-offset checks (default 3600)",
    )
    p.add_argument(
        "--max-msg-rows",
        type=int,
        default=50000,
        help="Max per-endpoint raw WS message rows saved to ws_msg_samples.csv (summary uses all)",
    )
    p.add_argument(
        "--out-dir",
        default="logs/aws-eu-west-1-latency/run",
        help="Output directory for CSV samples and summary.json",
    )
    p.add_argument(
        "--no-stream-parse",
        dest="parse_stream",
        action="store_false",
        help=(
            "Skip per-message JSON parsing. PING/PONG and REST stay accurate; "
            "inter-arrival and one-way are still recorded but one-way is empty. "
            "Use as a low-load control when the parse loop may bias the tail."
        ),
    )
    p.add_argument(
        "--compat-check",
        action="store_true",
        help="Include OS/libc/OpenSSL/RAM/CPU and disposable disk IOPS check",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    run_probe(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
