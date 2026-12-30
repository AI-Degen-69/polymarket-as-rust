"""Offline analyzer for read-only BTC 15m WebSocket captures from `poly-as feeds`.

Stdlib Python only. Reads JSONL telemetry written by:
    poly-as.exe feeds --discover --interval 15m --windows 4 --jsonl <path>

Computes:
1. Per-epoch and pooled L2 order-book geometry on a 1s uniform grid (phase-split).
2. Flow, clip sizes, price distribution, and gross spread pool ($/min).
3. Mid volatility (1s/5s/15s/30s/60s) vs half-spread and WS-precision maker markout
   (+1s/+5s/+15s/+30s/+60s and to settlement, 0% rebate primary).
4. FIFO queue-drain ratios per minute and intraday swing-pairing feasibility.
5. Exact `@mo-money` cross-check on the same captured `condition_id`s (optional).
6. Binance BTC spot regime metrics per epoch.

Usage:
    python docs/research/2026-12-29-btc-15m-ws-observation/analyze_15m_ws.py \
        --input logs/research/2026-12-29-btc-15m-ws-observation/btc-15m-4w.jsonl
"""

from __future__ import annotations

import argparse
import bisect
import collections
import datetime
import hashlib
import json
import math
import pathlib
import re
import statistics
import urllib.parse
import urllib.request
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
MO_MONEY = "0x32ed2e546b187ca15e2841edc82b22c713cf8ec3"
MICRO = 1_000_000.0
BIN_SCALE = 1e8
UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)", "Accept": "application/json"}
PHASES = [
    ("0-180s", 0, 180),
    ("180-720s", 180, 720),
    ("720-840s", 720, 840),
    ("840-900s", 840, 900),
]
PRICE_BANDS = [
    ("<0.25", 0.0, 0.25),
    ("0.25-0.45", 0.25, 0.45),
    ("0.45-0.55", 0.45, 0.55),
    ("0.55-0.75", 0.55, 0.75),
    (">0.75", 0.75, 1.01),
]


def pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    if len(s) == 1:
        return round(s[0], 4)
    pos = q * (len(s) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return round(s[lo], 4)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo), 4)


def stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "median": None, "mean": None, "p10": None, "p25": None, "p75": None, "p90": None, "min": None, "max": None}
    return {
        "n": len(vals),
        "median": round(statistics.median(vals), 4),
        "mean": round(statistics.mean(vals), 4),
        "p10": pct(vals, 0.10),
        "p25": pct(vals, 0.25),
        "p75": pct(vals, 0.75),
        "p90": pct(vals, 0.90),
        "min": round(min(vals), 4),
        "max": round(max(vals), 4),
    }


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def http_json(url: str, timeout: float = 20.0) -> Any:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_resolution(slug: str, condition_id: str) -> dict[str, Any]:
    """Fetch official outcome winner via Gamma events endpoint (fallback: Data API v2)."""
    try:
        ev = http_json(f"https://gamma-api.polymarket.com/events?slug={urllib.parse.quote(slug)}")
        if isinstance(ev, list) and ev:
            m = (ev[0].get("markets") or [{}])[0]
            outcomes = m.get("outcomes")
            prices = m.get("outcomePrices")
            if isinstance(outcomes, str):
                outcomes = json.loads(outcomes)
            if isinstance(prices, str):
                prices = json.loads(prices)
            winner = None
            if m.get("closed") and outcomes and prices and len(outcomes) == len(prices):
                for o, p in zip(outcomes, prices):
                    try:
                        if float(p) >= 0.99:
                            winner = str(o)
                    except (TypeError, ValueError):
                        pass
            return {
                "closed": bool(m.get("closed")),
                "winner": winner,
                "outcomes": outcomes,
                "outcome_prices": prices,
                "gamma_volume": m.get("volume"),
                "fee_rate": (m.get("feeSchedule") or {}).get("rate"),
                "source": "gamma",
            }
    except Exception as exc:  # noqa: BLE001
        return {"closed": False, "winner": None, "error": str(exc), "source": "gamma_err"}
    return {"closed": False, "winner": None, "source": "not_found"}


def fetch_mo_money_for_condition(condition_id: str, slug: str, winner: str | None) -> dict[str, Any]:
    """Query @mo-money activity + closed position on a single captured market."""
    out: dict[str, Any] = {"slug": slug, "condition_id": condition_id, "trades": 0, "merges": 0, "redeems": 0}
    try:
        acts: list[dict[str, Any]] = []
        cursor = None
        for _ in range(10):
            params = {"user": MO_MONEY, "condition": condition_id, "limit": 200}
            if cursor:
                params["cursor"] = cursor
            url = "https://data-api.polymarket.com/v2/activity?" + urllib.parse.urlencode(params)
            resp = http_json(url)
            batch = resp.get("data") or []
            acts.extend(batch)
            pg = resp.get("pagination") or {}
            if not pg.get("has_more") or not pg.get("next_cursor"):
                break
            cursor = pg["next_cursor"]

        trades = [a for a in acts if a.get("type") == "TRADE"]
        merges = [a for a in acts if a.get("type") == "MERGE"]
        redeems = [a for a in acts if a.get("type") == "REDEEM"]
        out["trades"] = len(trades)
        out["merges"] = len(merges)
        out["redeems"] = len(redeems)
        out["merge_usdc"] = round(sum(float(x.get("usdc_size") or 0) for x in merges), 4)
        out["redeem_usdc"] = round(sum(float(x.get("usdc_size") or 0) for x in redeems), 4)
        out["buys"] = sum(1 for x in trades if x.get("side") == "BUY")
        out["sells"] = sum(1 for x in trades if x.get("side") == "SELL")

        up_bs = sum(float(x["size"]) for x in trades if x.get("outcome") == "Up" and x.get("side") == "BUY")
        up_bu = sum(float(x["usdc_size"]) for x in trades if x.get("outcome") == "Up" and x.get("side") == "BUY")
        dn_bs = sum(float(x["size"]) for x in trades if x.get("outcome") == "Down" and x.get("side") == "BUY")
        dn_bu = sum(float(x["usdc_size"]) for x in trades if x.get("outcome") == "Down" and x.get("side") == "BUY")
        sell_u = sum(float(x["usdc_size"]) for x in trades if x.get("side") == "SELL")
        avg_up = (up_bu / up_bs) if up_bs > 0 else None
        avg_dn = (dn_bu / dn_bs) if dn_bs > 0 else None
        pair_sum = (avg_up + avg_dn) if (avg_up is not None and avg_dn is not None) else None
        net_cost = up_bu + dn_bu - sell_u
        out["up_buy_shares"] = round(up_bs, 3)
        out["up_avg_price"] = round(avg_up, 4) if avg_up is not None else None
        out["dn_buy_shares"] = round(dn_bs, 3)
        out["dn_avg_price"] = round(avg_dn, 4) if avg_dn is not None else None
        out["pair_sum"] = round(pair_sum, 4) if pair_sum is not None else None
        out["net_cost_usdc"] = round(net_cost, 2)
        if winner in ("Up", "Down") and trades:
            payout = up_bs if winner == "Up" else dn_bs
            out["implied_gross_pnl"] = round(payout - net_cost, 2)
        else:
            out["implied_gross_pnl"] = None

        # Also query exact realized PnL from closed positions if available
        url_pos = "https://data-api.polymarket.com/v2/positions?" + urllib.parse.urlencode(
            {"user": MO_MONEY, "condition": condition_id, "status": "CLOSED", "limit": 20}
        )
        pos_resp = http_json(url_pos)
        pos_rows = pos_resp.get("data") or []
        if pos_rows:
            out["closed_realized_pnl"] = round(sum(float(x.get("realized_pnl") or 0) for x in pos_rows), 2)
            out["closed_entry_fees"] = round(sum(float(x.get("entry_fees_usdc") or 0) for x in pos_rows), 4)
        else:
            out["closed_realized_pnl"] = None
            out["closed_entry_fees"] = None
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)
    return out


def parse_book_levels(levels: list[dict[str, Any]]) -> dict[int, int]:
    d: dict[int, int] = {}
    for row in levels or []:
        p = int(row["price"])
        s = int(row["size"])
        if p > 0 and s > 0:
            d[p] = s
    return d


def book_metrics(bids: dict[int, int], asks: dict[int, int]) -> dict[str, float | None]:
    bb_p = max(bids) if bids else None
    ba_p = min(asks) if asks else None
    if bb_p is None and ba_p is None:
        return {"bb": None, "ba": None, "mid": None, "spread_c": None, "top_bid": None, "top_ask": None, "bid_d1": None, "ask_d1": None, "bid_d2": None, "ask_d2": None}
    spread_c = ((ba_p - bb_p) / 10_000.0) if (bb_p is not None and ba_p is not None) else None
    mid = ((ba_p + bb_p) / 2_000_000.0) if (bb_p is not None and ba_p is not None) else None
    top_bid = (bids[bb_p] / MICRO) if bb_p is not None else None
    top_ask = (asks[ba_p] / MICRO) if ba_p is not None else None
    bid_d1 = (sum(s for p, s in bids.items() if p >= bb_p - 10_000) / MICRO) if bb_p is not None else None
    ask_d1 = (sum(s for p, s in asks.items() if p <= ba_p + 10_000) / MICRO) if ba_p is not None else None
    bid_d2 = (sum(s for p, s in bids.items() if p >= bb_p - 20_000) / MICRO) if bb_p is not None else None
    ask_d2 = (sum(s for p, s in asks.items() if p <= ba_p + 20_000) / MICRO) if ba_p is not None else None
    return {
        "bb": (bb_p / MICRO) if bb_p is not None else None,
        "ba": (ba_p / MICRO) if ba_p is not None else None,
        "mid": mid,
        "spread_c": spread_c,
        "top_bid": top_bid,
        "top_ask": top_ask,
        "bid_d1": bid_d1,
        "ask_d1": ask_d1,
        "bid_d2": bid_d2,
        "ask_d2": ask_d2,
    }


def phase_of(offset_s: float) -> str:
    for name, lo, hi in PHASES:
        if lo <= offset_s < hi:
            return name
    return "out"


def band_of(price: float) -> str:
    for name, lo, hi in PRICE_BANDS:
        if lo <= price < hi:
            return name
    return ">0.75"


def analyze_epoch(
    meta: dict[str, Any],
    grid_up: dict[int, dict[str, float | None]],
    grid_dn: dict[int, dict[str, float | None]],
    bbo_series_up: list[tuple[int, float | None, float | None]],
    bbo_series_dn: list[tuple[int, float | None, float | None]],
    trades_up: list[dict[str, Any]],
    trades_dn: list[dict[str, Any]],
    btc_ticks: list[tuple[int, float]],
    fee_rate: float,
    winner: str | None,
) -> dict[str, Any]:
    w0 = meta["window_start_s"]
    w0_ms = w0 * 1000
    w1_ms = (w0 + 900) * 1000

    # 1. Book geometry on 1s grid (Up canonical + Down cross-check)
    up_spreads = [g["spread_c"] for g in grid_up.values() if g["spread_c"] is not None]
    up_top_b = [g["top_bid"] for g in grid_up.values() if g["top_bid"] is not None]
    up_top_a = [g["top_ask"] for g in grid_up.values() if g["top_ask"] is not None]
    up_d1_b = [g["bid_d1"] for g in grid_up.values() if g["bid_d1"] is not None]
    up_d1_a = [g["ask_d1"] for g in grid_up.values() if g["ask_d1"] is not None]
    up_d2_b = [g["bid_d2"] for g in grid_up.values() if g["bid_d2"] is not None]
    up_d2_a = [g["ask_d2"] for g in grid_up.values() if g["ask_d2"] is not None]

    two_sided_n = len(up_spreads)
    pct_1c = round(100.0 * sum(1 for x in up_spreads if x <= 1.001) / two_sided_n, 2) if two_sided_n else None
    pct_ge2c = round(100.0 * sum(1 for x in up_spreads if x >= 1.999) / two_sided_n, 2) if two_sided_n else None
    pct_ge3c = round(100.0 * sum(1 for x in up_spreads if x >= 2.999) / two_sided_n, 2) if two_sided_n else None

    phase_geom: dict[str, Any] = {}
    for pname, lo, hi in PHASES:
        sp = [grid_up[t]["spread_c"] for t in range(lo, hi) if t in grid_up and grid_up[t]["spread_c"] is not None]
        tb = [grid_up[t]["top_bid"] for t in range(lo, hi) if t in grid_up and grid_up[t]["top_bid"] is not None]
        ta = [grid_up[t]["top_ask"] for t in range(lo, hi) if t in grid_up and grid_up[t]["top_ask"] is not None]
        d1 = [grid_up[t]["bid_d1"] for t in range(lo, hi) if t in grid_up and grid_up[t]["bid_d1"] is not None]
        phase_geom[pname] = {
            "two_sided_s": len(sp),
            "spread_c_med": pct(sp, 0.5),
            "spread_c_p90": pct(sp, 0.9),
            "pct_1c": round(100.0 * sum(1 for x in sp if x <= 1.001) / len(sp), 2) if sp else None,
            "top_bid_med": pct(tb, 0.5),
            "top_ask_med": pct(ta, 0.5),
            "bid_d1_med": pct(d1, 0.5),
        }

    # 2. Mid volatility on 1s grid
    mid_by_t = {t: grid_up[t]["mid"] for t in range(900) if t in grid_up and grid_up[t]["mid"] is not None}
    mid_moves: dict[str, Any] = {}
    for lag in (1, 5, 15, 30, 60):
        dm = [abs(mid_by_t[t + lag] - mid_by_t[t]) * 100.0 for t in range(900 - lag) if t in mid_by_t and (t + lag) in mid_by_t]
        mid_moves[f"{lag}s"] = stats(dm)

    # 3. Pair / swing-pairing feasibility on 1s grid
    ask_sums = []
    up_asks_all = []
    dn_asks_all = []
    for t in range(900):
        gu = grid_up.get(t)
        gd = grid_dn.get(t)
        if gu and gu["ba"] is not None:
            up_asks_all.append(gu["ba"])
        if gd and gd["ba"] is not None:
            dn_asks_all.append(gd["ba"])
        if gu and gd and gu["ba"] is not None and gd["ba"] is not None:
            ask_sums.append(gu["ba"] + gd["ba"])
    inst_lt_100 = sum(1 for x in ask_sums if x < 0.9999)
    swing_min_sum = (min(up_asks_all) + min(dn_asks_all)) if (up_asks_all and dn_asks_all) else None
    up_min_trade = min((tr["price"] for tr in trades_up), default=None)
    dn_min_trade = min((tr["price"] for tr in trades_dn), default=None)

    # 4. Trade flow + BBO alignment check + maker markout
    def mid_at_ms(series: list[tuple[int, float | None, float | None]], ts_ms: int, side_hint: str) -> tuple[float | None, float | None, float | None]:
        if not series:
            return None, None, None
        idx = bisect.bisect_right(series, (ts_ms, math.inf, math.inf)) - 1
        if idx < 0:
            return None, None, None
        t0, bb, ba = series[idx]
        if side_hint == "before" and ts_ms - t0 > 15_000:
            return None, None, None
        if bb is None or ba is None:
            return bb, ba, None
        return bb, ba, (bb + ba) / 2.0

    def mid_after_ms(series: list[tuple[int, float | None, float | None]], ts_ms: int, lag_ms: int) -> float | None:
        target = ts_ms + lag_ms
        if not series:
            return None
        idx = bisect.bisect_right(series, (target, math.inf, math.inf)) - 1
        if idx < 0:
            return None
        t0, bb, ba = series[idx]
        if target - t0 > 15_000 or bb is None or ba is None:
            return None
        return (bb + ba) / 2.0

    def eval_token_trades(trs: list[dict[str, Any]], series: list[tuple[int, float | None, float | None]], outcome: str) -> dict[str, Any]:
        align = collections.Counter()
        sizes = []
        notionals = []
        band_counts = collections.Counter()
        band_shares = collections.defaultdict(float)
        taker_fees_usd = 0.0
        markouts: dict[int, list[tuple[float, float]]] = {lag: [] for lag in (1, 5, 15, 30, 60)}
        markouts_phase: dict[str, dict[int, list[tuple[float, float]]]] = {p[0]: {15: [], 60: []} for p in PHASES}
        markouts_band: dict[str, dict[int, list[tuple[float, float]]]] = {b[0]: {15: [], 60: []} for b in PRICE_BANDS}
        settle_rows: list[tuple[float, float]] = []

        for tr in trs:
            ts = tr["ts_ms"]
            p = tr["price"]
            sz = tr["size"]
            side = tr["side"]
            sizes.append(sz)
            notionals.append(sz * p)
            bname = band_of(p)
            band_counts[bname] += 1
            band_shares[bname] += sz
            taker_fees_usd += sz * fee_rate * p * (1.0 - p)

            # Check BBO strictly before print (use ts - 1ms or last state)
            bb, ba, m0 = mid_at_ms(series, ts - 1, "before")
            if bb is not None and ba is not None:
                if side == "Buy":
                    if abs(p - ba) <= 0.0051:
                        align["Buy_at_or_near_ask_OK"] += 1
                    elif abs(p - bb) <= 0.0051:
                        align["Buy_at_bid_MISMATCH"] += 1
                    else:
                        align["Buy_other"] += 1
                elif side == "Sell":
                    if abs(p - bb) <= 0.0051:
                        align["Sell_at_or_near_bid_OK"] += 1
                    elif abs(p - ba) <= 0.0051:
                        align["Sell_at_ask_MISMATCH"] += 1
                    else:
                        align["Sell_other"] += 1

            # Maker markout (Sell => maker BOUGHT at p; Buy => maker SOLD at p)
            off_s = (ts - w0_ms) / 1000.0
            ph = phase_of(off_s)
            for lag in (1, 5, 15, 30, 60):
                if ts + lag * 1000 > w1_ms + 2500:
                    continue
                m1 = mid_after_ms(series, ts, lag * 1000)
                if m1 is None:
                    continue
                pnl_c = ((m1 - p) if side == "Sell" else (p - m1)) * 100.0
                markouts[lag].append((pnl_c, sz))
                if lag in (15, 60) and ph in markouts_phase:
                    markouts_phase[ph][lag].append((pnl_c, sz))
                if lag in (15, 60):
                    markouts_band[bname][lag].append((pnl_c, sz))

            if winner in ("Up", "Down"):
                settle_val = 1.0 if outcome == winner else 0.0
                pnl_c = ((settle_val - p) if side == "Sell" else (p - settle_val)) * 100.0
                settle_rows.append((pnl_c, sz))

        def summarize_mo(rows: list[tuple[float, float]]) -> dict[str, Any]:
            if not rows:
                return {"n": 0, "shares": 0.0, "med_c": None, "mean_c": None, "w_mean_c": None, "total_usd": 0.0, "win_pct": None}
            vals = [x[0] for x in rows]
            tot_sh = sum(x[1] for x in rows)
            tot_usd = sum(x[0] * x[1] / 100.0 for x in rows)
            return {
                "n": len(vals),
                "shares": round(tot_sh, 2),
                "med_c": round(statistics.median(vals), 4),
                "mean_c": round(statistics.mean(vals), 4),
                "w_mean_c": round(tot_usd / tot_sh * 100.0, 4) if tot_sh > 0 else None,
                "total_usd": round(tot_usd, 2),
                "win_pct": round(100.0 * sum(1 for v in vals if v > 0) / len(vals), 1),
            }

        med_sp = pct(up_spreads, 0.5) if outcome == "Up" else pct([g["spread_c"] for g in grid_dn.values() if g["spread_c"] is not None], 0.5)
        dur_min = 15.0
        tot_sh = sum(sizes)
        tot_u = sum(notionals)
        gross_pool_per_min = ((tot_sh / dur_min) * (med_sp / 200.0)) if med_sp is not None else None
        return {
            "trades": len(trs),
            "trades_per_min": round(len(trs) / dur_min, 2),
            "shares": round(tot_sh, 2),
            "shares_per_min": round(tot_sh / dur_min, 2),
            "usdc": round(tot_u, 2),
            "usdc_per_min": round(tot_u / dur_min, 2),
            "clip_sh_med": pct(sizes, 0.5),
            "clip_sh_p90": pct(sizes, 0.9),
            "gross_spread_pool_per_min": round(gross_pool_per_min, 2) if gross_pool_per_min is not None else None,
            "bbo_alignment": dict(align),
            "band_counts": dict(band_counts),
            "band_shares": {k: round(v, 2) for k, v in band_shares.items()},
            "taker_fees_usd": round(taker_fees_usd, 2),
            "rebate_memo_3pct_usd": round(taker_fees_usd * 0.03, 2),
            "rebate_memo_15pct_usd": round(taker_fees_usd * 0.15, 2),
            "markouts": {f"{k}s": summarize_mo(v) for k, v in markouts.items()},
            "markout_settle": summarize_mo(settle_rows),
            "markouts_by_phase": {ph: {f"{k}s": summarize_mo(v) for k, v in d.items()} for ph, d in markouts_phase.items()},
            "markouts_by_band": {bd: {f"{k}s": summarize_mo(v) for k, v in d.items()} for bd, d in markouts_band.items()},
        }

    up_flow = eval_token_trades(trades_up, bbo_series_up, "Up")
    dn_flow = eval_token_trades(trades_dn, bbo_series_dn, "Down")

    # 5. FIFO queue-drain ratio per 1-minute bucket (Up bid = Sell hits Up; Down bid = Sell hits Down)
    def queue_drain(trs: list[dict[str, Any]], grid: dict[int, dict[str, float | None]]) -> dict[str, Any]:
        ratios = []
        drains = []
        queues = []
        for m in range(15):
            lo, hi = m * 60, (m + 1) * 60
            q_vals = [grid[t]["top_bid"] for t in range(lo, hi) if t in grid and grid[t]["top_bid"] is not None]
            if not q_vals:
                continue
            med_q = statistics.median(q_vals)
            # Taker SELL hits bid (passive buyer filled)
            vol = sum(tr["size"] for tr in trs if tr["side"] == "Sell" and lo <= (tr["ts_ms"] - w0_ms) / 1000.0 < hi)
            drains.append(vol)
            queues.append(med_q)
            if med_q > 0:
                ratios.append(vol / med_q)
        return {
            "minutes": len(ratios),
            "sell_vol_per_min_med": pct(drains, 0.5),
            "top_bid_q_med": pct(queues, 0.5),
            "drain_ratio_med": pct(ratios, 0.5),
            "drain_ratio_p90": pct(ratios, 0.9),
            "pct_min_ge_1x": round(100.0 * sum(1 for r in ratios if r >= 1.0) / len(ratios), 1) if ratios else None,
        }

    qdrain_up = queue_drain(trades_up, grid_up)
    qdrain_dn = queue_drain(trades_dn, grid_dn)

    # 6. Binance spot regime context
    btc_in = [(t, p) for t, p in btc_ticks if w0_ms <= t < w1_ms]
    btc_ctx: dict[str, Any] = {"ticks": len(btc_in)}
    if btc_in:
        prices = [p for _, p in btc_in]
        p0, p1 = prices[0], prices[-1]
        hi_p, lo_p = max(prices), min(prices)
        rng_bps = (hi_p - lo_p) / p0 * 10_000.0
        ret_bps = (p1 - p0) / p0 * 10_000.0
        btc_ctx.update({
            "open": round(p0, 2),
            "close": round(p1, 2),
            "return_bps": round(ret_bps, 2),
            "range_bps": round(rng_bps, 2),
            "whipsaw_bps": round(rng_bps - abs(ret_bps), 2),
        })
        # 1s Binance grid for realized 5s/15s/60s range
        bsec = {}
        for t, p in btc_in:
            bsec[(t - w0_ms) // 1000] = p
        for lag in (5, 15, 60):
            mv = [abs(bsec[t + lag] - bsec[t]) / bsec[t] * 10_000.0 for t in range(900 - lag) if t in bsec and (t + lag) in bsec]
            btc_ctx[f"move_{lag}s_bps_med"] = pct(mv, 0.5)

    return {
        "slug": meta["slug"],
        "condition_id": meta["condition_id"],
        "window_start_utc": datetime.datetime.fromtimestamp(w0, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        "winner": winner,
        "up_geometry": {
            "two_sided_s": two_sided_n,
            "spread_c": stats(up_spreads),
            "pct_1c": pct_1c,
            "pct_ge2c": pct_ge2c,
            "pct_ge3c": pct_ge3c,
            "top_bid_sh": stats(up_top_b),
            "top_ask_sh": stats(up_top_a),
            "bid_depth_1c": stats(up_d1_b),
            "ask_depth_1c": stats(up_d1_a),
            "bid_depth_2c": stats(up_d2_b),
            "ask_depth_2c": stats(up_d2_a),
            "by_phase": phase_geom,
        },
        "up_mid_abs_move_c": mid_moves,
        "pair_swing": {
            "ask_sum_n": len(ask_sums),
            "ask_sum_min": round(min(ask_sums), 4) if ask_sums else None,
            "ask_sum_med": pct(ask_sums, 0.5),
            "pct_ask_sum_lt_100": round(100.0 * inst_lt_100 / len(ask_sums), 3) if ask_sums else None,
            "swing_min_ask_sum": round(swing_min_sum, 4) if swing_min_sum is not None else None,
            "up_min_ask": round(min(up_asks_all), 4) if up_asks_all else None,
            "dn_min_ask": round(min(dn_asks_all), 4) if dn_asks_all else None,
            "up_min_trade": round(up_min_trade, 4) if up_min_trade is not None else None,
            "dn_min_trade": round(dn_min_trade, 4) if dn_min_trade is not None else None,
            "both_traded_le_045": bool(up_min_trade is not None and dn_min_trade is not None and up_min_trade <= 0.45 and dn_min_trade <= 0.45),
            "both_traded_le_040": bool(up_min_trade is not None and dn_min_trade is not None and up_min_trade <= 0.40 and dn_min_trade <= 0.40),
        },
        "flow_up": up_flow,
        "flow_dn": dn_flow,
        "queue_drain_up_bid": qdrain_up,
        "queue_drain_dn_bid": qdrain_dn,
        "binance": btc_ctx,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Path to poly-as feeds JSONL capture")
    parser.add_argument("--out", default=str(HERE / "analysis.json"), help="Output JSON path")
    parser.add_argument("--no-mo-money", action="store_true", help="Skip @mo-money API cross-check")
    parser.add_argument("--no-resolutions", action="store_true", help="Skip Gamma resolution lookup")
    parser.add_argument("--dry-run", action="store_true", help="Print summary without writing --out")
    args = parser.parse_args()

    inp = pathlib.Path(args.input)
    if not inp.exists():
        raise FileNotFoundError(inp)

    markets: list[dict[str, Any]] = []
    # Per market index state
    books: list[dict[str, tuple[dict[int, int], dict[int, int]]]] = []
    grid_up: list[dict[int, dict[str, float | None]]] = []
    grid_dn: list[dict[int, dict[str, float | None]]] = []
    bbo_up: list[list[tuple[int, float | None, float | None]]] = []
    bbo_dn: list[list[tuple[int, float | None, float | None]]] = []
    cur_bbo: list[dict[str, tuple[int | None, int | None]]] = []
    trades_up: list[list[dict[str, Any]]] = []
    trades_dn: list[list[dict[str, Any]]] = []
    btc_ticks: list[tuple[int, float]] = []
    event_counts: collections.Counter[str] = collections.Counter()
    health_events: list[dict[str, Any]] = []
    feeds_summary: dict[str, Any] | None = None
    clock_sync: dict[str, Any] | None = None

    last_book_sec: dict[tuple[int, str], int] = {}

    def record_grid(idx: int, outcome: str, sec: int) -> None:
        if sec < 0 or sec >= 900:
            return
        b, a = books[idx][outcome]
        bm = book_metrics(b, a)
        # Overlay latest BBA if more recent / present
        tgt = grid_up[idx] if outcome == "Up" else grid_dn[idx]
        tgt[sec] = bm

    with inp.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            ev = row.get("event")
            event_counts[ev or "unknown"] += 1
            ts_ms = int(row.get("ts_unix_ms") or 0)
            pl = row.get("payload") or {}

            if ev == "market_discovered":
                slug = pl.get("slug", "")
                m = re.search(r"-(\d{10})$", slug)
                ws = int(m.group(1)) if m else (ts_ms // 900_000) * 900
                markets.append({
                    "slug": slug,
                    "condition_id": pl.get("condition_id", ""),
                    "window_start_s": ws,
                    "fee_rate": (pl.get("fee_schedule") or {}).get("rate") or 0.05,
                    "discovered_ms": ts_ms,
                })
                books.append({"Up": ({}, {}), "Down": ({}, {})})
                grid_up.append({})
                grid_dn.append({})
                bbo_up.append([])
                bbo_dn.append([])
                cur_bbo.append({"Up": (None, None), "Down": (None, None)})
                trades_up.append([])
                trades_dn.append([])
            elif ev == "clock_sync":
                clock_sync = pl
            elif ev == "feed_health":
                health_events.append({"ts_unix_ms": ts_ms, "payload": pl})
            elif ev == "feeds_summary":
                feeds_summary = pl
            elif ev == "binance_tick":
                bt = pl.get("BookTicker")
                if bt and bt.get("bid_e8") and bt.get("ask_e8"):
                    mid_btc = (int(bt["bid_e8"]) + int(bt["ask_e8"])) / (2.0 * BIN_SCALE)
                    btc_ticks.append((ts_ms, mid_btc))
            elif markets:
                idx = len(markets) - 1
                w0_ms = markets[idx]["window_start_s"] * 1000
                sec = (ts_ms - w0_ms) // 1000

                if ev == "poly_book" and "BookSnapshot" in pl:
                    bs = pl["BookSnapshot"]
                    outcome = bs.get("outcome")
                    bk = bs.get("book") or {}
                    if outcome in ("Up", "Down"):
                        bids = parse_book_levels(bk.get("bids") or [])
                        asks = parse_book_levels(bk.get("asks") or [])
                        books[idx][outcome] = (bids, asks)
                        bb_p = max(bids) if bids else None
                        ba_p = min(asks) if asks else None
                        cur_bbo[idx][outcome] = (bb_p, ba_p)
                        arr = bbo_up[idx] if outcome == "Up" else bbo_dn[idx]
                        arr.append((ts_ms, bb_p / MICRO if bb_p else None, ba_p / MICRO if ba_p else None))
                        record_grid(idx, outcome, sec)
                        last_book_sec[(idx, outcome)] = sec

                elif ev == "poly_price_change" and "PriceChange" in pl:
                    pc = pl["PriceChange"]
                    outcome = pc.get("outcome")
                    if outcome in ("Up", "Down"):
                        bids, asks = books[idx][outcome]
                        p = int(pc["price"])
                        s = int(pc["size"])
                        tgt_side = bids if pc.get("side") == "Buy" else asks
                        if s <= 0:
                            tgt_side.pop(p, None)
                        else:
                            tgt_side[p] = s
                        bb_p = pc.get("best_bid")
                        ba_p = pc.get("best_ask")
                        if bb_p is not None and ba_p is not None:
                            cur_bbo[idx][outcome] = (int(bb_p), int(ba_p))
                            arr = bbo_up[idx] if outcome == "Up" else bbo_dn[idx]
                            arr.append((ts_ms, int(bb_p) / MICRO, int(ba_p) / MICRO))
                        if last_book_sec.get((idx, outcome)) != sec:
                            record_grid(idx, outcome, sec)
                            last_book_sec[(idx, outcome)] = sec

                elif ev == "poly_bba" and "BestBidAsk" in pl:
                    bba = pl["BestBidAsk"]
                    outcome = bba.get("outcome")
                    if outcome in ("Up", "Down"):
                        bb_p = bba.get("best_bid")
                        ba_p = bba.get("best_ask")
                        cur_bbo[idx][outcome] = (int(bb_p) if bb_p else None, int(ba_p) if ba_p else None)
                        arr = bbo_up[idx] if outcome == "Up" else bbo_dn[idx]
                        arr.append((ts_ms, int(bb_p) / MICRO if bb_p else None, int(ba_p) / MICRO if ba_p else None))

                elif ev == "poly_trade" and "LastTrade" in pl:
                    lt = pl["LastTrade"]
                    outcome = lt.get("outcome")
                    if outcome in ("Up", "Down"):
                        rec = {
                            "ts_ms": ts_ms,
                            "exch_ts_ms": int(lt.get("exch_ts_ms") or ts_ms),
                            "side": lt.get("side"),
                            "price": int(lt["price"]) / MICRO,
                            "size": int(lt["size"]) / MICRO,
                        }
                        if outcome == "Up":
                            trades_up[idx].append(rec)
                        else:
                            trades_dn[idx].append(rec)

    # Forward-fill missing 1s grid points within each epoch from last seen snapshot
    for idx in range(len(markets)):
        for gd in (grid_up[idx], grid_dn[idx]):
            last_val = None
            for t in range(900):
                if t in gd:
                    last_val = gd[t]
                elif last_val is not None:
                    gd[t] = last_val

    # Query Gamma resolutions & @mo-money cross-check
    resolutions = []
    mo_checks = []
    for m in markets:
        if args.no_resolutions:
            res = {"closed": False, "winner": None, "source": "skipped"}
        else:
            res = fetch_resolution(m["slug"], m["condition_id"])
        resolutions.append(res)
        if args.no_mo_money:
            mo_checks.append({"slug": m["slug"], "skipped": True})
        else:
            mo_checks.append(fetch_mo_money_for_condition(m["condition_id"], m["slug"], res.get("winner")))

    # Analyze each epoch
    epoch_results = []
    for idx, m in enumerate(markets):
        fee_r = float(resolutions[idx].get("fee_rate") or m.get("fee_rate") or 0.05)
        if fee_r > 1.0:
            fee_r = 0.05
        er = analyze_epoch(
            m,
            grid_up[idx],
            grid_dn[idx],
            bbo_up[idx],
            bbo_dn[idx],
            trades_up[idx],
            trades_dn[idx],
            btc_ticks,
            fee_r,
            resolutions[idx].get("winner"),
        )
        er["resolution"] = resolutions[idx]
        er["mo_money"] = mo_checks[idx]
        epoch_results.append(er)

    # Pooled summary across epochs
    pooled_up_trades = sum(e["flow_up"]["trades"] for e in epoch_results)
    pooled_dn_trades = sum(e["flow_dn"]["trades"] for e in epoch_results)
    pooled_up_fees = sum(e["flow_up"]["taker_fees_usd"] for e in epoch_results)
    pooled_up_shares = sum(e["flow_up"]["shares"] for e in epoch_results)
    pooled_up_usdc = sum(e["flow_up"]["usdc"] for e in epoch_results)

    def pool_markout(flow_key: str, lag_key: str) -> dict[str, Any]:
        tot_n = sum(e[flow_key]["markouts"][lag_key]["n"] for e in epoch_results)
        tot_sh = sum(e[flow_key]["markouts"][lag_key]["shares"] for e in epoch_results)
        tot_usd = sum(e[flow_key]["markouts"][lag_key]["total_usd"] for e in epoch_results)
        return {
            "n": tot_n,
            "shares": round(tot_sh, 2),
            "w_mean_c": round(tot_usd / tot_sh * 100.0, 4) if tot_sh > 0 else None,
            "total_usd": round(tot_usd, 2),
        }

    pooled_settle_usd = sum(e["flow_up"]["markout_settle"]["total_usd"] for e in epoch_results)
    pooled_settle_sh = sum(e["flow_up"]["markout_settle"]["shares"] for e in epoch_results)

    result = {
        "capture_file": str(inp).replace("\\", "/"),
        "capture_size_bytes": inp.stat().st_size,
        "capture_sha256": sha256_file(inp),
        "event_counts": dict(event_counts),
        "clock_sync": clock_sync,
        "health_events_count": len(health_events),
        "disconnect_events": [h for h in health_events if "Disconnect" in str(h["payload"]) or "Stale" in str(h["payload"])],
        "feeds_summary": feeds_summary,
        "epochs_count": len(epoch_results),
        "pooled_up_canonical": {
            "trades": pooled_up_trades,
            "dn_trades_ref": pooled_dn_trades,
            "shares": round(pooled_up_shares, 2),
            "usdc": round(pooled_up_usdc, 2),
            "taker_fees_usd": round(pooled_up_fees, 2),
            "rebate_memo_3pct_usd": round(pooled_up_fees * 0.03, 2),
            "rebate_memo_15pct_usd": round(pooled_up_fees * 0.15, 2),
            "markout_1s": pool_markout("flow_up", "1s"),
            "markout_5s": pool_markout("flow_up", "5s"),
            "markout_15s": pool_markout("flow_up", "15s"),
            "markout_30s": pool_markout("flow_up", "30s"),
            "markout_60s": pool_markout("flow_up", "60s"),
            "markout_settle": {
                "shares": round(pooled_settle_sh, 2),
                "w_mean_c": round(pooled_settle_usd / pooled_settle_sh * 100.0, 4) if pooled_settle_sh > 0 else None,
                "total_usd": round(pooled_settle_usd, 2),
            },
            "spread_c_med_per_epoch": [e["up_geometry"]["spread_c"]["median"] for e in epoch_results],
            "pct_1c_per_epoch": [e["up_geometry"]["pct_1c"] for e in epoch_results],
            "top_bid_med_per_epoch": [e["up_geometry"]["top_bid_sh"]["median"] for e in epoch_results],
            "drain_ratio_med_per_epoch": [e["queue_drain_up_bid"]["drain_ratio_med"] for e in epoch_results],
            "both_traded_le_045_epochs": sum(1 for e in epoch_results if e["pair_swing"]["both_traded_le_045"]),
            "both_traded_le_040_epochs": sum(1 for e in epoch_results if e["pair_swing"]["both_traded_le_040"]),
        },
        "epochs": epoch_results,
    }

    print(f"=== BTC 15m WS ANALYSIS: {len(epoch_results)} epochs | {inp.stat().st_size:,} bytes | sha256={result['capture_sha256'][:16]}... ===")
    for e in epoch_results:
        g = e["up_geometry"]
        fu = e["flow_up"]
        mo15 = fu["markouts"]["15s"]
        ps = e["pair_swing"]
        mo = e["mo_money"]
        print(
            f"  {e['slug']} | sp_med={g['spread_c']['median']}c ({g['pct_1c']}% @1c) | topB={g['top_bid_sh']['median']}sh | "
            f"tr={fu['trades']} ({fu['trades_per_min']}/m) | MO15s={mo15['w_mean_c']}c/sh (${mo15['total_usd']:+.2f}) | "
            f"swing={ps['swing_min_ask_sum']} | win={e['winner']} | mo$={mo.get('closed_realized_pnl', mo.get('implied_gross_pnl'))}"
        )
    pu = result["pooled_up_canonical"]
    print(f"POOLED UP: trades={pu['trades']} fees=${pu['taker_fees_usd']} | MO5s={pu['markout_5s']['w_mean_c']}c MO15s={pu['markout_15s']['w_mean_c']}c MO60s={pu['markout_60s']['w_mean_c']}c Settle={pu['markout_settle']['w_mean_c']}c")

    if not args.dry_run:
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"WROTE {out_path}")


if __name__ == "__main__":
    main()
