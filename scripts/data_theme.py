#!/usr/bin/env python3
"""Shared terminal theme, live stream emitter, and progress helpers for Python data scripts.

Mirrors the visual grammar of `crates/cli/src/theme.rs` and `crates/cli/src/width.rs`
using Python stdlib only.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import os
import re
import sys
import time
from typing import Any, TextIO

RULE_WIDTH = 82
KV_LABEL_WIDTH = 22
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def strip_ansi(text: str) -> str:
    """Remove ANSI SGR/CSI escape sequences."""
    return ANSI_RE.sub("", text)


def visible_width(text: str) -> int:
    """Return printable character width ignoring ANSI escape sequences."""
    return len(strip_ansi(text))


def pad_visible_left(text: str, width: int) -> str:
    """Left-pad `text` to `width` ignoring ANSI escape sequences."""
    pad = max(0, width - visible_width(text))
    return (" " * pad) + text


def pad_visible_right(text: str, width: int) -> str:
    """Right-pad `text` to `width` ignoring ANSI escape sequences."""
    pad = max(0, width - visible_width(text))
    return text if pad == 0 else text + (" " * pad)


def format_bytes(num_bytes: int) -> str:
    """Format byte counts cleanly as B, KB, MB, or GB."""
    val = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            if unit == "B":
                return f"{int(val)} B"
            if unit == "KB":
                return f"{val:.1f} KB"
            return f"{val:.2f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def format_duration(seconds: float) -> str:
    """Format elapsed seconds compactly (e.g. `0.4s`, `42.1s`, `3m12s`, `1h4m47s`)."""
    sec = max(0.0, float(seconds))
    if sec < 60.0:
        return f"{sec:.1f}s"
    total = round(sec)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    parts: list[str] = []
    if h:
        parts.append(f"{h}h")
    if m or h:
        parts.append(f"{m}m")
    parts.append(f"{s}s")
    return "".join(parts)


def local_hms() -> str:
    """Return current local wall-clock time as `HH:MM:SS`."""
    return dt.datetime.now().astimezone().strftime("%H:%M:%S")


def _supports_utf8(stream: TextIO) -> bool:
    enc = getattr(stream, "encoding", None)
    if enc is None:
        return True
    return "utf" in enc.lower()


def _enable_windows_vt() -> None:
    if sys.platform != "win32":
        return
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        if handle in (0, -1):
            return
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except (AttributeError, OSError, ValueError):
        return


class Theme:
    """Terminal styling and structural primitives matching `crates/cli/src/theme.rs`."""

    def __init__(self, color: bool, unicode: bool) -> None:
        self.color = color
        self.unicode = unicode

    @classmethod
    def from_choice(cls, choice: str = "auto", stream: TextIO | None = None) -> Theme:
        target = sys.stdout if stream is None else stream
        if choice == "never":
            return cls(color=False, unicode=False)
        if choice == "always":
            if bool(getattr(target, "isatty", lambda: False)()):
                _enable_windows_vt()
            return cls(color=True, unicode=_supports_utf8(target))
        is_tty = bool(getattr(target, "isatty", lambda: False)())
        no_color = bool(os.environ.get("NO_COLOR", ""))
        enabled = is_tty and not no_color
        if enabled:
            _enable_windows_vt()
        return cls(color=enabled, unicode=enabled and _supports_utf8(target))

    def _wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def muted(self, text: str) -> str:
        return self._wrap("2", text)

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)

    def bold_cyan(self, text: str) -> str:
        return self._wrap("1;36", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def bold_green(self, text: str) -> str:
        return self._wrap("1;32", text)

    def yellow(self, text: str) -> str:
        return self._wrap("33", text)

    def bold_yellow(self, text: str) -> str:
        return self._wrap("1;33", text)

    def red(self, text: str) -> str:
        return self._wrap("31", text)

    def bold_red(self, text: str) -> str:
        return self._wrap("1;31", text)

    def bold_magenta(self, text: str) -> str:
        return self._wrap("1;35", text)

    def gray(self, text: str) -> str:
        return self._wrap("90", text)

    def bar(self) -> str:
        return "│" if self.unicode else "|"

    def arrow(self) -> str:
        return "➔" if self.unicode else "->"

    def dot(self) -> str:
        return "·" if self.unicode else "-"

    def banner(self, title: str, subtitle: str | None = None) -> str:
        sub_len = (len(subtitle) + 2) if subtitle is not None else 0
        inner_width = max(RULE_WIDTH - 2, len(title) + 4, sub_len)
        tl, tr, bl, br, hz, vt = (
            ("╭", "╮", "╰", "╯", "─", "│")
            if self.unicode
            else ("+", "+", "+", "+", "-", "|")
        )
        fill_top = max(0, inner_width - (len(title) + 3))
        top = (
            f"{self.cyan(tl + hz)} {self.bold_cyan(title)} "
            f"{self.cyan(hz * fill_top)}{self.cyan(tr)}"
        )
        lines = [top]
        if subtitle is not None:
            pad = max(0, inner_width - (len(subtitle) + 1))
            lines.append(f"{self.cyan(vt)} {self.muted(subtitle)}{' ' * pad}{self.cyan(vt)}")
        lines.append(self.cyan(f"{bl}{hz * inner_width}{br}"))
        return "\n".join(lines)

    def section(self, title: str) -> str:
        lead, ch = ("━━", "━") if self.unicode else ("==", "=")
        fill = max(0, RULE_WIDTH - (len(title) + 4))
        return f"{self.cyan(lead)} {self.bold_cyan(title)} {self.cyan(ch * fill)}"

    def divider(self) -> str:
        ch = "─" if self.unicode else "-"
        return self.muted(ch * RULE_WIDTH)

    def kv(self, label: str, value: str) -> str:
        return f"  {self.muted(f'{label:<{KV_LABEL_WIDTH}}')} {value}"

    def badge(self, kind: str) -> str:
        key = kind.upper()
        if key == "STAGE":
            return self.bold_cyan("[STAGE]")
        if key == "LIVE":
            return self.bold_green("[LIVE]")
        if key == "PASS":
            return self.bold_green("[PASS]")
        if key == "WARN":
            return self.bold_yellow("[WARN]")
        if key == "FAIL":
            return self.bold_red("[FAIL]")
        if key == "WAIT":
            return self.bold_yellow("[WAIT]")
        if key == "READY":
            return self.bold_green("[READY]")
        if key == "INFO":
            return self.cyan("[INFO]")
        if key == "GATE":
            return self.bold_magenta("[GATE]")
        if key == "SKIP":
            return self.muted("[SKIP]")
        if key == "DONE":
            return self.bold_green("[DONE]")
        if key == "ERROR":
            return self.bold_red("[ERROR]")
        return self.cyan(f"[{key}]")

    def badge_col(self, kind: str, width: int = 8) -> str:
        return pad_visible_right(self.badge(kind), width)

    def progress_bar(self, current: int, total: int, width: int = 18) -> str:
        if total <= 0:
            ratio = 1.0 if current > 0 else 0.0
        else:
            ratio = min(1.0, max(0.0, current / total))
        filled = round(ratio * width)
        empty = max(0, width - filled)
        if self.unicode:
            return self.green("█" * filled) + self.muted("░" * empty)
        return "[" + ("#" * filled) + ("." * empty) + "]"


class StreamEmitter:
    """Line-buffered, immediately flushed stream emitter."""

    def __init__(self, theme: Theme, stream: TextIO | None = None) -> None:
        self.theme = theme
        self.stream = sys.stdout if stream is None else stream

    def line(self, text: str = "") -> None:
        try:
            self.stream.write(text + "\n")
        except UnicodeEncodeError:
            enc = getattr(self.stream, "encoding", None) or "ascii"
            safe = text.encode(enc, errors="replace").decode(enc, errors="replace")
            self.stream.write(safe + "\n")
        self.stream.flush()

    def event(self, badge_kind: str, message: str) -> None:
        self.line(f"  [{local_hms()}] {self.theme.badge_col(badge_kind)} {message}")

    def progress_line(
        self,
        label: str,
        current: int,
        total: int,
        *,
        detail: str = "",
        elapsed_s: float | None = None,
    ) -> None:
        pct = 100 if total <= 0 else min(100, int((current * 100) / total))
        bar = self.theme.progress_bar(current, total)
        parts = [f"  [{local_hms()}] {self.theme.badge_col('LIVE')} {label:<8} {bar} {pct:3d}%"]
        if detail:
            parts.append(f"{self.theme.bar()} {detail}")
        if elapsed_s is not None:
            parts.append(f"{self.theme.bar()} {format_duration(elapsed_s)}")
        self.line(" ".join(parts))


class ByteProgressTracker:
    """Throttles byte-scan progress emissions to 10% steps or time intervals."""

    def __init__(
        self,
        total_bytes: int,
        pct_step: int = 10,
        min_interval_s: float = 2.0,
    ) -> None:
        self.total_bytes = max(0, int(total_bytes))
        self.pct_step = max(1, int(pct_step))
        self.min_interval_s = float(min_interval_s)
        self.started_mono = time.monotonic()
        self.last_bucket = -1
        self.last_emit = 0.0
        self.finished = False

    def elapsed(self) -> float:
        return time.monotonic() - self.started_mono

    def should_emit(self, bytes_read: int, *, force: bool = False) -> bool:
        now = time.monotonic()
        if force:
            if self.total_bytes > 0 and bytes_read >= self.total_bytes:
                self.finished = True
            self.last_emit = now
            return True
        if self.total_bytes > 0 and bytes_read >= self.total_bytes:
            if self.finished:
                return False
            self.finished = True
            self.last_bucket = 100 // self.pct_step
            self.last_emit = now
            return True
        pct = 0 if self.total_bytes <= 0 else min(99, int((bytes_read * 100) / self.total_bytes))
        bucket = pct // self.pct_step
        if bucket > self.last_bucket or (now - self.last_emit) >= self.min_interval_s:
            self.last_bucket = max(self.last_bucket, bucket)
            self.last_emit = now
            return True
        return False


def _fmt_ms_sec(ms: int | None) -> str:
    return "n/a" if ms is None else f"{ms / 1000.0:.2f}s"


def render_clean_gate_rows(
    emitter: StreamEmitter,
    rows: list[dict[str, Any]],
    *,
    skipped_slugs: set[str] | None = None,
) -> None:
    """Render aligned per-window clean-gate rows with PASS/SKIP/WARN/FAIL status."""
    skipped = skipped_slugs or set()
    t = emitter.theme
    for row in rows:
        wi = int(row.get("window") or 0)
        slug = str(row.get("slug") or "")
        span_s = f"{int(row.get('span_ms') or 0) / 1000.0:g}s"
        head = _fmt_ms_sec(row.get("head_ms"))
        tail = _fmt_ms_sec(row.get("tail_ms"))
        book = _fmt_ms_sec(row.get("silence_ms"))
        line_gap = _fmt_ms_sec(row.get("line_gap_ms"))
        passed = bool(row.get("pass"))
        warnings = list(row.get("warn") or [])
        reasons = list(row.get("reasons") or [])

        if not passed:
            badge_kind = "FAIL"
            note = ", ".join(reasons)
        elif slug in skipped:
            badge_kind = "SKIP"
            note = "already in pristine manifest"
        elif warnings:
            badge_kind = "WARN"
            note = ", ".join(warnings)
        else:
            badge_kind = "PASS"
            note = ""

        msg = (
            f"w{wi:02d}  {slug:<28} {span_s:>4}  "
            f"head {head:<6} tail {tail:<6} book {book:<6} line {line_gap:<6} "
            f"{t.badge_col(badge_kind, 7)}"
        )
        if note:
            msg += f" {t.gray(note) if badge_kind == 'SKIP' else note}"
        emitter.line(f"    {msg}")
