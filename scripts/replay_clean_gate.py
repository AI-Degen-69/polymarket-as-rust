#!/usr/bin/env python3
"""Replay clean gate: per-window feed-gap check for offline replay.

The replay is offline and trusts the capture, so this gate is the only place
that can reject poisoned input. It judges windows, never whole captures. A
capture with two bad windows keeps its other windows.

Each window is judged over its own 300 s span. A window fails when any of these
hold: the span is not 300000 ms, the first book event lands after --max-edge-ms,
the last book event lands before expiry minus --max-edge-ms, no book event
appears, no line of any kind appears for longer than --max-line-gap-ms inside
the window, the window is incomplete, was truncated, never reached expiry, or holds
a recorded StaleTimeout/Disconnected/RingOverflow event. Book silence, out-of-
order lines and partial lines are warnings. Silence is not a failure because
every window carries 1-3 s holes in both populations.

Thresholds default to the measured envelope of the 517 clean windows in this
campaign: late start 1482 ms, early stop 2115 ms, line gap 1848 ms. Both edge
and line-gap defaults sit at 2250 ms, above those maxima.
Metadata events_count and first_event_ts_ms are not compared to raw line counts.
They differ by design and such a comparison only produced noise.

Two modes:
  scan:   --campaign-dir <dir> [--capture <id> ...] [--all]
  filter: --filter-windows <windows_paired.json> --filtered-out <clean.json>

Usage:
  python -B scripts/replay_clean_gate.py --campaign-dir <dir> --all \
      --write-exclusions exclusions.json
  python -B scripts/replay_clean_gate.py --filter-windows w.json \
      --exclusions exclusions.json --filtered-out w_clean.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PREFIX = b'{"ts_unix_ms":'
PREFIX_LEN = len(PREFIX)
FAIL_HEALTH = {"StaleTimeout", "Disconnected", "RingOverflow", "Error"}
BOOK_EVENTS = (
    b'"event":"poly_book"',
    b'"event":"poly_price_change"',
    b'"event":"poly_bba"',
    b'"event":"poly_tick_size"',
)


def load_windows(campaign: Path, capture: str) -> tuple[dict, list[dict]]:
    meta = json.loads((campaign / "metadata" / f"{capture}.metadata.json").read_text(encoding="utf-8"))
    windows = sorted(meta.get("windows") or [], key=lambda w: w["start_ts_ms"])
    return meta, windows


def scan(
    capture_path: Path,
    windows: list[dict],
    max_silence_ms: int,
    window_ms: int,
    max_edge_ms: int,
    max_line_gap_ms: int,
) -> list[dict]:
    """Judge every window over its full span. Returns one row per window."""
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
    health = {wi: [] for wi in idx_list}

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

    with capture_path.open("rb") as fh:
        for line in fh:
            if not line.startswith(PREFIX):
                continue
            try:
                ts = int(line[PREFIX_LEN:PREFIX_LEN + 13])
            except ValueError:
                continue
            idx = locate(ts)
            if idx is None:
                continue
            wi = windows[idx]["window_index"]
            n_lines[wi] += 1
            prev_a = prev_any.get(wi)
            if prev_a is not None and ts > prev_a:
                if ts - prev_a > line_gap[wi]:
                    line_gap[wi] = ts - prev_a
                    line_gap_at[wi] = prev_a - starts[idx]
            if prev_a is None or ts > prev_a:
                prev_any[wi] = ts
            if line[-2:-1] != b"}" and line[-1:] != b"}":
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
        if max_gap[wi] > max_silence_ms:
            warn.append(f"book_silence_{max_gap[wi]}ms")
        if back_steps[wi]:
            warn.append(f"out_of_order_{back_steps[wi]}")
        if partial[wi]:
            warn.append(f"partial_lines_{partial[wi]}")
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
                "line_gap_ms": line_gap[wi],
                "line_gap_at_ms": line_gap_at[wi],
                "book_events": book_count[wi],
                "raw_lines": n_lines[wi],
                "meta_events": meta_events,
                "warn": warn,
                "pass": not reasons,
                "reasons": reasons,
            }
        )
    return rows


def _sec(ms) -> str:
    """Milliseconds as seconds with two decimals, or n/a."""
    return "n/a" if ms is None else f"{ms / 1000:.2f}s"


def _span(ms: int) -> str:
    """A duration as seconds, with decimals only when needed."""
    return f"{ms / 1000:g}s"


def _reason(text: str) -> str:
    """Rewrite the millisecond numbers inside a reason code as seconds."""
    return re.sub(r"(\d+)ms", lambda m: _sec(int(m.group(1))), text)


def run_scan(args: argparse.Namespace) -> int:
    campaign = Path(args.campaign_dir)
    captures = args.capture
    if args.all or not captures:
        captures = sorted(
            p.name.removesuffix(".metadata.json")
            for p in (campaign / "metadata").glob("*.metadata.json")
            if not p.name.endswith(".incomplete.metadata.json")
        )

    print(
        f"[gate] {len(captures)} captures | window {_span(args.window_ms)} | "
        f"edge limit {_sec(args.max_edge_ms)} | line gap limit {_sec(args.max_line_gap_ms)} | "
        f"book silence warn {_sec(args.max_silence_ms)}"
    )
    total_caps = len(captures)
    print(
        f"[gate] {'#/of':<5} {'capture':<29} {'wins':>8} {'left':>7}  "
        f"{'clean':>7} {'span':>6} {'start':>7} {'stop':>7} {'book':>7} {'line':>7} {'warn':>5}"
    )
    excluded: list[dict] = []
    total_windows = 0
    report = {
        "window_ms": args.window_ms,
        "max_edge_ms": args.max_edge_ms,
        "max_line_gap_ms": args.max_line_gap_ms,
        "max_silence_ms": args.max_silence_ms,
        "captures": [],
        "excluded_windows": 0,
    }
    for cap_no, capture in enumerate(captures):
        meta, windows = load_windows(campaign, capture)
        raw = campaign / "raw" / f"{capture}.jsonl"
        if not raw.exists():
            print(f"[gate] {capture}: SKIP, raw file missing")
            continue
        print(
            f"[gate] {cap_no + 1:>2}/{total_caps:<2} {capture:<29} "
            f"{len(windows):>3} wins {total_caps - cap_no - 1:>2} left  ",
            end="",
            flush=True,
        )
        rows = scan(
            raw, windows, args.max_silence_ms, args.window_ms, args.max_edge_ms, args.max_line_gap_ms
        )
        failed = [r for r in rows if not r["pass"]]
        for r in failed:
            excluded.append({"capture": capture, "window_index": r["window"], "reasons": r["reasons"]})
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
        span_txt = _span(spans[0]) if len(spans) == 1 else f"{spans[0] / 1000:g}-{spans[-1] / 1000:g}s"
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
            print("        capture-level flag: file integrity or replay check failed")

    print(
        f"[gate] {len(report['captures'])} captures | {total_windows} windows | "
        f"{total_windows - len(excluded)} clean | {len(excluded)} excluded"
    )
    print("[gate] an excluded window leaves replay only for itself. Captures stay replayable.")
    if args.write_exclusions:
        Path(args.write_exclusions).write_text(json.dumps({"excluded": excluded}, indent=2), encoding="utf-8")
        print(f"[gate] wrote {args.write_exclusions}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campaign-dir")
    ap.add_argument("--capture", action="append", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--max-silence-ms", type=int, default=3000)
    ap.add_argument("--window-ms", type=int, default=300000)
    ap.add_argument("--max-edge-ms", type=int, default=2250)
    ap.add_argument("--max-line-gap-ms", type=int, default=2250)
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--write-exclusions")
    ap.add_argument("--json")
    ap.add_argument("--filter-windows")
    ap.add_argument("--exclusions")
    ap.add_argument("--filtered-out")
    args = ap.parse_args()

    if args.filter_windows:
        if not args.filtered_out:
            ap.error("--filter-windows requires --filtered-out")
        return run_filter(args)
    if not args.campaign_dir:
        ap.error("--campaign-dir is required for a scan")
    return run_scan(args)


if __name__ == "__main__":
    sys.exit(main())
