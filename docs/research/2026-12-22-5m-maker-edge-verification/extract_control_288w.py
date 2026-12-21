"""Extract structured summary from the Stage 7 control replay JSONL.

Usage: python extract_control_288w.py <ctrl_46b_spr2c.jsonl>
Writes raw/stage7_control_288w_summary.json next to this script.
"""

from __future__ import annotations

import collections
import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "raw" / "stage7_control_288w_summary.json"


def main() -> None:
    path = pathlib.Path(sys.argv[1])
    summary = None
    fills = []
    merges = []
    rollovers = []
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            if '"event":"summary"' in line:
                summary = json.loads(line)["payload"]
            elif '"event":"fill"' in line:
                fills.append(json.loads(line)["payload"])
            elif '"event":"merge"' in line:
                merges.append(json.loads(line)["payload"])
            elif '"event":"epoch_rollover"' in line:
                rollovers.append(json.loads(line)["payload"])

    fill_sizes = [f["filled_shares_micro"] / 1e6 for f in fills]
    ahead = [f.get("volume_ahead_at_submit_micro", 0) / 1e6 for f in fills]
    fill_prices = [f["price_micro"] / 1e6 for f in fills]

    merge_buckets = collections.defaultdict(lambda: {"events": 0, "pairs": 0.0, "gain_usd": 0.0})
    for m in merges:
        pair_cost = m["pair_cost_micro"] / 1e6
        if pair_cost < 0.75:
            key = "<0.75"
        elif pair_cost < 0.90:
            key = "0.75-0.90"
        elif pair_cost < 0.99:
            key = "0.90-0.99"
        elif pair_cost < 1.00:
            key = "0.99-1.00"
        else:
            key = ">=1.00"
        b = merge_buckets[key]
        b["events"] += 1
        b["pairs"] += m["merged_pairs_micro"] / 1e6
        b["gain_usd"] += m["realized_gain_micro"] / 1e6

    price_buckets = collections.Counter()
    for p in fill_prices:
        if p < 0.30:
            price_buckets["<0.30"] += 1
        elif p <= 0.65:
            price_buckets["0.30-0.65"] += 1
        else:
            price_buckets[">0.65"] += 1

    out = {
        "source_file": str(path),
        "summary_event_payload": summary,
        "rollover_count": len(rollovers),
        "fills_count": len(fills),
        "fill_stats": {
            "partial_fills": sum(1 for f in fills if f.get("is_partial_fill")),
            "partial_share": round(sum(1 for f in fills if f.get("is_partial_fill")) / len(fills), 4),
            "empty_queue_fills": sum(
                1 for f in fills if (f.get("volume_ahead_at_submit_micro") or 0) == 0
            ),
            "empty_queue_share": round(
                sum(1 for f in fills if (f.get("volume_ahead_at_submit_micro") or 0) == 0)
                / len(fills),
                4,
            ),
            "mean_volume_ahead_shares": round(statistics.mean(ahead), 3),
            "median_fill_shares": round(statistics.median(fill_sizes), 4),
            "mean_fill_shares": round(statistics.mean(fill_sizes), 4),
            "fill_price_buckets": dict(price_buckets),
            "fill_price_min": min(fill_prices),
            "fill_price_max": max(fill_prices),
        },
        "merges_count": len(merges),
        "merge_pair_cost_buckets": dict(merge_buckets),
        "merges_by_source": dict(collections.Counter(m.get("source") for m in merges)),
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
