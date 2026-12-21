"""Summarize saved order-book snapshots into queue-depth statistics.

Read-only. Standard library only.

Writes raw/orderbook_queue_analysis.json from raw/orderbooks/orderbooks_snapshot.json.

Run from the repository root:
    python docs/research/2026-12-22-5m-maker-edge-verification/analyze_orderbooks.py
"""

from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"


def pct(values: list[float], q: float):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * (len(ordered) - 1)))], 3)


def sides(book: dict):
    bids = sorted(
        [(float(x["price"]), float(x["size"])) for x in book.get("bids", [])],
        key=lambda z: -z[0],
    )
    asks = sorted(
        [(float(x["price"]), float(x["size"])) for x in book.get("asks", [])],
        key=lambda z: z[0],
    )
    return bids, asks


def main() -> None:
    doc = json.loads((RAW / "orderbooks" / "orderbooks_snapshot.json").read_text())
    summary = {
        "source": "raw/orderbooks/orderbooks_snapshot.json",
        "markets": {},
        "btc5m_level_samples": [],
    }
    for fam, entry in doc["markets"].items():
        meta = entry["market"]
        rec = {
            "slug": meta["slug"],
            "metadata": {
                k: meta.get(k)
                for k in (
                    "orderMinSize",
                    "orderPriceMinTickSize",
                    "feesEnabled",
                    "makerRebatesFeeShareBps",
                    "clobRewards",
                    "spread",
                    "bestBid",
                    "bestAsk",
                    "volume",
                    "liquidity",
                )
            },
            "snapshots": [],
        }
        for snap_idx, snap in enumerate(entry["book_snapshots"]):
            per = []
            for book in snap["books"]:
                bids, asks = sides(book)
                bb = bids[0] if bids else None
                ba = asks[0] if asks else None
                bid_sizes = [size for _, size in bids]
                ask_sizes = [size for _, size in asks]
                out = {
                    "asset_id": book.get("asset_id"),
                    "best_bid": bb[0] if bb else None,
                    "best_ask": ba[0] if ba else None,
                    "spread_cents": round((ba[0] - bb[0]) * 100, 3)
                    if bb and ba
                    else None,
                    "top_bid_size": bb[1] if bb else None,
                    "top_ask_size": ba[1] if ba else None,
                    "bid_levels": len(bids),
                    "ask_levels": len(asks),
                    "bid_level_size_p50": pct(bid_sizes, 0.5),
                    "bid_level_size_p90": pct(bid_sizes, 0.9),
                    "ask_level_size_p50": pct(ask_sizes, 0.5),
                    "ask_level_size_p90": pct(ask_sizes, 0.9),
                    "bid_level_size_max": max(bid_sizes) if bid_sizes else None,
                    "ask_level_size_max": max(ask_sizes) if ask_sizes else None,
                }
                for c in (1, 2, 5, 10):
                    out[f"bid_depth_within_{c}c"] = (
                        round(
                            sum(s for p, s in bids if p >= bb[0] - c / 100 - 1e-9), 2
                        )
                        if bb
                        else None
                    )
                    out[f"ask_depth_within_{c}c"] = (
                        round(
                            sum(s for p, s in asks if p <= ba[0] + c / 100 + 1e-9), 2
                        )
                        if ba
                        else None
                    )
                per.append(out)
                if (
                    fam == "btc-updown-5m"
                    and snap_idx == 0
                    and len(per) <= 4
                ):
                    summary["btc5m_level_samples"].append(
                        {
                            "outcome_index": len(per) - 1,
                            "best_bid": bb[0] if bb else None,
                            "best_ask": ba[0] if ba else None,
                            "bid_levels": [
                                {"price": p, "size": s}
                                for p, s in bids
                                if 0.35 <= p <= 0.65
                            ][:20],
                            "ask_levels": [
                                {"price": p, "size": s}
                                for p, s in asks
                                if 0.35 <= p <= 0.65
                            ][:20],
                        }
                    )
            rec["snapshots"].append(
                {"fetched_at_unix": snap["fetched_at_unix"], "outcomes": per}
            )

        all_out = [o for s in rec["snapshots"] for o in s["outcomes"]]
        rec["aggregate"] = {
            "snapshots": len(rec["snapshots"]),
            "outcomes": len(all_out),
            "spread_cents_values": sorted(
                {o["spread_cents"] for o in all_out if o["spread_cents"] is not None}
            ),
            "best_bid_range": [
                min(o["best_bid"] for o in all_out),
                max(o["best_bid"] for o in all_out),
            ],
            "top_bid_size_median": pct(
                [o["top_bid_size"] for o in all_out if o["top_bid_size"]], 0.5
            ),
            "top_bid_size_min": min(
                o["top_bid_size"] for o in all_out if o["top_bid_size"]
            ),
            "top_bid_size_max": max(
                o["top_bid_size"] for o in all_out if o["top_bid_size"]
            ),
            "top_ask_size_median": pct(
                [o["top_ask_size"] for o in all_out if o["top_ask_size"]], 0.5
            ),
            "top_ask_size_min": min(
                o["top_ask_size"] for o in all_out if o["top_ask_size"]
            ),
            "top_ask_size_max": max(
                o["top_ask_size"] for o in all_out if o["top_ask_size"]
            ),
            "bid_depth_within_1c_median": pct(
                [o["bid_depth_within_1c"] for o in all_out if o["bid_depth_within_1c"] is not None],
                0.5,
            ),
            "bid_depth_within_5c_median": pct(
                [o["bid_depth_within_5c"] for o in all_out if o["bid_depth_within_5c"] is not None],
                0.5,
            ),
            "bid_level_size_p50_median": pct(
                [o["bid_level_size_p50"] for o in all_out if o["bid_level_size_p50"] is not None],
                0.5,
            ),
            "ask_level_size_p50_median": pct(
                [o["ask_level_size_p50"] for o in all_out if o["ask_level_size_p50"] is not None],
                0.5,
            ),
        }
        summary["markets"][fam] = rec

    out = RAW / "orderbook_queue_analysis.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    for fam, rec in summary["markets"].items():
        a = rec["aggregate"]
        print(
            fam,
            rec["slug"],
            "spread", a["spread_cents_values"],
            "top_bid_med", a["top_bid_size_median"],
            "bid1c_med", a["bid_depth_within_1c_median"],
            "bid5c_med", a["bid_depth_within_5c_median"],
        )


if __name__ == "__main__":
    main()
