#!/usr/bin/env python3
"""Per-window feed-gap and integrity gate for raw captures and pristine 1w files.

Judges every 300s window over its full span. A window fails when any of these
hold: span != 300000 ms, first book event > --max-edge-ms, last book event
before expiry - --max-edge-ms, no book events, any inter-line gap >
--max-line-gap-ms, incomplete, truncated, never reached expiry, any recorded
StaleTimeout/Disconnected/RingOverflow/Error health event, out-of-order book
events (out_of_order > 0), or partial JSONL lines (partial_lines > 0).
Book silence > --max-silence-ms is recorded as max_book_silence_ms and warned.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import data_guard as guard

PREFIX = b'{"ts_unix_ms":'
PREFIX_LEN = len(PREFIX)
FAIL_HEALTH = {"StaleTimeout", "Disconnected", "RingOverflow", "Error"}
BOOK_EVENTS = (
    b'"event":"poly_book"',
    b'"event":"poly_price_change"',
    b'"event":"poly_bba"',
    b'"event":"poly_tick_size"',
)


def load_windows(campaign: Path, capture: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    meta = json.loads(
        (campaign / "metadata" / f"{capture}.metadata.json").read_text(encoding="utf-8")
    )
    windows = sorted(meta.get("windows") or [], key=lambda w: w["start_ts_ms"])
    return meta, windows


def load_windows_from_jsonl(jsonl_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load window metadata from a sibling .metadata.json or the file's feeds_summary."""
    sidecar = jsonl_path.with_suffix(".metadata.json")
    if sidecar.is_file():
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        windows = sorted(meta.get("windows") or [], key=lambda w: w["start_ts_ms"])
        if windows:
            return meta, windows

    summary_payload: dict[str, Any] | None = None
    with jsonl_path.open("rb") as fh:
        for line in fh:
            if b'"event":"feeds_summary"' in line or b'"event": "feeds_summary"' in line:
                try:
                    env = json.loads(line)
                    if env.get("event") == "feeds_summary":
                        summary_payload = env.get("payload") or {}
                except ValueError:
                    continue
    if summary_payload is None:
        return {}, []
    windows = sorted(summary_payload.get("windows") or [], key=lambda w: w["start_ts_ms"])
    meta = {
        "integrity_ok": True,
        "feeds_replay_ok": True,
        "invalid_lines": 0,
        "windows": windows,
    }
    return meta, windows


def scan(
    capture_path: Path,
    windows: list[dict[str, Any]],
    max_silence_ms: int = 3000,
    window_ms: int = 300000,
    max_edge_ms: int = 2250,
    max_line_gap_ms: int = 2250,
    progress_cb: Callable[[int, int, int], None] | None = None,
) -> list[dict[str, Any]]:
    """Judge every window over its full span. Returns one row per window."""
    guard.assert_not_holdout(capture_path)
    starts = [w["start_ts_ms"] for w in windows]
    ends = [w["expiry_ts_ms"] for w in windows]
    idx_list = [w["window_index"] for w in windows]
    max_gap = {wi: 0 for wi in idx_list}
    last_ts: dict[int, int] = {}
    back_steps = {wi: 0 for wi in idx_list}
    n_lines = {wi: 0 for wi in idx_list}
    partial = {wi: 0 for wi in idx_list}
    book_count = {wi: 0 for wi in idx_list}
    line_gap = {wi: 0 for wi in idx_list}
    line_gap_at = {wi: 0 for wi in idx_list}
    prev_any: dict[int, int] = {}
    first_book: dict[int, int] = {}
    last_book: dict[int, int] = {}
    health: dict[int, list[str]] = {wi: [] for wi in idx_list}

    def locate(ts: int) -> int | None:
        lo, hi = 0, len(starts) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if ts < starts[mid]:
                hi = mid - 1
            elif ts >= ends[mid]:
                lo = mid + 1
            else:
                return mid
        return None

    total_bytes = capture_path.stat().st_size if progress_cb is not None else 0
    bytes_read = 0
    lines_seen = 0
    with capture_path.open("rb") as fh:
        for line in fh:
            if progress_cb is not None:
                bytes_read += len(line)
                lines_seen += 1
                if lines_seen % 4096 == 0:
                    progress_cb(bytes_read, total_bytes, lines_seen)
            if not line.startswith(PREFIX):
                continue
            try:
                ts = int(line[PREFIX_LEN : PREFIX_LEN + 13])
            except ValueError:
                continue
            idx = locate(ts)
            if idx is None:
                continue
            wi = windows[idx]["window_index"]
            n_lines[wi] += 1
            prev_a = prev_any.get(wi)
            if prev_a is not None and ts > prev_a and ts - prev_a > line_gap[wi]:
                line_gap[wi] = ts - prev_a
                line_gap_at[wi] = prev_a - starts[idx]
            if prev_a is None or ts > prev_a:
                prev_any[wi] = ts
            stripped = line.rstrip(b"\r\n")
            if not stripped.endswith(b"}"):
                partial[wi] += 1
            if b'"event":"feed_health"' in line:
                try:
                    payload = json.loads(line).get("payload") or {}
                except ValueError:
                    continue
                for kind in payload:
                    if kind in FAIL_HEALTH:
                        health[wi].append(kind)
                continue
            if not any(marker in line for marker in BOOK_EVENTS):
                continue
            prev = last_ts.get(wi)
            if prev is not None:
                if ts < prev:
                    back_steps[wi] += 1
                elif ts > prev:
                    max_gap[wi] = max(max_gap[wi], ts - prev)
            last_ts[wi] = ts
            book_count[wi] += 1
            first_book.setdefault(wi, ts)
            last_book[wi] = ts

    if progress_cb is not None:
        progress_cb(total_bytes, total_bytes, lines_seen)

    rows = []
    for w in windows:
        wi = w["window_index"]
        start, expiry = w["start_ts_ms"], w["expiry_ts_ms"]
        span_ms = expiry - start
        head = None if wi not in first_book else first_book[wi] - start
        tail = None if wi not in last_book else expiry - last_book[wi]
        reasons, warn = [], []
        if span_ms != window_ms:
            reasons.append(f"bad_span_{span_ms}ms")
        if not book_count[wi]:
            reasons.append("no_book_events")
        elif head is not None and head > max_edge_ms:
            reasons.append(f"late_start_{head}ms")
        if tail is not None and tail > max_edge_ms:
            reasons.append(f"early_stop_{tail}ms")
        if line_gap[wi] > max_line_gap_ms:
            reasons.append(f"line_gap_{line_gap[wi]}ms_at_{line_gap_at[wi]}ms")
        if back_steps[wi]:
            reasons.append(f"out_of_order_{back_steps[wi]}")
        if partial[wi]:
            reasons.append(f"partial_lines_{partial[wi]}")
        if max_gap[wi] > max_silence_ms:
            warn.append(f"book_silence_{max_gap[wi]}ms")
        meta_events = w.get("events_count")
        if not w.get("complete"):
            reasons.append("incomplete")
        if w.get("truncation_reason"):
            reasons.append(f"truncated:{w['truncation_reason']}")
        if not w.get("reached_expiry"):
            reasons.append("no_expiry")
        if health[wi]:
            reasons.append("health:" + ",".join(sorted(set(health[wi]))))
        rows.append(
            {
                "window": wi,
                "slug": w.get("slug"),
                "span_ms": span_ms,
                "head_ms": head,
                "tail_ms": tail,
                "silence_ms": max_gap[wi],
                "max_book_silence_ms": max_gap[wi],
                "line_gap_ms": line_gap[wi],
                "line_gap_at_ms": line_gap_at[wi],
                "out_of_order": back_steps[wi],
                "partial_lines": partial[wi],
                "book_events": book_count[wi],
                "raw_lines": n_lines[wi],
                "meta_events": meta_events,
                "warn": warn,
                "pass": not reasons,
                "reasons": reasons,
            }
        )
    return rows


def _sec(ms: int | None) -> str:
    return "n/a" if ms is None else f"{ms / 1000:.2f}s"


def _span(ms: int) -> str:
    return f"{ms / 1000:g}s"


def _reason(text: str) -> str:
    return re.sub(r"(\d+)ms", lambda m: _sec(int(m.group(1))), text)


def _collect_targets(args: argparse.Namespace) -> list[tuple[str, Path, dict[str, Any], list[dict[str, Any]]]]:
    targets: list[tuple[str, Path, dict[str, Any], list[dict[str, Any]]]] = []
    if args.input:
        inp = Path(args.input)
        guard.assert_not_holdout(inp)
        files = (
            [inp]
            if inp.is_file()
            else sorted(
                p
                for p in inp.glob("*.jsonl")
                if not p.name.endswith(".inprogress.jsonl")
            )
        )
        for path in files:
            guard.assert_not_holdout(path)
            meta, windows = load_windows_from_jsonl(path)
            targets.append((path.stem, path, meta, windows))
        return targets

    campaign = Path(args.campaign_dir)
    guard.assert_not_holdout(campaign)
    captures = args.capture
    if args.all or not captures:
        captures = sorted(
            p.name.removesuffix(".metadata.json")
            for p in (campaign / "metadata").glob("*.metadata.json")
            if not p.name.endswith(".incomplete.metadata.json")
        )
    for capture in captures:
        raw = campaign / "raw" / f"{capture}.jsonl"
        guard.assert_not_holdout(raw)
        if not raw.exists():
            print(f"[gate] {capture}: SKIP, raw file missing")
            continue
        meta, windows = load_windows(campaign, capture)
        targets.append((capture, raw, meta, windows))
    return targets


def run_scan(args: argparse.Namespace) -> int:
    targets = _collect_targets(args)
    print(
        f"[gate] {len(targets)} captures | window {_span(args.window_ms)} | "
        f"edge limit {_sec(args.max_edge_ms)} | line gap limit {_sec(args.max_line_gap_ms)} | "
        f"book silence warn {_sec(args.max_silence_ms)}"
    )
    total_caps = len(targets)
    print(
        f"[gate] {'#/of':<5} {'capture':<29} {'wins':>8} {'left':>7}  "
        f"{'clean':>7} {'span':>6} {'start':>7} {'stop':>7} {'book':>7} {'line':>7} {'warn':>5}"
    )
    excluded: list[dict[str, Any]] = []
    total_windows = 0
    failed_windows = 0
    flag_failures = False
    report: dict[str, Any] = {
        "window_ms": args.window_ms,
        "max_edge_ms": args.max_edge_ms,
        "max_line_gap_ms": args.max_line_gap_ms,
        "max_silence_ms": args.max_silence_ms,
        "captures": [],
        "excluded_windows": 0,
    }
    for cap_no, (capture, raw, meta, windows) in enumerate(targets):
        print(
            f"[gate] {cap_no + 1:>2}/{total_caps:<2} {capture:<29} "
            f"{len(windows):>3} wins {total_caps - cap_no - 1:>2} left  ",
            end="",
            flush=True,
        )
        if not windows:
            print("NO_WINDOWS")
            excluded.append({"capture": capture, "window_index": 0, "reasons": ["no_windows"]})
            report["excluded_windows"] += 1
            continue
        rows = scan(
            raw,
            windows,
            args.max_silence_ms,
            args.window_ms,
            args.max_edge_ms,
            args.max_line_gap_ms,
        )
        failed = [r for r in rows if not r["pass"]]
        failed_windows += len(failed)
        for r in failed:
            excluded.append(
                {"capture": capture, "window_index": r["window"], "reasons": r["reasons"]}
            )
        report["excluded_windows"] += len(failed)
        report["captures"].append(
            {
                "capture": capture,
                "integrity_ok": meta.get("integrity_ok"),
                "feeds_replay_ok": meta.get("feeds_replay_ok"),
                "invalid_lines": meta.get("invalid_lines"),
                "binary_sha256": meta.get("binary_sha256"),
                "windows": len(windows),
                "failed": len(failed),
                "warned": sum(1 for r in rows if r["warn"]),
                "worst_silence_ms": max((r["silence_ms"] for r in rows), default=0),
                "rows": rows,
            }
        )
        total_windows += len(windows)
        edges = [r["head_ms"] for r in rows if r["head_ms"] is not None]
        tails = [r["tail_ms"] for r in rows if r["tail_ms"] is not None]
        spans = sorted({r["span_ms"] for r in rows})
        span_txt = (
            _span(spans[0])
            if len(spans) == 1
            else f"{spans[0] / 1000:g}-{spans[-1] / 1000:g}s"
        )
        clean_txt = f"{len(windows) - len(failed)}/{len(windows)}"
        warned = sum(1 for r in rows if r["warn"])
        print(
            f"{clean_txt:>7} {span_txt:>6} "
            f"{_sec(max(edges, default=0)):>7} {_sec(max(tails, default=0)):>7} "
            f"{_sec(report['captures'][-1]['worst_silence_ms']):>7} "
            f"{_sec(max((r['line_gap_ms'] for r in rows), default=0)):>7} {warned:>5}"
        )
        if args.verbose:
            print(
                f"        {'win':<5} {'span':>5} {'start':>7} {'stop':>7} "
                f"{'book':>7} {'line':>7} {'lines':>11} {'meta':>11}"
            )
            for r in rows:
                label = f"w{r['window']:02d}"
                meta_txt = "-" if r["meta_events"] is None else f"{r['meta_events']:,}"
                print(
                    f"        {label:<5} {_span(r['span_ms']):>5} "
                    f"{_sec(r['head_ms']):>7} {_sec(r['tail_ms']):>7} "
                    f"{_sec(r['silence_ms']):>7} {_sec(r['line_gap_ms']):>7} "
                    f"{r['raw_lines']:>11,} {meta_txt:>11}  "
                    f"{'PASS' if r['pass'] else 'FAIL'}"
                    + (f"  {','.join(r['warn'])}" if r["warn"] else "")
                )
        for r in failed:
            print(
                f"        w{r['window']:02d} EXCLUDE  "
                + ", ".join(_reason(x) for x in r["reasons"])
            )
        if meta.get("integrity_ok") is not True or meta.get("feeds_replay_ok") is not True:
            flag_failures = True
            print("        capture-level flag: file integrity or replay check failed")

    print(
        f"[gate] {len(report['captures'])} captures | {total_windows} windows | "
        f"{total_windows - failed_windows} clean | {len(excluded)} excluded"
    )
    if args.write_exclusions:
        Path(args.write_exclusions).write_text(
            json.dumps({"excluded": excluded}, indent=2), encoding="utf-8"
        )
        print(f"[gate] wrote {args.write_exclusions}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.strict_pristine and (excluded or total_windows == 0 or flag_failures):
        return 1
    return 0


def run_filter(args: argparse.Namespace) -> int:
    rows = json.loads(Path(args.filter_windows).read_text(encoding="utf-8"))
    excl_path = Path(args.exclusions) if args.exclusions else None
    bad: set[tuple[str, int]] = set()
    if excl_path and excl_path.exists():
        for e in json.loads(excl_path.read_text(encoding="utf-8")).get("excluded", []):
            bad.add((e["capture"], e["window_index"]))
    kept = [r for r in rows if (r["capture"], r["window_index"]) not in bad]
    dropped = len(rows) - len(kept)
    usable = sum(1 for r in kept if r.get("base_complete") and r.get("cand_complete"))
    Path(args.filtered_out).write_text(json.dumps(kept, indent=2), encoding="utf-8")
    print(f"[filter] {len(rows)} -> {len(kept)} rows ({usable} usable), dropped {dropped}")
    for cap, wi in sorted(bad):
        print(f"        dropped {cap} window {wi}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="Standalone 1w JSONL file or directory of JSONL files.")
    ap.add_argument("--campaign-dir")
    ap.add_argument("--capture", action="append", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--strict-pristine", action="store_true", help="Exit non-zero on any failure.")
    ap.add_argument("--max-silence-ms", type=int, default=3000)
    ap.add_argument(
        "--interval",
        choices=tuple(guard.SUPPORTED_WINDOW_SPANS_MS),
        default=None,
        help="Market interval (`5m` or `15m`) used to resolve default --window-ms.",
    )
    ap.add_argument("--window-ms", type=int, default=None)
    ap.add_argument("--max-edge-ms", type=int, default=2250)
    ap.add_argument("--max-line-gap-ms", type=int, default=2250)
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--write-exclusions")
    ap.add_argument("--json")
    ap.add_argument("--filter-windows")
    ap.add_argument("--exclusions")
    ap.add_argument("--filtered-out")
    args = ap.parse_args(argv)

    if args.interval is not None:
        interval_ms = guard.interval_window_ms(args.interval)
        if args.window_ms is not None and args.window_ms != interval_ms:
            ap.error(
                f"--interval {args.interval} ({interval_ms}ms) conflicts with --window-ms {args.window_ms}"
            )
        args.window_ms = interval_ms
    elif args.window_ms is None:
        args.window_ms = guard.WINDOW_SPAN_MS

    if args.filter_windows:
        if not args.filtered_out:
            ap.error("--filter-windows requires --filtered-out")
        return run_filter(args)
    if not args.input and not args.campaign_dir:
        ap.error("--input or --campaign-dir is required for a scan")
    return run_scan(args)


if __name__ == "__main__":
    sys.exit(main())
