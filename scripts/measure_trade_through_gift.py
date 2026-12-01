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
UNLABELED = "unlabeled"


def window_start_from_slug(slug: str) -> int | None:
    try:
        return int(slug.rsplit("-", 1)[-1]) * 1000
    except (ValueError, IndexError):
        return None


def load_fills(campaign_dir: str) -> list[dict]:
    path = os.path.join(campaign_dir, "analysis", "fills.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def share(count: int, total: int) -> str:
    return "n/a" if not total else f"{100.0 * count / total:.2f}%"


def label_runs(fills: list[dict], campaign_dir: str) -> tuple[list[dict], str]:
    """Return fills carrying a run label, plus how that label was obtained.

    Newer `fills.json` rows carry `run` from build_paired_dataset.py. Older rows
    do not. Those follow the layout that script has always written: the
    candidate block first and the baseline block last inside each capture. The
    baseline block length is the capture's `base_fills_count` total.
    """
    if fills and all(fill.get("run") for fill in fills):
        return fills, "fill rows"

    path = os.path.join(campaign_dir, "analysis", "windows_paired.json")
    if not os.path.exists(path):
        return [dict(fill, run=UNLABELED) for fill in fills], UNLABELED

    with open(path, "r", encoding="utf-8") as handle:
        windows = json.load(handle)
    base_counts: collections.Counter[str] = collections.Counter()
    for row in windows:
        base_counts[row["capture"]] += int(row.get("base_fills_count") or 0)

    blocks: dict[str, list[dict]] = collections.defaultdict(list)
    for fill in fills:
        blocks[fill["capture"]].append(fill)

    labelled: list[dict] = []
    for capture, block in blocks.items():
        n_base = min(base_counts.get(capture, 0), len(block))
        split = len(block) - n_base
        for index, fill in enumerate(block):
            run = "baseline_run1" if index >= split else "candidate_run1"
            labelled.append(dict(fill, run=run))
    return labelled, "block order plus windows_paired.json base_fills_count"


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
    fills: list[dict],
    prints: list[tuple[str, str, int, int, int, int]],
) -> dict[str, collections.Counter]:
    """Counts per run label. Each fill belongs to exactly one run."""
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

    by_run: dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter
    )
    for fill in fills:
        counts = by_run[fill.get("run") or UNLABELED]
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

    return by_run


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--campaign-dir", required=True)
    parser.add_argument("--captures", default="")
    parser.add_argument("--json", default="")
    args = parser.parse_args()

    campaign_dir = args.campaign_dir
    fills, run_source = label_runs(load_fills(campaign_dir), campaign_dir)
    print(f"run labels: {run_source}", flush=True)

    per_capture_fills: dict[str, list[dict]] = collections.defaultdict(list)
    for fill in fills:
        per_capture_fills[fill["capture"]].append(fill)

    if args.captures:
        targets = [c.strip() for c in args.captures.split(",") if c.strip()]
    else:
        targets = sorted(per_capture_fills)

    raw_dir = os.path.join(campaign_dir, "raw")
    totals = collections.Counter()
    run_totals: dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter
    )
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
        cap_runs = measure_capture(per_capture_fills.get(capture, []), prints)
        for run, counts in cap_runs.items():
            totals.update(counts)
            run_totals[run].update(counts)
        per_capture[capture] = {
            "prints": len(prints),
            "bytes": size,
            "seconds": round(elapsed, 2),
            "runs": {run: dict(counts) for run, counts in cap_runs.items()},
        }
        cap_fills = sum(c.get("fills", 0) for c in cap_runs.values())
        cap_through = sum(c.get("trade_through", 0) for c in cap_runs.values())
        cap_matched = sum(c.get("matched_by_exchange_ts", 0) for c in cap_runs.values())
        cap_unmatched = sum(c.get("unmatched_print", 0) for c in cap_runs.values())
        rate = size / elapsed / 1e6 if elapsed > 0 else 0
        print(
            f"{capture}: prints={len(prints)} fills={cap_fills} "
            f"through={cap_through} matched={cap_matched} "
            f"unmatched={cap_unmatched} {elapsed:.1f}s {rate:.0f} MB/s",
            flush=True,
        )

    wall = time.time() - started
    totals["prints"] = sum(rec["prints"] for rec in per_capture.values())
    totals["bytes"] = bytes_read
    totals["seconds"] = round(sum(rec["seconds"] for rec in per_capture.values()), 2)
    report = {
        "campaign_dir": campaign_dir,
        "captures_scanned": len(per_capture),
        "bytes_read": bytes_read,
        "wall_seconds": round(wall, 2),
        "run_label_source": run_source,
        "totals": dict(totals),
        "runs": {run: dict(counts) for run, counts in run_totals.items()},
        "per_capture": per_capture,
    }

    print("\n=== by run ===")
    for run in sorted(run_totals):
        rc = run_totals[run]
        through = rc.get("trade_through", 0)
        print(
            f"{run}: fills={rc.get('fills', 0)} at_price={rc.get('at_price', 0)} "
            f"through={through} "
            f"earlier={rc.get('through_level_printed_earlier', 0)} "
            f"({share(rc.get('through_level_printed_earlier', 0), through)}) "
            f"no_earlier={rc.get('through_no_earlier_print', 0)} "
            f"({share(rc.get('through_no_earlier_print', 0), through)}) "
            f"never_printed={rc.get('through_no_print_anywhere', 0)} "
            f"({share(rc.get('through_no_print_anywhere', 0), through)}) "
            f"later={rc.get('through_level_printed_later', 0)} "
            f"({share(rc.get('through_level_printed_later', 0), through)})"
        )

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
        earlier = totals.get("through_level_printed_earlier", 0)
        later = totals.get("through_level_printed_later", 0)
        print(f"rate earlier-print-at-our-price: {share(earlier, through)}")
        print(f"rate later-print-at-our-price: {share(later, through)}")
    print(f"bytes: {bytes_read / 2**30:.2f} GiB in {wall:.1f}s")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=1)
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
