"""Analyze raw snapshots and trades from the live microstructure scan.

Run from the repository root:
    python docs/research/2026-12-22-live-microstructure-scan/analyze_scan.py
"""

from __future__ import annotations

import bisect
import gzip
import json
import math
import pathlib
import statistics

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"
EPS = 1e-9


def pct(values: list[float], q: float):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return round(vals[0], 4)
    pos = q * (len(vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return round(vals[lo], 4)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (pos - lo), 4)


def med(values: list[float]):
    if not values:
        return None
    return round(statistics.median(values), 4)


def mean(values: list[float]):
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def summarize(values: list[float]) -> dict:
    return {
        "n": len(values),
        "median": med(values),
        "mean": mean(values),
        "p10": pct(values, 0.10),
        "p25": pct(values, 0.25),
        "p75": pct(values, 0.75),
        "p90": pct(values, 0.90),
        "min": round(min(values), 4) if values else None,
        "max": round(max(values), 4) if values else None,
    }


def market_mid(rec_market: dict):
    vals = []
    for tok in rec_market.get("tokens", []):
        mid = tok.get("mid")
        if mid is None:
            continue
        vals.append(mid if tok.get("outcome_index") == 0 else 1.0 - mid)
    if not vals:
        return None
    return sum(vals) / len(vals)


def trade_markouts(snaps: list[dict], rows: list[dict], fee_rate: float | None) -> dict:
    """Treat every printed taker trade as a maker fill at the print price.

    Measures gross maker markout = spread at entry minus adverse mid move to exit.
    Ignores queue position, fill probability, and inventory unwind.
    """
    token_mids: dict[str, list[tuple[float, float]]] = {}
    for s in snaps:
        for tok in s["tokens"]:
            if tok.get("mid") is None:
                continue
            token_mids.setdefault(tok["token_id"], []).append((s["ts"], tok["mid"]))
    for series in token_mids.values():
        series.sort()

    def mid_at(token: str, ts: float, max_lag_s: float):
        series = token_mids.get(token)
        if not series:
            return None
        idx = bisect.bisect_right(series, (ts, math.inf)) - 1
        if idx < 0:
            return None
        t0, m0 = series[idx]
        return m0 if ts - t0 <= max_lag_s else None

    def mid_after(token: str, ts: float, lag_s: float, max_wait_s: float = 10.0):
        series = token_mids.get(token)
        if not series:
            return None
        idx = bisect.bisect_left(series, (ts + lag_s - 0.01, -math.inf))
        if idx >= len(series):
            return None
        t0, m0 = series[idx]
        return m0 if t0 - (ts + lag_s) <= max_wait_s else None

    entry_mids: list[tuple[dict, float]] = []
    for row in rows:
        ts = row.get("ts")
        price = row.get("price")
        token = row.get("token_id")
        side = str(row.get("side") or "").upper()
        if not isinstance(ts, (int, float)) or price is None or not token or side not in ("BUY", "SELL"):
            continue
        mid = mid_at(str(token), float(ts), 12.0)
        if mid is None:
            continue
        entry_mids.append((row, mid))

    fee_c = [
        (fee_rate or 0.0) * float(r["price"]) * (1.0 - float(r["price"])) * 100.0
        for r, _ in entry_mids
    ]
    sizes = [float(r.get("size") or 0.0) for r, _ in entry_mids]
    fees_usd = sum(
        sizes[i] * (fee_rate or 0.0) * float(entry_mids[i][0]["price"]) * (1.0 - float(entry_mids[i][0]["price"]))
        for i in range(len(entry_mids))
    )
    rebate_usd = {"tier1_3pct": round(fees_usd * 0.03, 4), "tier4_15pct": round(fees_usd * 0.15, 4)}

    lags = {}
    for lag in (5, 15, 30, 60):
        pnls, edges, adverse, w_pnls = [], [], [], []
        total_usd = 0.0
        shares = 0.0
        for row, mid_entry in entry_mids:
            ts = float(row["ts"])
            mid_exit = mid_after(str(row["token_id"]), ts, float(lag))
            if mid_exit is None:
                continue
            price = float(row["price"])
            size = float(row.get("size") or 0.0)
            side = str(row.get("side") or "").upper()
            if side == "BUY":
                edge = (price - mid_entry) * 100.0
                pnl = (price - mid_exit) * 100.0
            else:
                edge = (mid_entry - price) * 100.0
                pnl = (mid_exit - price) * 100.0
            pnls.append(pnl)
            edges.append(edge)
            adverse.append(edge - pnl)
            total_usd += size * pnl / 100.0
            shares += size
            w_pnls.append((pnl, size))
        lags[str(lag)] = {
            "n": len(pnls),
            "shares": round(shares, 2),
            "entry_edge_c_mean": mean(edges),
            "entry_edge_c_median": med(edges),
            "markout_c_mean": mean(pnls),
            "markout_c_median": med(pnls),
            "markout_c_p25": pct(pnls, 0.25),
            "markout_c_p75": pct(pnls, 0.75),
            "adverse_c_mean": mean(adverse),
            "total_usd": round(total_usd, 4),
            "usd_per_share": round(total_usd / shares, 6) if shares else None,
            "win_pct": round(100.0 * sum(1 for p, _ in w_pnls if p > 0) / len(w_pnls), 2) if w_pnls else None,
        }

    return {
        "matched_trades": len(entry_mids),
        "fee_c_per_share_mean": mean(fee_c),
        "fee_usd_total": round(fees_usd, 4),
        "maker_rebate_usd_at_3pct": rebate_usd["tier1_3pct"],
        "maker_rebate_usd_at_15pct": rebate_usd["tier4_15pct"],
        "lags": lags,
    }


def main() -> None:
    meta_doc = json.loads((RAW / "markets.json").read_text(encoding="utf-8"))
    scan_meta = json.loads((RAW / "scan_meta.json").read_text(encoding="utf-8"))
    scan_start = scan_meta["scan_start"]
    scan_end = scan_meta["scan_end"]
    registry = meta_doc["markets"]
    slug_windows = meta_doc["slug_windows"]

    with gzip.open(RAW / "snapshots.jsonl.gz", "rt", encoding="utf-8") as fh:
        records = [json.loads(line) for line in fh if line.strip()]

    # key -> list of snapshot records (key, slug, ts, tokens)
    per_key: dict[str, list[dict]] = {}
    for rec in records:
        for key, mkt in rec["markets"].items():
            per_key.setdefault(key, []).append(
                {
                    "cycle": rec["cycle"],
                    "ts": rec["ts"],
                    "iso": rec["iso"],
                    "slug": mkt["slug"],
                    "window_start": mkt["window_start"],
                    "period_s": mkt["period_s"],
                    "tokens": mkt["tokens"],
                }
            )

    # Load all trades once, grouped by (key, slug).
    trades_by_key: dict[str, list[dict]] = {}
    trade_files = sorted((RAW / "trades").glob("*.jsonl.gz"))
    slug_to_key = {slug: info["key"] for slug, info in slug_windows.items()}
    for path in trade_files:
        slug = path.name[: -len(".jsonl.gz")]
        key = slug_to_key.get(slug)
        if not key:
            continue
        rows = []
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                ts = row.get("ts")
                if isinstance(ts, (int, float)) and scan_start <= ts <= scan_end + 5:
                    rows.append(row)
        trades_by_key.setdefault(key, []).extend(rows)

    analysis = {
        "scan": {
            "start": scan_start,
            "end": scan_end,
            "duration_s": scan_end - scan_start,
            "cycles": scan_meta["cycles"],
            "book_errors": scan_meta["book_errors"],
        },
        "markets": {},
    }

    for key, snaps in per_key.items():
        slugs = sorted({s["slug"] for s in snaps})
        first_meta = registry.get(slugs[0]) or {}
        fee_sched = first_meta.get("feeSchedule") or {}
        fee_rate = fee_sched.get("rate")
        tick = first_meta.get("orderPriceMinTickSize")
        tick_c = float(tick) * 100.0 if tick is not None else None

        spreads = []
        top_bid = []
        top_ask = []
        top_bid_usdc = []
        top_ask_usdc = []
        bid_d1, ask_d1 = [], []
        bid_d5, ask_d5 = [], []
        bid_levels, ask_levels = [], []
        mids_by_slug: dict[str, dict[int, float]] = {}
        half_spreads = []
        fee_cs = []
        phase_pairs = []
        zero_sided = 0

        for s in snaps:
            pf = (s["ts"] - s["window_start"]) / s["period_s"]
            phase_pairs.append(pf)
            if not any(tok.get("best_bid") is not None and tok.get("best_ask") is not None for tok in s["tokens"]):
                zero_sided += 1
            for tok in s["tokens"]:
                sp = tok.get("spread_c")
                if sp is not None and sp >= 0:
                    spreads.append(sp)
                if tok.get("best_bid") is not None and tok.get("best_ask") is not None:
                    half_spreads.append((tok["best_ask"] - tok["best_bid"]) * 50.0)
                if tok.get("top_bid_size") is not None:
                    top_bid.append(tok["top_bid_size"])
                    if tok.get("best_bid") is not None:
                        top_bid_usdc.append(tok["top_bid_size"] * tok["best_bid"])
                if tok.get("top_ask_size") is not None:
                    top_ask.append(tok["top_ask_size"])
                    if tok.get("best_ask") is not None:
                        top_ask_usdc.append(tok["top_ask_size"] * tok["best_ask"])
                if tok.get("bid_depth_1c") is not None:
                    bid_d1.append(tok["bid_depth_1c"])
                if tok.get("ask_depth_1c") is not None:
                    ask_d1.append(tok["ask_depth_1c"])
                if tok.get("bid_depth_5c") is not None:
                    bid_d5.append(tok["bid_depth_5c"])
                if tok.get("ask_depth_5c") is not None:
                    ask_d5.append(tok["ask_depth_5c"])
                if tok.get("bid_levels") is not None:
                    bid_levels.append(tok["bid_levels"])
                if tok.get("ask_levels") is not None:
                    ask_levels.append(tok["ask_levels"])
            mid = market_mid(s)
            if mid is not None:
                mids_by_slug.setdefault(s["slug"], {})[s["cycle"]] = mid
                if fee_rate is not None:
                    fee_cs.append(fee_rate * mid * (1.0 - mid) * 100.0)

        median_half_spread = med(half_spreads)
        # Mid-move stats per lag; cycles are 5s apart in this scan.
        median_interval = statistics.median(
            [b["ts"] - a["ts"] for a, b in zip(snaps, snaps[1:]) if b["cycle"] == a["cycle"] + 1] or [5.0]
        )
        moves = {}
        for lag_cycles, lag_label in ((1, "5s"), (3, "15s"), (6, "30s"), (12, "60s")):
            diffs = []
            for slug, cmap in mids_by_slug.items():
                for cyc, m0 in cmap.items():
                    m1 = cmap.get(cyc + lag_cycles)
                    if m1 is not None:
                        diffs.append((m1 - m0) * 100.0)
            abs_d = [abs(d) for d in diffs]
            moves[lag_label] = {
                "n": len(diffs),
                "mean_abs_c": mean(abs_d),
                "median_abs_c": med(abs_d),
                "p90_abs_c": pct(abs_d, 0.90),
                "rms_c": round(math.sqrt(sum(d * d for d in diffs) / len(diffs)), 4) if diffs else None,
                "mean_signed_c": mean(diffs),
                "pct_move_gt_half_spread": round(
                    100.0 * sum(1 for d in abs_d if median_half_spread and d > median_half_spread) / len(abs_d), 2
                )
                if abs_d and median_half_spread
                else None,
            }

        # Trades in scan period.
        rows = trades_by_key.get(key, [])
        shares = [float(r.get("size") or 0.0) for r in rows]
        usdc = [shares[i] * float(rows[i].get("price") or 0.0) for i in range(len(rows))]
        duration_min = max((scan_end - scan_start) / 60.0, 1e-9)
        buy_sh = sum(shares[i] for i in range(len(rows)) if str(rows[i].get("side")).upper() == "BUY")
        sell_sh = sum(shares[i] for i in range(len(rows)) if str(rows[i].get("side")).upper() == "SELL")
        wallets = {r.get("wallet") for r in rows if r.get("wallet")}
        prices = {round(float(r.get("price") or 0.0), 4) for r in rows}
        flow_per_min = sum(shares) / duration_min if rows else 0.0
        # Mirrored outcome books share the same liquidity; use one side of the book.
        top_queue_side = med(top_bid) or 0.0
        mid_values = [m for cmap in mids_by_slug.values() for m in cmap.values()]
        trade_stats = {
            "trades": len(rows),
            "trades_per_min": round(len(rows) / duration_min, 2),
            "shares": round(sum(shares), 2),
            "shares_per_min": round(flow_per_min, 2),
            "usdc": round(sum(usdc), 2),
            "usdc_per_min": round(sum(usdc) / duration_min, 2),
            "median_trade_shares": med(shares),
            "p90_trade_shares": pct(shares, 0.90),
            "buy_shares": round(buy_sh, 2),
            "sell_shares": round(sell_sh, 2),
            "buy_share_pct": round(100.0 * buy_sh / (buy_sh + sell_sh), 2) if (buy_sh + sell_sh) > 0 else None,
            "unique_wallets": len(wallets),
            "unique_prices": len(prices),
            "flow_per_min_over_top_queue_side": round(flow_per_min / top_queue_side, 4) if top_queue_side else None,
        }

        spread_share_at_tick = None
        if spreads and tick_c:
            spread_share_at_tick = round(100.0 * sum(1 for s in spreads if s <= tick_c + 0.0001) / len(spreads), 2)

        # Total spread revenue available to makers per minute (all makers combined):
        # taker shares/min * half-spread. Fee pool is the taker-fee counterpart.
        shares_per_min = sum(shares) / duration_min if rows else 0.0
        median_fee_c = med(fee_cs)
        maker_pool_per_min = (
            round(shares_per_min * median_half_spread / 100.0, 4)
            if median_half_spread is not None and shares_per_min
            else 0.0
        )
        taker_fee_pool_per_min = (
            round(shares_per_min * median_fee_c / 100.0, 4)
            if median_fee_c is not None and shares_per_min
            else 0.0
        )

        fee_rate_for_markout = float(fee_rate) if fee_rate is not None else None
        markouts = trade_markouts(per_key.get(key, []), rows, fee_rate_for_markout)

        win_info = []
        for slug in slugs:
            win = slug_windows.get(slug, {})
            ws = win.get("window_start")
            period = win.get("period")
            sub = [s for s in snaps if s["slug"] == slug]
            if sub and ws is not None and period:
                win_info.append(
                    {
                        "slug": slug,
                        "samples": len(sub),
                        "period_s": period,
                        "phase_start_pct": round(100.0 * (sub[0]["ts"] - ws) / period, 1),
                        "phase_end_pct": round(100.0 * (sub[-1]["ts"] - ws) / period, 1),
                    }
                )

        analysis["markets"][key] = {
            "fee_rate": fee_rate,
            "fee_type": first_meta.get("feeType"),
            "tick_size": tick,
            "min_order_size": first_meta.get("orderMinSize"),
            "clobRewards": first_meta.get("clobRewards"),
            "makerRebatesFeeShareBps": first_meta.get("makerRebatesFeeShareBps"),
            "rewardsMinSize": first_meta.get("rewardsMinSize"),
            "rewardsMaxSpread": first_meta.get("rewardsMaxSpread"),
            "windows": win_info,
            "snapshots": len(snaps),
            "zero_sided_snapshots": zero_sided,
            "phase_pct_range": [round(100.0 * min(phase_pairs), 1), round(100.0 * max(phase_pairs), 1)] if phase_pairs else None,
            "median_mid": med(mid_values),
            "fee_c_at_50pct": round(fee_rate * 0.25 * 100.0, 4) if fee_rate is not None else None,
            "spread_c": summarize(spreads),
            "spread_pct_at_tick": spread_share_at_tick,
            "spread_pct_le_1c": round(100.0 * sum(1 for s in spreads if s <= 1.0001) / len(spreads), 2) if spreads else None,
            "spread_pct_le_2c": round(100.0 * sum(1 for s in spreads if s <= 2.0001) / len(spreads), 2) if spreads else None,
            "spread_pct_gt_5c": round(100.0 * sum(1 for s in spreads if s > 5.0001) / len(spreads), 2) if spreads else None,
            "half_spread_c": median_half_spread,
            "fee_c_at_mid": summarize(fee_cs),
            "top_bid_size_sh": summarize(top_bid),
            "top_ask_size_sh": summarize(top_ask),
            "top_bid_usdc": summarize(top_bid_usdc),
            "top_ask_usdc": summarize(top_ask_usdc),
            "bid_depth_1c_sh": summarize(bid_d1),
            "ask_depth_1c_sh": summarize(ask_d1),
            "bid_depth_5c_sh": summarize(bid_d5),
            "ask_depth_5c_sh": summarize(ask_d5),
            "bid_levels": summarize(bid_levels),
            "ask_levels": summarize(ask_levels),
            "mid_moves": moves,
            "maker_pool_usd_per_min": maker_pool_per_min,
            "taker_fee_pool_usd_per_min": taker_fee_pool_per_min,
            "half_spread_over_fee": round(median_half_spread / median_fee_c, 3)
            if median_half_spread and median_fee_c
            else None,
            "sample_interval_s": round(median_interval, 3),
            "trades": trade_stats,
            "maker_markouts": markouts,
        }

    (RAW / "analysis.json").write_text(json.dumps(analysis, indent=2), encoding="utf-8")

    # Compact console table.
    print(f"scan {analysis['scan']}")
    hdr = f"{'market':8} {'fee':>4} {'tick':>5} {'spr.c':>6} {'p90spr':>6} {'%tick':>6} {'topB':>7} {'d1B':>7} {'d1A':>7} {'fee50':>5} {'|d5s|':>5} {'|d15|':>5} {'|d60|':>5} {'tr/min':>6} {'sh/min':>7} {'flow/q':>6}"
    print(hdr)
    for key in sorted(analysis["markets"]):
        m = analysis["markets"][key]
        print(
            f"{key:8} {str(m['fee_rate']):>4} {str(m['tick_size']):>5} "
            f"{(m['spread_c']['median'] if m['spread_c']['median'] is not None else -1):>6.2f} "
            f"{(m['spread_c']['p90'] if m['spread_c']['p90'] is not None else -1):>6.2f} "
            f"{(m['spread_pct_at_tick'] or 0):>6.1f} "
            f"{(m['top_bid_size_sh']['median'] or -1):>7.0f} "
            f"{(m['bid_depth_1c_sh']['median'] or -1):>7.0f} "
            f"{(m['ask_depth_1c_sh']['median'] or -1):>7.0f} "
            f"{(m['fee_c_at_50pct'] if m['fee_c_at_50pct'] is not None else -1):>5.2f} "
            f"{(m['mid_moves']['5s']['median_abs_c'] if m['mid_moves']['5s']['median_abs_c'] is not None else -1):>5.2f} "
            f"{(m['mid_moves']['15s']['median_abs_c'] if m['mid_moves']['15s']['median_abs_c'] is not None else -1):>5.2f} "
            f"{(m['mid_moves']['60s']['median_abs_c'] if m['mid_moves']['60s']['median_abs_c'] is not None else -1):>5.2f} "
            f"{(m['trades']['trades_per_min'] or 0):>6.1f} "
            f"{(m['trades']['shares_per_min'] or 0):>7.0f} "
            f"{(m['trades']['flow_per_min_over_top_queue_side'] or 0):>6.2f}"
        )
    print("\nMaker markout on matched printed trades (cents/share; maker zero fee; positive = maker profit):")
    print(f"{'market':8} {'match':>5} {'fee.c':>5} {'edge5':>6} {'mk5':>7} {'mk15':>7} {'mk30':>7} {'mk60':>7} {'usd15':>8} {'reb15':>7} {'reb3':>7}")
    for key in sorted(analysis["markets"]):
        m = analysis["markets"][key]
        mk = m["maker_markouts"]
        l = mk["lags"]
        print(
            f"{key:8} {mk['matched_trades']:>5} {(mk['fee_c_per_share_mean'] or 0):>5.2f} "
            f"{(l['5']['entry_edge_c_median'] or 0):>6.2f} "
            f"{(l['5']['markout_c_median'] or 0):>7.2f} "
            f"{(l['15']['markout_c_median'] or 0):>7.2f} "
            f"{(l['30']['markout_c_median'] or 0):>7.2f} "
            f"{(l['60']['markout_c_median'] or 0):>7.2f} "
            f"{(l['15']['total_usd'] or 0):>8.2f} "
            f"{(mk['maker_rebate_usd_at_15pct'] or 0):>7.2f} "
            f"{(mk['maker_rebate_usd_at_3pct'] or 0):>7.2f}"
        )
    print("wrote", RAW / "analysis.json")


if __name__ == "__main__":
    main()
