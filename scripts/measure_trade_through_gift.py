"""Trade-through print test on collected forward-testing windows.

For every fill, classify the triggering print as at-price or trade-through, then
test whether a print at our exact price appeared earlier in the same window.

One question only: was the level we filled at a level the tape visited? The test
does not size any bias. The trade-through branch fills us at our own price while
the tape printed a worse one, so that branch is price-conservative.

Read-only. Opens capture files for reading only. Writes nothing unless --json is
given. Does not touch MIN_WINDOWS or any threshold.

Results: docs/paper-fill-print-test.md

Usage:
    python scripts/measure_trade_through_gift.py --campaign-dir <dir> [--captures a,b] [--json <path>]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

WINDOW_MS = 300_000
PRINT_MARK = b'"poly_trade"'


def window_start_from_slug(slug: str) -> int | None:
    try:
        return int(slug.rsplit("-", 1)[-1]) * 1000
    except (ValueError, IndexError):
        return None


def load_fills(campaign_dir: str) -> list[dict]:
    path = os.path.join(campaign_dir, "analysis", "fills.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def window_bounds(campaign_dir: str) -> dict[str, list[tuple[int, int, str]]]:
    """capture -> [(start_ms, end_ms, slug)] sorted by start."""
    path = os.path.join(campaign_dir, "analysis", "windows_paired.json")
    with open(path, "r", encoding="utf-8") as handle:
        windows = json.load(handle)
    out: dict[str, dict[str, int]] = collections.defaultdict(dict)
    for win in windows:
        slug = win.get("market_slug") or ""
        start = window_start_from_slug(slug)
        if start is None:
            continue
        out[win["capture"]][slug] = start
    return {
        cap: sorted(((s, s + WINDOW_MS, slug) for slug, s in slugs.items()))
        for cap, slugs in out.items()
    }


def window_for_ts(bounds: list[tuple[int, int, str]], ts_ms: int) -> str | None:
    for start, end, slug in bounds:
        if start <= ts_ms < end:
            return slug
    return None


def read_anchor(path: str) -> tuple[int, int]:
    """Replay anchors the sim clock on the first envelope: (ts_unix_ms, mono_ns)."""
    with open(path, "rb") as handle:
        for line in handle:
            if not line.strip():
                continue
            rec = json.loads(line)
            return int(rec["ts_unix_ms"]), int(rec["mono_ns"])
    raise ValueError("empty capture file")


def scan_prints(path: str) -> list[tuple[str, str, int, int, int, int]]:
    """Returns (outcome, side, price_micro, size_micro, sim_ms, exch_ts_ms).

    `sim_ms` reproduces the replay clock exactly:
    anchor_ts_ms + (mono_ns - anchor_mono_ns) / 1_000_000.
    """
    anchor_ts_ms, anchor_mono_ns = read_anchor(path)
    prints: list[tuple[str, str, int, int, int, int]] = []
    with open(path, "rb") as handle:
        for line in handle:
            if PRINT_MARK not in line:
                continue
            try:
                rec = json.loads(line)
                trade = rec["payload"]["LastTrade"]
            except (ValueError, KeyError, TypeError):
                continue
            try:
                mono_ns = int(rec["mono_ns"])
                prints.append(
                    (
                        trade["outcome"],
                        trade["side"],
                        int(trade["price"]),
                        int(trade["size"]),
                        anchor_ts_ms + (mono_ns - anchor_mono_ns) // 1_000_000,
                        int(trade["exch_ts_ms"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
    return prints


def measure_capture(
    capture: str,
    fills: list[dict],
    bounds: list[tuple[int, int, str]],
    prints: list[tuple[str, str, int, int, int, int]],
) -> dict:
    # index: (outcome, side, price) -> sorted ts list
    by_level: dict[tuple[str, str, int], list[int]] = collections.defaultdict(list)
    by_ts: dict[tuple[str, int], list[tuple[str, int]]] = collections.defaultdict(list)
    price_sides_at_ts: dict[tuple[str, int], list[tuple[str, str, int]]] = collections.defaultdict(list)
    for outcome, side, price, _size, ts, exch in prints:
        by_level[(outcome, side, price)].append(ts)
        by_ts[(outcome, ts)].append((side, price))
        price_sides_at_ts[(outcome, exch)].append((side, price))
    for ts_list in by_level.values():
        ts_list.sort()

    counts = collections.Counter()
    for fill in fills:
        outcome = fill["outcome"]
        side = fill["side"]
        price = int(fill["price_micro"])
        ts = int(fill["fill_ts_ms"])
        opp = "Sell" if side.upper() == "BUY" else "Buy"

        counts["fills"] += 1
        same_ts = [(s, p) for s, p in by_ts.get((outcome, ts), []) if s == opp]
        if not same_ts:
            exact = [
                (s, p)
                for s, p in price_sides_at_ts.get((outcome, ts), [])
                if s == opp
            ]
            if exact:
                counts["matched_by_exchange_ts"] += 1
                same_ts = exact
            else:
                counts["unmatched_print"] += 1
                continue

        distinct = {p for _s, p in same_ts}
        if len(distinct) > 1:
            counts["ambiguous_multi_print_same_ms"] += 1
        if side.upper() == "BUY":
            through = [p for p in distinct if p < price]
            at = [p for p in distinct if p == price]
        else:
            through = [p for p in distinct if p > price]
            at = [p for p in distinct if p == price]

        if at:
            counts["at_price"] += 1
            continue
        if not through:
            counts["no_price_match"] += 1
            continue

        counts["trade_through"] += 1
        slug = fill.get("market_slug")
        level_ts = by_level.get((outcome, opp, price), [])

        start = window_start_from_slug(slug) if slug else None
        if start is None:
            counts["trade_through_no_window"] += 1
            continue
        end = start + WINDOW_MS

        earlier = sum(1 for t in level_ts if start <= t < ts)
        later = sum(1 for t in level_ts if ts < t < end)
        before_any = sum(1 for t in level_ts if t < ts)

        if earlier:
            counts["through_level_printed_earlier"] += 1
        if later:
            counts["through_level_printed_later"] += 1
        counts["through_earlier_print_count"] += earlier
        counts["through_later_print_count"] += later
        counts["through_before_any_print_count"] += before_any
        if earlier == 0:
            counts["through_no_earlier_print"] += 1
        if earlier == 0 and later == 0:
            counts["through_no_print_anywhere"] += 1

    return counts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--campaign-dir", required=True)
    parser.add_argument("--captures", default="")
    parser.add_argument("--json", default="")
    args = parser.parse_args()

    campaign_dir = args.campaign_dir
    fills = load_fills(campaign_dir)
    bounds = window_bounds(campaign_dir)

    per_capture_fills: dict[str, list[dict]] = collections.defaultdict(list)
    for fill in fills:
        per_capture_fills[fill["capture"]].append(fill)

    if args.captures:
        targets = [c.strip() for c in args.captures.split(",") if c.strip()]
    else:
        targets = sorted(per_capture_fills)

    raw_dir = os.path.join(campaign_dir, "raw")
    totals = collections.Counter()
    per_capture: dict[str, dict] = {}
    started = time.time()
    bytes_read = 0

    for capture in targets:
        path = os.path.join(raw_dir, capture + ".jsonl")
        if not os.path.exists(path):
            print(f"SKIP missing capture file: {capture}", file=sys.stderr)
            continue
        size = os.path.getsize(path)
        t0 = time.time()
        prints = scan_prints(path)
        elapsed = time.time() - t0
        bytes_read += size
        counts = measure_capture(
            capture, per_capture_fills.get(capture, []), bounds.get(capture, []), prints
        )
        counts["prints"] = len(prints)
        counts["bytes"] = size
        counts["seconds"] = round(elapsed, 2)
        per_capture[capture] = dict(counts)
        totals.update(counts)
        rate = size / elapsed / 1e6 if elapsed > 0 else 0
        print(
            f"{capture}: prints={len(prints)} fills={counts['fills']} "
            f"through={counts['trade_through']} matched={counts['matched_by_exchange_ts']} "
            f"unmatched={counts['unmatched_print']} {elapsed:.1f}s {rate:.0f} MB/s",
            flush=True,
        )

    wall = time.time() - started
    report = {
        "campaign_dir": campaign_dir,
        "captures_scanned": len(per_capture),
        "bytes_read": bytes_read,
        "wall_seconds": round(wall, 2),
        "totals": dict(totals),
        "per_capture": per_capture,
    }

    print("\n=== totals ===")
    for key in (
        "fills",
        "matched_by_exchange_ts",
        "unmatched_print",
        "at_price",
        "trade_through",
        "no_price_match",
        "ambiguous_multi_print_same_ms",
        "through_level_printed_earlier",
        "through_level_printed_later",
        "through_no_earlier_print",
        "through_no_print_anywhere",
        "through_earlier_print_count",
        "through_later_print_count",
    ):
        print(f"{key}: {totals.get(key, 0)}")

    through = totals.get("trade_through", 0)
    if through:
        print(
            "rate earlier-print-at-our-price: %.2f%%"
            % (100.0 * totals.get("through_level_printed_earlier", 0) / through)
        )
        print(
            "rate later-print-at-our-price: %.2f%%"
            % (100.0 * totals.get("through_level_printed_later", 0) / through)
        )
    print("bytes: %.2f GiB in %.1fs" % (bytes_read / 2**30, wall))

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=1)
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
