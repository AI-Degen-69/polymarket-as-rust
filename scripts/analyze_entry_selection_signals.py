#!/usr/bin/env python3
"""Read-only entry-selection and adverse-trend signal investigation.

Reconstructs every exposure episode across the 21 Development/IS captures
(241 windows, 351 fills) at both Decision Point A (quote submission) and
Decision Point B (latest causal cancel tick >= 40ms before fill), extracts
strictly trailing features (BTC velocity/vol/acceleration, Polymarket momentum,
spot-vs-Poly divergence, L2 book imbalance/depth, signed trade flow, context),
and evaluates univariate separation, false-positive costs, and capture consistency.

Strictly enforces dev_dataset_guard before opening any file or spawning workers.
"""

from __future__ import annotations

import argparse
import bisect
import concurrent.futures
import json
import math
import statistics
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

import data_guard as dev_dataset_guard

SWEEP_SUBDIR = Path("logs") / "sweeps" / "26-11_07-55-07Z_1runs_21caps-241w"
CAPTURES_SUBDIR = Path("logs") / "captures"
DEFAULT_SWEEP_DIR = dev_dataset_guard.resolve_logs_path(str(SWEEP_SUBDIR), anchor_file=__file__)
DEFAULT_CAPTURES_DIR = dev_dataset_guard.resolve_logs_path(str(CAPTURES_SUBDIR), anchor_file=__file__)

MICRO_SCALE = 1_000_000
ONE_SHARE_MICRO = 1_000_000
MIN_ORDER_SHARES_MICRO = 5 * ONE_SHARE_MICRO
WIRE_LATENCY_MS = 40
SECONDS_PER_YEAR = 31_536_000.0
DEFAULT_SIGMA_BINANCE = 0.60
SPOT_VOL_EWMA_ALPHA = 0.10
MIN_VOL_SAMPLE_MS = 1_000

TARGET_SLUGS_ELIGIBLE = {238, 15, 86, 227}
CONTROL_WINDOWS = {29, 33, 66, 81, 176}


def norm_cdf(x: float) -> float:
    """Standard normal CDF matching math-engine::station2_twap::norm_cdf."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def binary_spot_prob(spot_usd: float, strike_usd: float, sigma: float, tau_secs: float) -> float:
    """Black-Scholes binary risk-neutral probability Phi(d2), exact match to Rust Station 2."""
    tau_yr = tau_secs / SECONDS_PER_YEAR
    vol_sqrt_t = sigma * math.sqrt(max(0.0, tau_yr))
    if tau_secs <= 0.0 or vol_sqrt_t < 1e-12:
        return 1.0 if spot_usd >= strike_usd else 0.0
    d2 = (math.log(spot_usd / strike_usd) - 0.5 * sigma * sigma * tau_yr) / vol_sqrt_t
    return norm_cdf(d2)


def _book_metrics(bids: dict[int, int], asks: dict[int, int]) -> dict[str, Any]:
    """Extract BBO, mid, spread, top-1/top-5 depth, and imbalance from an L2 book."""
    best_bid = max(bids) if bids else None
    best_ask = min(asks) if asks else None
    bid1_sz = bids[best_bid] if best_bid is not None else 0
    ask1_sz = asks[best_ask] if best_ask is not None else 0

    top5_bids = sum(sz for _, sz in sorted(bids.items(), key=lambda kv: -kv[0])[:5])
    top5_asks = sum(sz for _, sz in sorted(asks.items(), key=lambda kv: kv[0])[:5])
    tot_bids = sum(bids.values())
    tot_asks = sum(asks.values())

    mid_usd: float | None = None
    spread_usd: float | None = None
    if best_bid is not None and best_ask is not None and best_bid < best_ask:
        mid_usd = (best_bid + best_ask) / (2.0 * MICRO_SCALE)
        spread_usd = (best_ask - best_bid) / MICRO_SCALE

    imb1 = (
        (bid1_sz - ask1_sz) / (bid1_sz + ask1_sz)
        if (bid1_sz + ask1_sz) > 0
        else None
    )
    imb5 = (
        (top5_bids - top5_asks) / (top5_bids + top5_asks)
        if (top5_bids + top5_asks) > 0
        else None
    )
    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "bid1_sz": bid1_sz,
        "ask1_sz": ask1_sz,
        "top5_bids": top5_bids,
        "top5_asks": top5_asks,
        "tot_bids": tot_bids,
        "tot_asks": tot_asks,
        "mid_usd": mid_usd,
        "spread_usd": spread_usd,
        "imb1": imb1,
        "imb5": imb5,
    }


def _find_submit_and_cancel_eval(
    order_actions: list[dict[str, Any]],
    outcome: str,
    fill_price_micro: int,
    fill_ts_ms: int,
) -> tuple[int, str, bool, int]:
    """Find Decision Point A (submit_ts_ms) and Decision Point B (cancel_eval_ts_ms).

    Decision Point A: latest SubmitNew or CancelAndReplace on `outcome` at `fill_price_micro`
    with `ts_ms <= fill_ts_ms - WIRE_LATENCY_MS`.
    Decision Point B: latest 10 Hz eval tick `ts_ms <= fill_ts_ms - WIRE_LATENCY_MS`.
    """
    cutoff = fill_ts_ms - WIRE_LATENCY_MS
    submit_ts: int | None = None
    submit_kind = "unknown"
    cancel_in_flight = False

    # Scan backwards for latest eval tick <= cutoff and latest matching placement <= cutoff
    eval_ts_list = [oa["ts_ms"] for oa in order_actions if oa["ts_ms"] <= cutoff]
    cancel_eval_ts = eval_ts_list[-1] if eval_ts_list else cutoff

    for idx in range(len(order_actions) - 1, -1, -1):
        oa = order_actions[idx]
        if oa["outcome"] != outcome:
            continue
        ts = oa["ts_ms"]
        if ts > cutoff:
            continue
        kind = oa["kind"]
        if kind in ("SubmitNew", "CancelAndReplace") and oa["price"] == fill_price_micro:
            submit_ts = ts
            submit_kind = kind
            # Check if a Cancel occurred after submit_ts and <= fill_ts_ms
            for j in range(idx + 1, len(order_actions)):
                oa2 = order_actions[j]
                if oa2["outcome"] == outcome and oa2["ts_ms"] <= fill_ts_ms and oa2["kind"] == "Cancel":
                    cancel_in_flight = True
                    break
            break

    if submit_ts is None:
        # Fallback: any SubmitNew/CancelAndReplace <= cutoff on that outcome
        for idx in range(len(order_actions) - 1, -1, -1):
            oa = order_actions[idx]
            if oa["outcome"] == outcome and oa["ts_ms"] <= cutoff and oa["kind"] in ("SubmitNew", "CancelAndReplace"):
                submit_ts = oa["ts_ms"]
                submit_kind = f"{oa['kind']}_fallback_px"
                break

    if submit_ts is None:
        submit_ts = cancel_eval_ts
        submit_kind = "eval_fallback"

    return submit_ts, submit_kind, cancel_in_flight, cancel_eval_ts


def _reconstruct_window_episodes(
    win_meta: dict[str, Any],
    events: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Reconstruct exact inventory episodes and fill records for one replay window."""
    q_up = q_dn = cb_up = cb_dn = 0
    active_ep: dict[str, Any] | None = None
    episodes: list[dict[str, Any]] = []
    all_fills: list[dict[str, Any]] = []

    order_actions: list[dict[str, Any]] = []
    defensive_cancel_ts: list[tuple[int, str]] = []

    # First pass within window to gather order_actions and index merges by (ts_unix_ms, mono_ns)
    merges_by_key: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for o in events:
        ev = o["event"]
        p = o.get("payload", {})
        if ev == "merge":
            merges_by_key[(int(o["ts_unix_ms"]), int(o["mono_ns"]))].append(p)
        elif ev == "order_action":
            ts = int(o["ts_unix_ms"])
            out = p.get("outcome")
            act = p.get("action")
            kind = "Hold"
            price = None
            reason = None
            if isinstance(act, dict):
                if "SubmitNew" in act:
                    kind = "SubmitNew"
                    price = int(act["SubmitNew"]["price"])
                elif "CancelAndReplace" in act:
                    kind = "CancelAndReplace"
                    price = int(act["CancelAndReplace"]["new_price"])
                    reason = act["CancelAndReplace"].get("reason")
                elif "Cancel" in act:
                    kind = "Cancel"
                    reason = act["Cancel"].get("reason")
                    if reason == "DefensiveCancel":
                        defensive_cancel_ts.append((ts, out))
            order_actions.append(
                {
                    "ts_ms": ts,
                    "outcome": out,
                    "kind": kind,
                    "price": price,
                    "reason": reason,
                    "tau_secs": int(p.get("tau_secs", -1)),
                }
            )

    used_merge_keys: set[tuple[int, int]] = set()
    ep_counter = 0

    for o in events:
        if o["event"] != "fill":
            continue
        p = o["payload"]
        key = (int(o["ts_unix_ms"]), int(o["mono_ns"]))
        fts = int(p["fill_ts_ms"])
        out = p["outcome"]
        px = int(p["price_micro"])
        sh = int(p["filled_shares_micro"])
        cost = (sh * px) // MICRO_SCALE

        inv_before = q_up - q_dn
        q_before_up, q_before_dn = q_up, q_dn
        cb_before_up, cb_before_dn = cb_up, cb_dn

        if out == "Up":
            q_up += sh
            cb_up += cost
        else:
            q_dn += sh
            cb_dn += cost

        matched_merges = merges_by_key.get(key, [])
        if matched_merges:
            used_merge_keys.add(key)
        fill_mg = 0
        fill_pairs = 0
        for m in matched_merges:
            pairs = int(m["merged_pairs_micro"])
            gain = int(m["realized_gain_micro"])
            fill_pairs += pairs
            fill_mg += gain
            if q_up > 0 and q_dn > 0:
                cu = (pairs * cb_up) // q_up
                cd = (pairs * cb_dn) // q_dn
                q_up = max(0, q_up - pairs)
                q_dn = max(0, q_dn - pairs)
                cb_up = 0 if q_up == 0 else max(0, cb_up - cu)
                cb_dn = 0 if q_dn == 0 else max(0, cb_dn - cd)

        inv_after = q_up - q_dn
        submit_ts, submit_kind, cancel_in_flight, cancel_eval_ts = _find_submit_and_cancel_eval(
            order_actions, out, px, fts
        )

        # Determine fill role
        if inv_before == 0 and inv_after != 0:
            fill_role = "open_fresh"
        elif (inv_before > 0 and inv_after < 0) or (inv_before < 0 and inv_after > 0):
            fill_role = "flip_across_zero"
        elif (inv_before > 0 and out == "Up") or (inv_before < 0 and out == "Down"):
            fill_role = "accumulate"
        else:
            fill_role = "reduce"

        all_fills.append(
            {
                "win_idx": win_meta["win_idx"],
                "cap_idx": win_meta["cap_idx"],
                "stem": win_meta["stem"],
                "slug": win_meta["slug"],
                "fill_ts_ms": fts,
                "submit_ts_ms": submit_ts,
                "cancel_eval_ts_ms": cancel_eval_ts,
                "submit_kind": submit_kind,
                "cancel_in_flight": cancel_in_flight,
                "outcome": out,
                "px_micro": px,
                "sh_micro": sh,
                "inv_before_micro": inv_before,
                "inv_after_micro": inv_after,
                "fill_role": fill_role,
                "merge_gain_micro": fill_mg,
                "pairs_merged_micro": fill_pairs,
            }
        )

        def _start_episode(kind: str, side: str, open_q: int, open_cb: int, start_inv_before: int) -> dict[str, Any]:
            nonlocal ep_counter
            ep_counter += 1
            return {
                "cap_idx": win_meta["cap_idx"],
                "stem": win_meta["stem"],
                "day": win_meta["day"],
                "win_idx": win_meta["win_idx"],
                "slug": win_meta["slug"],
                "start_ms": win_meta["start_ms"],
                "expiry_ms": win_meta["expiry_ms"],
                "complete": win_meta["complete"],
                "winner": win_meta["winner"],
                "episode_id": f"w{win_meta['win_idx']}_e{ep_counter}",
                "episode_kind": kind,
                "side": side,
                "submit_ts_ms": submit_ts,
                "cancel_eval_ts_ms": cancel_eval_ts,
                "fill_ts_ms": fts,
                "dwell_ms": fts - submit_ts,
                "submit_kind": submit_kind,
                "cancel_in_flight": cancel_in_flight,
                "first_fill_px_micro": px,
                "first_fill_qty_micro": open_q,
                "entry_vwap_micro": (open_cb * MICRO_SCALE // open_q) if open_q > 0 else px,
                "total_opened_qty_micro": open_q,
                "total_opened_cost_micro": open_cb,
                "max_unpaired_qty_micro": abs(inv_after) if kind == "dust_flip" else open_q,
                "inv_before_micro": start_inv_before,
                "inv_after_first_micro": inv_after,
                "n_accum_fills": 1,
                "n_reduce_fills": 0,
                "paired_qty_micro": 0,
                "first_pair_ts_ms": None,
                "close_ts_ms": win_meta["expiry_ms"],
                "closed_by_pair": False,
                "residual_qty_micro": abs(inv_after),
                "episode_merge_gain_micro": 0,
                "episode_settle_pnl_micro": 0,
                "episode_unreal_pnl_micro": 0,
                "episode_total_pnl_micro": 0,
                "running_vwap_micro": (open_cb * MICRO_SCALE // open_q) if open_q > 0 else px,
                "max_adverse_opp_ask_micro": 0,
                "max_adverse_combined_micro": 0,
                "vwap_timeline": [(fts, (open_cb * MICRO_SCALE // open_q) if open_q > 0 else px)],
                "defensive_cancels_recent": sum(
                    1
                    for dts, dout in defensive_cancel_ts
                    if dts <= submit_ts and submit_ts - dts <= 15_000 and dout == side
                ),
                "defensive_cancels_recent_eval": sum(
                    1
                    for dts, dout in defensive_cancel_ts
                    if dts <= cancel_eval_ts and cancel_eval_ts - dts <= 15_000 and dout == side
                ),
            }

        if inv_before == 0 and inv_after != 0:
            # Fresh exposure episode from flat
            side = "Up" if inv_after > 0 else "Down"
            open_q = abs(inv_after)
            open_cb = cb_up if side == "Up" else cb_dn
            active_ep = _start_episode("fresh_from_flat", side, open_q, open_cb, 0)
        elif active_ep is not None and ((inv_before > 0 and inv_after < 0) or (inv_before < 0 and inv_after > 0)):
            # Dust reflection flipped sign across zero: close old episode, start new dust_flip episode
            active_ep["n_reduce_fills"] += 1
            active_ep["paired_qty_micro"] += fill_pairs
            if active_ep["first_pair_ts_ms"] is None and fill_pairs > 0:
                active_ep["first_pair_ts_ms"] = fts
            active_ep["episode_merge_gain_micro"] += fill_mg
            active_ep["close_ts_ms"] = fts
            active_ep["closed_by_pair"] = True
            active_ep["residual_qty_micro"] = 0
            active_ep["episode_total_pnl_micro"] = active_ep["episode_merge_gain_micro"]
            episodes.append(active_ep)

            new_side = "Up" if inv_after > 0 else "Down"
            new_q = abs(inv_after)
            new_cb = cb_up if new_side == "Up" else cb_dn
            active_ep = _start_episode("dust_flip", new_side, new_q, new_cb, inv_before)
        elif active_ep is not None:
            if (inv_before > 0 and out == "Up") or (inv_before < 0 and out == "Down"):
                # Same-side accumulation into open episode
                active_ep["n_accum_fills"] += 1
                active_ep["total_opened_qty_micro"] += sh
                active_ep["total_opened_cost_micro"] += cost
                cur_q = abs(inv_after)
                cur_cb = cb_up if active_ep["side"] == "Up" else cb_dn
                active_ep["max_unpaired_qty_micro"] = max(active_ep["max_unpaired_qty_micro"], cur_q)
                if cur_q > 0:
                    vwap_now = (cur_cb * MICRO_SCALE) // cur_q
                    active_ep["running_vwap_micro"] = vwap_now
                    active_ep["entry_vwap_micro"] = (
                        active_ep["total_opened_cost_micro"] * MICRO_SCALE
                    ) // active_ep["total_opened_qty_micro"]
                    active_ep["vwap_timeline"].append((fts, vwap_now))
            else:
                # Reducing fill (paired some or all of open episode)
                active_ep["n_reduce_fills"] += 1
                active_ep["paired_qty_micro"] += fill_pairs
                if active_ep["first_pair_ts_ms"] is None and fill_pairs > 0:
                    active_ep["first_pair_ts_ms"] = fts
                active_ep["episode_merge_gain_micro"] += fill_mg
                active_ep["residual_qty_micro"] = abs(inv_after)
                if inv_after == 0:
                    active_ep["close_ts_ms"] = fts
                    active_ep["closed_by_pair"] = True
                    active_ep["episode_total_pnl_micro"] = active_ep["episode_merge_gain_micro"]
                    episodes.append(active_ep)
                    active_ep = None

    # Check no stray unused merges
    assert len(used_merge_keys) == len(merges_by_key), (
        f"Unmatched merge keys in {win_meta['slug']}: {len(merges_by_key) - len(used_merge_keys)}"
    )

    if active_ep is not None:
        active_ep["close_ts_ms"] = min(win_meta["end_ts_ms"], win_meta["expiry_ms"])
        active_ep["closed_by_pair"] = False
        active_ep["residual_qty_micro"] = abs(q_up - q_dn)
        active_ep["episode_settle_pnl_micro"] = win_meta["sett_micro"]
        active_ep["episode_unreal_pnl_micro"] = win_meta["unreal_micro"]
        active_ep["episode_total_pnl_micro"] = (
            active_ep["episode_merge_gain_micro"]
            + active_ep["episode_settle_pnl_micro"]
            + active_ep["episode_unreal_pnl_micro"]
        )
        episodes.append(active_ep)

    ep_sum = sum(ep["episode_total_pnl_micro"] for ep in episodes)
    assert ep_sum == win_meta["net_micro"], (
        f"Episode PnL conservation failed on {win_meta['slug']}: {ep_sum} != {win_meta['net_micro']}"
    )
    return episodes, all_fills, len(merges_by_key)


def load_replay_episodes(
    sweep_dir: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Load all 21 replay logs and reconstruct windows, episodes, and fills."""
    stems, replay_paths = dev_dataset_guard.validate_sweep_inputs(
        sweep_dir, require_complete_set=True
    )

    windows: list[dict[str, Any]] = []
    episodes: list[dict[str, Any]] = []
    fills: list[dict[str, Any]] = []
    totals = {
        "windows": 0,
        "fills": 0,
        "merges": 0,
        "merge_micro": 0,
        "settle_micro": 0,
        "unreal_micro": 0,
        "net_micro": 0,
    }

    for ci, stem in enumerate(stems, 1):
        rep_path = replay_paths[stem]
        cur_win_events: list[dict[str, Any]] = []
        with rep_path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                o = json.loads(line)
                ev = o["event"]
                if ev == "window_end":
                    p = o["payload"]
                    slug = p["market_slug"]
                    start_ms = int(slug.split("-")[-1]) * 1000
                    expiry_ms = start_ms + 300_000
                    mg_micro = sum(
                        int(e["payload"]["realized_gain_micro"])
                        for e in cur_win_events
                        if e["event"] == "merge"
                    )
                    w_meta = {
                        "win_idx": len(windows),
                        "cap_idx": ci,
                        "stem": stem,
                        "day": stem[:5],
                        "slug": slug,
                        "start_ms": start_ms,
                        "expiry_ms": expiry_ms,
                        "end_ts_ms": int(o["ts_unix_ms"]),
                        "complete": bool(p["complete"]),
                        "winner": p.get("winning_outcome"),
                        "fills_count": int(p["fills_count"]),
                        "merges_count": int(p["merges_count"]),
                        "pairs_micro": int(p["total_pairs_merged_micro"]),
                        "mg_micro": mg_micro,
                        "sett_micro": int(p["settlement_pnl_delta_micro"]),
                        "unreal_micro": int(p["unrealized_pnl_micro"]),
                        "net_micro": int(p["net_pnl_micro"]),
                    }
                    w_eps, w_fills, _ = _reconstruct_window_episodes(w_meta, cur_win_events)
                    windows.append(w_meta)
                    episodes.extend(w_eps)
                    fills.extend(w_fills)
                    totals["windows"] += 1
                    totals["fills"] += w_meta["fills_count"]
                    totals["merges"] += w_meta["merges_count"]
                    totals["merge_micro"] += mg_micro
                    totals["settle_micro"] += w_meta["sett_micro"]
                    totals["unreal_micro"] += w_meta["unreal_micro"]
                    totals["net_micro"] += w_meta["net_micro"]
                    cur_win_events = []
                elif ev not in ("summary", "epoch_rollover"):
                    cur_win_events.append(o)

    return windows, episodes, fills, totals


def _trailing_value(hist: deque[tuple[int, float]], ts_ms: int, lookback_ms: int) -> float | None:
    """Return latest value at or before ts_ms - lookback_ms (or earliest if hist spans >= half)."""
    if not hist:
        return None
    target = ts_ms - lookback_ms
    if hist[0][0] > target:
        return None
    # Reverse scan is O(few) for 5-30s windows
    for idx in range(len(hist) - 1, -1, -1):
        if hist[idx][0] <= target:
            return hist[idx][1]
    return None


def _compute_trailing_features(
    *,
    ts_ms: int,
    side: str,
    fill_px_micro: int,
    win_start_ms: int,
    win_expiry_ms: int,
    strike_usd: float | None,
    sigma_binance: float,
    latest_spot: float | None,
    spot_hist: deque[tuple[int, float]],
    mid_hist: deque[tuple[int, dict[str, Any]]],
    trade_hist: deque[tuple[int, str, str, int, int]],
    books: dict[str, dict[str, dict[int, int]]],
) -> dict[str, Any]:
    """Compute strictly trailing (<= ts_ms) candidate features, signed so + = adverse to `side`."""
    sign = 1.0 if side == "Up" else -1.0  # +1 when Up bought (BTC drop is adverse); wait:
    # Let's define adverse sign explicitly:
    # For side == "Up": BTC falling is adverse -> adverse BTC return = -(spot_now - spot_prev)/spot_prev.
    # For side == "Down": BTC rising is adverse -> adverse BTC return = +(spot_now - spot_prev)/spot_prev.
    adv_btc_sign = -1.0 if side == "Up" else 1.0
    opp_side = "Down" if side == "Up" else "Up"

    tau_secs = max(0.0, (win_expiry_ms - ts_ms) / 1000.0)
    elapsed_secs = max(0.0, (ts_ms - win_start_ms) / 1000.0)

    # 1. BTC spot velocity & strike distance (Families A & B)
    btc_ret_5s: float | None = None
    btc_ret_10s: float | None = None
    btc_ret_20s: float | None = None
    btc_ret_30s: float | None = None
    btc_accel_5_10: float | None = None
    btc_accel_10_20: float | None = None
    btc_vol_1s_bps: float | None = None
    btc_z_5s: float | None = None
    btc_z_10s: float | None = None
    btc_z_20s: float | None = None
    btc_z_30s: float | None = None
    btc_persist_10s: float | None = None
    btc_persist_20s: float | None = None
    btc_dist_strike_bps: float | None = None

    if latest_spot is not None and latest_spot > 0:
        if strike_usd is not None and strike_usd > 0:
            btc_dist_strike_bps = adv_btc_sign * (latest_spot / strike_usd - 1.0) * 10_000.0

        def _ret_bps(lb_ms: int) -> float | None:
            ref = _trailing_value(spot_hist, ts_ms, lb_ms)
            if ref is None or ref <= 0:
                return None
            return adv_btc_sign * (latest_spot / ref - 1.0) * 10_000.0

        btc_ret_5s = _ret_bps(5_000)
        btc_ret_10s = _ret_bps(10_000)
        btc_ret_20s = _ret_bps(20_000)
        btc_ret_30s = _ret_bps(30_000)
        if btc_ret_5s is not None and btc_ret_10s is not None:
            btc_accel_5_10 = btc_ret_5s - (btc_ret_10s - btc_ret_5s)
        if btc_ret_10s is not None and btc_ret_20s is not None:
            btc_accel_10_20 = btc_ret_10s - (btc_ret_20s - btc_ret_10s)

        # Build 1-second ZOH grid over trailing 30s for realized 1s vol and persistence
        grid_1s: list[float] = []
        s_idx = 0
        sh_list = list(spot_hist)
        for sec_ago in range(30, -1, -1):
            t_grid = ts_ms - sec_ago * 1_000
            while s_idx + 1 < len(sh_list) and sh_list[s_idx + 1][0] <= t_grid:
                s_idx += 1
            if sh_list and sh_list[0][0] <= t_grid:
                grid_1s.append(sh_list[s_idx][1])
        if len(grid_1s) >= 12:
            r1s = [
                adv_btc_sign * (grid_1s[i] / grid_1s[i - 1] - 1.0) * 10_000.0
                for i in range(1, len(grid_1s))
                if grid_1s[i - 1] > 0
            ]
            if len(r1s) >= 10:
                # Sample stdev of 1s returns in bps (floor at 0.25 bps to prevent division by 0)
                sd1 = max(0.25, statistics.stdev(r1s))
                btc_vol_1s_bps = sd1
                if btc_ret_5s is not None:
                    btc_z_5s = btc_ret_5s / (sd1 * math.sqrt(5.0))
                if btc_ret_10s is not None:
                    btc_z_10s = btc_ret_10s / (sd1 * math.sqrt(10.0))
                if btc_ret_20s is not None:
                    btc_z_20s = btc_ret_20s / (sd1 * math.sqrt(20.0))
                if btc_ret_30s is not None:
                    btc_z_30s = btc_ret_30s / (sd1 * math.sqrt(30.0))
                # Directional persistence (fraction of nonzero 1s steps that are adverse)
                r10 = [r for r in r1s[-10:] if abs(r) > 1e-9]
                if r10:
                    btc_persist_10s = sum(1 for r in r10 if r > 0) / len(r10)
                r20 = [r for r in r1s[-20:] if abs(r) > 1e-9]
                if r20:
                    btc_persist_20s = sum(1 for r in r20 if r > 0) / len(r20)

    # 2. Live Polymarket Orderbook State (Family E & C)
    bm_entry = _book_metrics(books[side]["bids"], books[side]["asks"])
    bm_opp = _book_metrics(books[opp_side]["bids"], books[opp_side]["asks"])
    bm_up = bm_entry if side == "Up" else bm_opp

    opp_mid_now = bm_opp["mid_usd"]
    entry_mid_now = bm_entry["mid_usd"]
    opp_ask_now = bm_opp["best_ask"] / MICRO_SCALE if bm_opp["best_ask"] is not None else None
    opp_bid_now = bm_opp["best_bid"] / MICRO_SCALE if bm_opp["best_bid"] is not None else None
    entry_spread = bm_entry["spread_usd"]
    opp_spread = bm_opp["spread_usd"]
    imb1_entry = bm_entry["imb1"]
    imb5_entry = bm_entry["imb5"]
    imb1_opp = bm_opp["imb1"]
    imb5_opp = bm_opp["imb5"]
    opp_ask_tot_sh = bm_opp["tot_asks"] / MICRO_SCALE
    opp_ask1_sh = bm_opp["ask1_sz"] / MICRO_SCALE
    entry_q_at_px_sh = books[side]["bids"].get(fill_px_micro, 0) / MICRO_SCALE

    # 3. Polymarket Probability Momentum (Family C)
    def _mid_at(lb_ms: int) -> dict[str, Any] | None:
        if not mid_hist:
            return None
        target = ts_ms - lb_ms
        if mid_hist[0][0] > target:
            return None
        for idx in range(len(mid_hist) - 1, -1, -1):
            if mid_hist[idx][0] <= target:
                return mid_hist[idx][1]
        return None

    poly_adv_5s: float | None = None
    poly_adv_10s: float | None = None
    poly_adv_20s: float | None = None
    poly_adv_30s: float | None = None
    poly_accel_5_10: float | None = None
    poly_eff_ratio_20s: float | None = None
    opp_spread_widen_20s: float | None = None
    opp_depth_ratio_10s: float | None = None

    # Use opp_mid (or 1 - entry_mid as fallback) so positive = adverse (opp getting more expensive)
    cur_adv_p = opp_mid_now if opp_mid_now is not None else (1.0 - entry_mid_now if entry_mid_now is not None else None)
    opp_mid_key = "dn_mid" if side == "Up" else "up_mid"
    opp_spread_key = "dn_spread" if side == "Up" else "up_spread"
    opp_depth_key = "dn_ask_tot" if side == "Up" else "up_ask_tot"

    if cur_adv_p is not None:
        m5 = _mid_at(5_000)
        m10 = _mid_at(10_000)
        m20 = _mid_at(20_000)
        m30 = _mid_at(30_000)
        if m5 and m5[opp_mid_key] is not None:
            poly_adv_5s = cur_adv_p - m5[opp_mid_key]
        if m10 and m10[opp_mid_key] is not None:
            poly_adv_10s = cur_adv_p - m10[opp_mid_key]
            if m10[opp_depth_key] > 0:
                opp_depth_ratio_10s = opp_ask_tot_sh / (m10[opp_depth_key] / MICRO_SCALE)
        if m20 and m20[opp_mid_key] is not None:
            poly_adv_20s = cur_adv_p - m20[opp_mid_key]
        if m30 and m30[opp_mid_key] is not None:
            poly_adv_30s = cur_adv_p - m30[opp_mid_key]
        if poly_adv_5s is not None and poly_adv_10s is not None:
            poly_accel_5_10 = poly_adv_5s - (poly_adv_10s - poly_adv_5s)

        # Efficiency ratio and min spread over last 20s
        mh_list = list(mid_hist)
        pts_20 = [m[1][opp_mid_key] for m in mh_list if ts_ms - 20_000 <= m[0] <= ts_ms and m[1][opp_mid_key] is not None]
        if len(pts_20) >= 3:
            net_mv = cur_adv_p - pts_20[0]
            tot_path = sum(abs(pts_20[i] - pts_20[i - 1]) for i in range(1, len(pts_20))) + abs(cur_adv_p - pts_20[-1])
            poly_eff_ratio_20s = (net_mv / tot_path) if tot_path > 1e-6 else 0.0
        spr_20 = [m[1][opp_spread_key] for m in mh_list if ts_ms - 20_000 <= m[0] <= ts_ms and m[1][opp_spread_key] is not None]
        if opp_spread is not None and spr_20:
            opp_spread_widen_20s = opp_spread - min(spr_20)

    # 4. Spot-to-market divergence (Family D)
    # Positive = Polymarket entry-leg price is MORE EXPENSIVE than BTC spot-implied fair value
    # (i.e., spot moved against our leg and Poly bid has not dropped yet -> adverse stale quote!)
    p_spot_up: float | None = None
    spot_poly_staleness: float | None = None
    spot_poly_div_chg_5s: float | None = None
    if latest_spot is not None and strike_usd is not None and strike_usd > 0:
        p_spot_up = binary_spot_prob(latest_spot, strike_usd, sigma_binance, tau_secs)
        p_spot_leg = p_spot_up if side == "Up" else (1.0 - p_spot_up)
        # Also compare against fill_px and against entry_mid
        if entry_mid_now is not None:
            spot_poly_staleness = entry_mid_now - p_spot_leg
        else:
            spot_poly_staleness = (fill_px_micro / MICRO_SCALE) - p_spot_leg

        # Change in divergence over 5s
        s5 = _trailing_value(spot_hist, ts_ms, 5_000)
        m5 = _mid_at(5_000)
        if s5 is not None and s5 > 0 and m5 is not None and entry_mid_now is not None:
            up_m5 = m5["up_mid"]
            if up_m5 is not None:
                p5_up = binary_spot_prob(s5, strike_usd, sigma_binance, tau_secs + 5.0)
                leg_m5 = up_m5 if side == "Up" else (1.0 - up_m5)
                p5_leg = p5_up if side == "Up" else (1.0 - p5_up)
                div_5 = leg_m5 - p5_leg
                if spot_poly_staleness is not None:
                    spot_poly_div_chg_5s = spot_poly_staleness - div_5

    # 5. Signed Polymarket trade flow (Family E)
    # Adverse flow = Sell trades on `side` (hitting bids) + Buy trades on `opp_side` (lifting opp asks)
    # Favorable flow = Buy trades on `side` + Sell trades on `opp_side`
    def _signed_flow(lb_ms: int) -> tuple[float, float]:
        adv = 0.0
        fav = 0.0
        cutoff_t = ts_ms - lb_ms
        for t_ts, t_out, t_side, _, t_sz in trade_hist:
            if t_ts < cutoff_t or t_ts > ts_ms:
                continue
            sh_f = t_sz / MICRO_SCALE
            if (t_out == side and t_side == "Sell") or (t_out == opp_side and t_side == "Buy"):
                adv += sh_f
            else:
                fav += sh_f
        return adv - fav, adv + fav

    flow_net_5s, flow_tot_5s = _signed_flow(5_000)
    flow_net_10s, flow_tot_10s = _signed_flow(10_000)
    flow_net_20s, flow_tot_20s = _signed_flow(20_000)
    flow_net_30s, flow_tot_30s = _signed_flow(30_000)

    # Combined quote cost vs fill price
    vwap_plus_opp_ask = (
        (fill_px_micro / MICRO_SCALE) + opp_ask_now if opp_ask_now is not None else None
    )

    return {
        "tau_secs": tau_secs,
        "elapsed_secs": elapsed_secs,
        "sigma_binance": sigma_binance,
        "btc_dist_strike_bps": btc_dist_strike_bps,
        "btc_ret_5s": btc_ret_5s,
        "btc_ret_10s": btc_ret_10s,
        "btc_ret_20s": btc_ret_20s,
        "btc_ret_30s": btc_ret_30s,
        "btc_accel_5_10": btc_accel_5_10,
        "btc_accel_10_20": btc_accel_10_20,
        "btc_vol_1s_bps": btc_vol_1s_bps,
        "btc_z_5s": btc_z_5s,
        "btc_z_10s": btc_z_10s,
        "btc_z_20s": btc_z_20s,
        "btc_z_30s": btc_z_30s,
        "btc_persist_10s": btc_persist_10s,
        "btc_persist_20s": btc_persist_20s,
        "poly_adv_5s": poly_adv_5s,
        "poly_adv_10s": poly_adv_10s,
        "poly_adv_20s": poly_adv_20s,
        "poly_adv_30s": poly_adv_30s,
        "poly_accel_5_10": poly_accel_5_10,
        "poly_eff_ratio_20s": poly_eff_ratio_20s,
        "entry_spread": entry_spread,
        "opp_spread": opp_spread,
        "opp_spread_widen_20s": opp_spread_widen_20s,
        "p_spot_up": p_spot_up,
        "entry_mid": entry_mid_now,
        "opp_mid": opp_mid_now,
        "opp_ask": opp_ask_now,
        "vwap_plus_opp_ask": vwap_plus_opp_ask,
        "spot_poly_staleness": spot_poly_staleness,
        "spot_poly_div_chg_5s": spot_poly_div_chg_5s,
        "imb1_entry": imb1_entry,
        "imb5_entry": imb5_entry,
        "imb1_opp": imb1_opp,
        "imb5_opp": imb5_opp,
        "opp_ask1_sh": opp_ask1_sh,
        "opp_ask_tot_sh": opp_ask_tot_sh,
        "opp_depth_ratio_10s": opp_depth_ratio_10s,
        "entry_q_at_px_sh": entry_q_at_px_sh,
        "flow_net_5s": flow_net_5s,
        "flow_net_10s": flow_net_10s,
        "flow_net_20s": flow_net_20s,
        "flow_net_30s": flow_net_30s,
        "flow_tot_10s": flow_tot_10s,
        "flow_tot_20s": flow_tot_20s,
    }


def process_one_capture_signals(
    task: tuple[str, str, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]],
) -> dict[str, Any]:
    """Chronologically process one validated capture JSONL and extract all episode features."""
    stem, cap_path, cap_windows, cap_episodes, cap_fills = task

    # Build chronological checkpoints for Decision Point A (submit), B (cancel_eval), and fill_ts
    checkpoints: list[tuple[int, int, str, dict[str, Any]]] = []
    # Keep track of open-episode adverse peak intervals
    ep_by_id = {ep["episode_id"]: ep for ep in cap_episodes}
    for ep in cap_episodes:
        checkpoints.append((ep["submit_ts_ms"], 0, "submit", ep))
        checkpoints.append((ep["cancel_eval_ts_ms"], 1, "cancel_eval", ep))
        checkpoints.append((ep["fill_ts_ms"], 2, "fill_diag", ep))
    checkpoints.sort(key=lambda x: (x[0], x[1]))
    cp_ptr = 0

    # Also build fill timestamp alignment verification targets
    fill_targets: dict[tuple[int, str, int, int], bool] = {
        (f["fill_ts_ms"], f["outcome"], f["px_micro"], f["sh_micro"]): False
        for f in cap_fills
    }

    win_by_slug = {w["slug"]: w for w in cap_windows}
    ep_intervals_by_slug: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ep in cap_episodes:
        ep_intervals_by_slug[ep["slug"]].append(ep)

    raw_event_counts: Counter[str] = Counter()
    trade_side_counts: Counter[str] = Counter()
    binance_variant_counts: Counter[str] = Counter()

    anchor_ts_ms: int | None = None
    anchor_mono_ns: int | None = None
    max_mono_ns = 0

    cur_slug: str | None = None
    cur_cid: str | None = None
    cur_win_start_ms = 0
    cur_win_expiry_ms = 0
    epoch_settled = False
    strike_usd: float | None = None
    latest_spot: float | None = None
    post_expiry_spots: list[tuple[int, float]] = []

    # Station 2 EWMA volatility state (reset per epoch like MathPipeline::reset_epoch)
    sigma_binance = DEFAULT_SIGMA_BINANCE
    last_vol_sample: tuple[int, float] | None = None

    books: dict[str, dict[str, dict[int, int]]] = {
        "Up": {"bids": {}, "asks": {}},
        "Down": {"bids": {}, "asks": {}},
    }
    spot_hist: deque[tuple[int, float]] = deque()
    mid_hist: deque[tuple[int, dict[str, Any]]] = deque()
    trade_hist: deque[tuple[int, str, str, int, int]] = deque()
    last_mid_sample_ts = -1

    ep_features: dict[str, dict[str, Any]] = {
        ep["episode_id"]: {
            "submit_feats": None,
            "cancel_eval_feats": None,
            "fill_diag_feats": None,
        }
        for ep in cap_episodes
    }

    def _observe_spot(spot: float, ts_ms: int, in_epoch: bool) -> None:
        nonlocal latest_spot, strike_usd, sigma_binance, last_vol_sample
        if not (spot > 0.0 and math.isfinite(spot)):
            return
        latest_spot = spot
        if in_epoch and strike_usd is None:
            strike_usd = spot
        spot_hist.append((ts_ms, spot))
        while spot_hist and ts_ms - spot_hist[0][0] > 65_000:
            spot_hist.popleft()
        if in_epoch:
            if last_vol_sample is None:
                last_vol_sample = (ts_ms, spot)
            elif ts_ms >= last_vol_sample[0] + MIN_VOL_SAMPLE_MS:
                dt_secs = (ts_ms - last_vol_sample[0]) / 1000.0
                if dt_secs > 0 and last_vol_sample[1] > 0:
                    ret = math.log(spot / last_vol_sample[1])
                    dt_yr = dt_secs / SECONDS_PER_YEAR
                    inst_var = max(0.01, min(9.0, (ret * ret) / dt_yr))
                    prev_var = sigma_binance * sigma_binance
                    sigma_binance = max(
                        0.10,
                        min(3.00, math.sqrt((1.0 - SPOT_VOL_EWMA_ALPHA) * prev_var + SPOT_VOL_EWMA_ALPHA * inst_var)),
                    )
                last_vol_sample = (ts_ms, spot)

    def _flush_checkpoints_before(next_ts_ms: int) -> None:
        nonlocal cp_ptr
        while cp_ptr < len(checkpoints) and checkpoints[cp_ptr][0] < next_ts_ms:
            cp_ts, _, cp_kind, ep = checkpoints[cp_ptr]
            feats = _compute_trailing_features(
                ts_ms=cp_ts,
                side=ep["side"],
                fill_px_micro=ep["first_fill_px_micro"],
                win_start_ms=ep["start_ms"],
                win_expiry_ms=ep["expiry_ms"],
                strike_usd=strike_usd,
                sigma_binance=sigma_binance,
                latest_spot=latest_spot,
                spot_hist=spot_hist,
                mid_hist=mid_hist,
                trade_hist=trade_hist,
                books=books,
            )
            ep_features[ep["episode_id"]][f"{cp_kind}_feats"] = feats
            cp_ptr += 1

    def _update_adverse_peaks(ts_ms: int) -> None:
        if cur_slug is None:
            return
        for ep in ep_intervals_by_slug.get(cur_slug, ()):
            if ep["fill_ts_ms"] <= ts_ms <= ep["close_ts_ms"]:
                opp = "Down" if ep["side"] == "Up" else "Up"
                asks = books[opp]["asks"]
                if asks:
                    best_oa = min(asks)
                    # Running VWAP at ts_ms
                    vwap = ep["vwap_timeline"][0][1]
                    for v_ts, v_px in ep["vwap_timeline"]:
                        if v_ts <= ts_ms:
                            vwap = v_px
                        else:
                            break
                    if best_oa > ep["max_adverse_opp_ask_micro"]:
                        ep["max_adverse_opp_ask_micro"] = best_oa
                    comb = vwap + best_oa
                    if comb > ep["max_adverse_combined_micro"]:
                        ep["max_adverse_combined_micro"] = comb

    with open(cap_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            o = json.loads(line)
            ev = o["event"]
            raw_event_counts[ev] += 1
            mono_ns = int(o["mono_ns"])
            ts_unix_ms = int(o["ts_unix_ms"])
            if mono_ns < max_mono_ns:
                raise RuntimeError(f"Non-monotonic mono_ns in {stem}: {mono_ns} < {max_mono_ns}")
            max_mono_ns = mono_ns
            if anchor_ts_ms is None:
                anchor_ts_ms = ts_unix_ms
                anchor_mono_ns = mono_ns
            cur_sim_ms = anchor_ts_ms + (mono_ns - anchor_mono_ns) // 1_000_000

            # Flush any checkpoints strictly before cur_sim_ms so zero future info is visible
            _flush_checkpoints_before(cur_sim_ms)

            # Check expiry boundary mirroring lifecycle_cmd.rs
            if cur_slug is not None and not epoch_settled and cur_sim_ms >= cur_win_expiry_ms:
                epoch_settled = True

            p = o["payload"]

            if epoch_settled and cur_sim_ms >= cur_win_expiry_ms:
                if ev == "market_discovered":
                    new_cid = p["condition_id"]
                    if new_cid != cur_cid:
                        cur_cid = new_cid
                        cur_slug = p["slug"]
                        w_info = win_by_slug.get(cur_slug)
                        cur_win_start_ms = w_info["start_ms"] if w_info else int(cur_slug.split("-")[-1]) * 1000
                        cur_win_expiry_ms = cur_win_start_ms + 300_000
                        epoch_settled = False
                        books = {"Up": {"bids": {}, "asks": {}}, "Down": {"bids": {}, "asks": {}}}
                        mid_hist.clear()
                        trade_hist.clear()
                        last_mid_sample_ts = -1
                        sigma_binance = DEFAULT_SIGMA_BINANCE
                        last_vol_sample = None
                        strike_usd = p.get("strike_price_usd") or latest_spot
                        for pts, pspot in post_expiry_spots:
                            _observe_spot(pspot, pts, in_epoch=True)
                        post_expiry_spots.clear()
                elif ev == "binance_tick":
                    if "BookTicker" in p:
                        binance_variant_counts["BookTicker"] += 1
                        bt = p["BookTicker"]
                        spot = (int(bt["bid_e8"]) + int(bt["ask_e8"])) / 200_000_000.0
                    elif "AggTrade" in p:
                        binance_variant_counts["AggTrade"] += 1
                        spot = int(p["AggTrade"]["price_e8"]) / 100_000_000.0
                    else:
                        spot = 0.0
                    if spot > 0.0 and math.isfinite(spot):
                        latest_spot = spot
                        post_expiry_spots.append((cur_sim_ms, spot))
                elif ev == "polybolt_event":
                    if "ChainlinkSpot" in p:
                        spot = int(p["ChainlinkSpot"]["spot_e8"]) / 100_000_000.0
                    elif "ChainlinkTwap" in p:
                        ct = p["ChainlinkTwap"]
                        eff = int(ct["spot_e8"]) if int(ct["spot_e8"]) > 0 else int(ct["twap_e8"])
                        spot = eff / 100_000_000.0
                    else:
                        spot = 0.0
                    if spot > 0.0 and math.isfinite(spot):
                        latest_spot = spot
                        post_expiry_spots.append((cur_sim_ms, spot))
                continue

            if ev == "market_discovered":
                new_cid = p["condition_id"]
                if cur_slug is None:
                    cur_cid = new_cid
                    cur_slug = p["slug"]
                    w_info = win_by_slug.get(cur_slug)
                    cur_win_start_ms = w_info["start_ms"] if w_info else int(cur_slug.split("-")[-1]) * 1000
                    cur_win_expiry_ms = cur_win_start_ms + 300_000
                    strike_usd = p.get("strike_price_usd")
                elif new_cid != cur_cid:
                    cur_cid = new_cid
                    cur_slug = p["slug"]
                    w_info = win_by_slug.get(cur_slug)
                    cur_win_start_ms = w_info["start_ms"] if w_info else int(cur_slug.split("-")[-1]) * 1000
                    cur_win_expiry_ms = cur_win_start_ms + 300_000
                    epoch_settled = False
                    books = {"Up": {"bids": {}, "asks": {}}, "Down": {"bids": {}, "asks": {}}}
                    mid_hist.clear()
                    trade_hist.clear()
                    last_mid_sample_ts = -1
                    sigma_binance = DEFAULT_SIGMA_BINANCE
                    last_vol_sample = None
                    strike_usd = p.get("strike_price_usd") or latest_spot
                    for pts, pspot in post_expiry_spots:
                        _observe_spot(pspot, pts, in_epoch=True)
                    post_expiry_spots.clear()

            elif ev == "binance_tick":
                if "BookTicker" in p:
                    binance_variant_counts["BookTicker"] += 1
                    bt = p["BookTicker"]
                    spot = (int(bt["bid_e8"]) + int(bt["ask_e8"])) / 200_000_000.0
                elif "AggTrade" in p:
                    binance_variant_counts["AggTrade"] += 1
                    spot = int(p["AggTrade"]["price_e8"]) / 100_000_000.0
                else:
                    spot = 0.0
                _observe_spot(spot, cur_sim_ms, in_epoch=True)

            elif ev == "polybolt_event":
                if "ChainlinkSpot" in p:
                    spot = int(p["ChainlinkSpot"]["spot_e8"]) / 100_000_000.0
                    _observe_spot(spot, int(p["ChainlinkSpot"].get("exch_ts_ms", cur_sim_ms)), in_epoch=True)
                elif "ChainlinkTwap" in p:
                    ct = p["ChainlinkTwap"]
                    eff = int(ct["spot_e8"]) if int(ct["spot_e8"]) > 0 else int(ct["twap_e8"])
                    _observe_spot(eff / 100_000_000.0, int(ct.get("exch_ts_ms", cur_sim_ms)), in_epoch=True)

            elif ev == "poly_book" and "BookSnapshot" in p:
                bs = p["BookSnapshot"]
                out = bs["outcome"]
                bk = bs["book"]
                books[out]["bids"] = {
                    int(x["price"]): int(x["size"])
                    for x in bk.get("bids", [])
                    if int(x["size"]) > 0
                }
                books[out]["asks"] = {
                    int(x["price"]): int(x["size"])
                    for x in bk.get("asks", [])
                    if int(x["size"]) > 0
                }
                _update_adverse_peaks(cur_sim_ms)
                if cur_sim_ms - last_mid_sample_ts >= 50:
                    up_m = _book_metrics(books["Up"]["bids"], books["Up"]["asks"])
                    dn_m = _book_metrics(books["Down"]["bids"], books["Down"]["asks"])
                    mid_hist.append(
                        (
                            cur_sim_ms,
                            {
                                "up_mid": up_m["mid_usd"],
                                "dn_mid": dn_m["mid_usd"],
                                "up_spread": up_m["spread_usd"],
                                "dn_spread": dn_m["spread_usd"],
                                "up_ask_tot": up_m["tot_asks"],
                                "dn_ask_tot": dn_m["tot_asks"],
                            },
                        )
                    )
                    last_mid_sample_ts = cur_sim_ms
                    while mid_hist and cur_sim_ms - mid_hist[0][0] > 40_000:
                        mid_hist.popleft()

            elif ev == "poly_price_change" and "PriceChange" in p:
                pc = p["PriceChange"]
                out = pc["outcome"]
                side_map = "bids" if pc["side"] == "Buy" else "asks"
                px, sz = int(pc["price"]), int(pc["size"])
                if sz == 0:
                    books[out][side_map].pop(px, None)
                else:
                    books[out][side_map][px] = sz
                _update_adverse_peaks(cur_sim_ms)
                if cur_sim_ms - last_mid_sample_ts >= 50:
                    up_m = _book_metrics(books["Up"]["bids"], books["Up"]["asks"])
                    dn_m = _book_metrics(books["Down"]["bids"], books["Down"]["asks"])
                    mid_hist.append(
                        (
                            cur_sim_ms,
                            {
                                "up_mid": up_m["mid_usd"],
                                "dn_mid": dn_m["mid_usd"],
                                "up_spread": up_m["spread_usd"],
                                "dn_spread": dn_m["spread_usd"],
                                "up_ask_tot": up_m["tot_asks"],
                                "dn_ask_tot": dn_m["tot_asks"],
                            },
                        )
                    )
                    last_mid_sample_ts = cur_sim_ms
                    while mid_hist and cur_sim_ms - mid_hist[0][0] > 40_000:
                        mid_hist.popleft()

            elif ev == "poly_trade" and "LastTrade" in p:
                lt = p["LastTrade"]
                t_out = lt["outcome"]
                t_side = lt.get("side")
                trade_side_counts[str(t_side)] += 1
                t_px = int(lt["price"])
                t_sz = int(lt["size"])
                # Verify exact fill timestamp alignment against raw poly_trade
                for k in list(fill_targets.keys()):
                    if (
                        not fill_targets[k]
                        and k[0] == cur_sim_ms
                        and k[1] == t_out
                        and t_px <= k[2]
                        and t_side == "Sell"
                    ):
                        fill_targets[k] = True
                trade_hist.append((cur_sim_ms, t_out, str(t_side), t_px, t_sz))
                while trade_hist and cur_sim_ms - trade_hist[0][0] > 35_000:
                    trade_hist.popleft()

            # Flush any checkpoints at exact cur_sim_ms (after trade/book at cur_sim_ms? No!
            # Wait: at submit_ts_ms (100ms grid), events with <= submit_ts_ms have been applied;
            # at fill_ts_ms, the poly_trade just arrived. Our _flush_checkpoints_before(cur_sim_ms)
            # already flushed timestamps < cur_sim_ms before processing cur_sim_ms!)

    # Flush any remaining checkpoints at EOF
    _flush_checkpoints_before(10**18)

    ep_peaks = {
        ep["episode_id"]: {
            "max_adverse_opp_ask_micro": ep["max_adverse_opp_ask_micro"],
            "max_adverse_combined_micro": ep["max_adverse_combined_micro"],
        }
        for ep in cap_episodes
    }

    return {
        "stem": stem,
        "raw_event_counts": dict(raw_event_counts),
        "trade_side_counts": dict(trade_side_counts),
        "binance_variant_counts": dict(binance_variant_counts),
        "ep_features": ep_features,
        "ep_peaks": ep_peaks,
        "fill_alignment_matched": sum(1 for v in fill_targets.values() if v),
        "fill_alignment_total": len(fill_targets),
    }


def classify_episode(ep: dict[str, Any]) -> str:
    """Classify each exposure episode into the 6-class taxonomy (§6)."""
    if not ep["complete"]:
        return "incomplete_censored"
    res_q = ep["residual_qty_micro"]
    if res_q >= MIN_ORDER_SHARES_MICRO:
        return "material_stranded"
    if res_q > 0:
        return "dust_exposure"
    mg = ep["episode_merge_gain_micro"]
    max_comb = ep["max_adverse_combined_micro"]
    if mg <= -1_000_000 or (max_comb >= 1_080_000 and mg < 0):
        return "persistently_adverse"
    if max_comb >= 1_080_000 and mg >= 0:
        return "adverse_but_recovered"
    return "normally_paired"


def compute_auroc(pos_vals: list[float], neg_vals: list[float]) -> tuple[float, float]:
    """Compute exact Mann-Whitney AUROC (higher score -> positive) and rank-biserial r."""
    if not pos_vals or not neg_vals:
        return float("nan"), float("nan")
    # Use average ranks for ties
    tagged = [(v, 1) for v in pos_vals] + [(v, 0) for v in neg_vals]
    tagged.sort(key=lambda x: x[0])
    n_pos = len(pos_vals)
    n_neg = len(neg_vals)
    rank_sum_pos = 0.0
    i = 0
    n = len(tagged)
    while i < n:
        j = i + 1
        while j < n and tagged[j][0] == tagged[i][0]:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        pos_in_tie = sum(1 for k in range(i, j) if tagged[k][1] == 1)
        rank_sum_pos += pos_in_tie * avg_rank
        i = j
    u = rank_sum_pos - n_pos * (n_pos + 1) / 2.0
    auc = u / (n_pos * n_neg)
    r_rb = 2.0 * auc - 1.0
    return auc, r_rb


def _quantiles(xs: list[float], probs: list[float]) -> dict[float, float]:
    s = sorted(xs)
    n = len(s)
    out: dict[float, float] = {}
    for p in probs:
        k = (n - 1) * p
        f = math.floor(k)
        c = math.ceil(k)
        out[p] = s[f] if f == c else s[f] + (k - f) * (s[c] - s[f])
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Investigate entry-selection & adverse-trend signals across 21 Dev captures."
    )
    parser.add_argument("--sweep-dir", default=str(DEFAULT_SWEEP_DIR))
    parser.add_argument("--captures-dir", default=str(DEFAULT_CAPTURES_DIR))
    parser.add_argument(
        "--out-json",
        default=None,
        help="Optional path to write machine-readable summary JSON.",
    )
    args = parser.parse_args()

    sweep_dir = Path(args.sweep_dir)
    captures_dir = Path(args.captures_dir)

    # 1. Fail-closed validation BEFORE opening any files
    stems, _ = dev_dataset_guard.validate_sweep_inputs(sweep_dir, require_complete_set=True)
    validated_raw = dev_dataset_guard.validate_raw_captures(
        captures_dir, stems, verify_hashes=True, require_complete_set=True
    )

    windows, episodes, fills, totals = load_replay_episodes(sweep_dir)
    assert totals["windows"] == 241
    assert totals["fills"] == 351
    assert totals["merge_micro"] == 65_241_500
    assert totals["settle_micro"] == -33_560_700
    assert totals["unreal_micro"] == 1_605_600
    assert totals["net_micro"] == 33_286_400

    # Group by capture stem and run parallel capture feature extraction
    win_by_stem: dict[str, list[dict[str, Any]]] = defaultdict(list)
    ep_by_stem: dict[str, list[dict[str, Any]]] = defaultdict(list)
    fill_by_stem: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for w in windows:
        win_by_stem[w["stem"]].append(w)
    for ep in episodes:
        ep_by_stem[ep["stem"]].append(ep)
    for fl in fills:
        fill_by_stem[fl["stem"]].append(fl)

    tasks = [
        (stem, str(validated_raw[stem]), win_by_stem[stem], ep_by_stem[stem], fill_by_stem[stem])
        for stem in stems
    ]

    raw_totals: Counter[str] = Counter()
    trade_side_totals: Counter[str] = Counter()
    bin_var_totals: Counter[str] = Counter()
    total_fill_matched = 0
    total_fill_count = 0
    ep_by_id = {ep["episode_id"]: ep for ep in episodes}

    with concurrent.futures.ProcessPoolExecutor(max_workers=8) as pool:
        for res in pool.map(process_one_capture_signals, tasks):
            raw_totals.update(res["raw_event_counts"])
            trade_side_totals.update(res["trade_side_counts"])
            bin_var_totals.update(res["binance_variant_counts"])
            total_fill_matched += res["fill_alignment_matched"]
            total_fill_count += res["fill_alignment_total"]
            for eid, fdict in res["ep_features"].items():
                ep = ep_by_id[eid]
                ep["submit_feats"] = fdict["submit_feats"]
                ep["cancel_eval_feats"] = fdict["cancel_eval_feats"]
                ep["fill_diag_feats"] = fdict["fill_diag_feats"]
            for eid, pk in res["ep_peaks"].items():
                ep = ep_by_id[eid]
                ep["max_adverse_opp_ask_micro"] = pk["max_adverse_opp_ask_micro"]
                ep["max_adverse_combined_micro"] = pk["max_adverse_combined_micro"]

    for ep in episodes:
        ep["outcome_class"] = classify_episode(ep)
        ep["is_adverse_recovered_any"] = (
            ep["complete"]
            and ep["max_adverse_combined_micro"] >= 1_080_000
            and ep["episode_total_pnl_micro"] > 0
        )

    print("=" * 100)
    print("1. BASELINE PARITY, RAW SCHEMA AUDIT & CLOCK ALIGNMENT (21 DEV CAPTURES)")
    print("=" * 100)
    print(
        f"Windows={totals['windows']} | Fills={totals['fills']} | Merges={totals['merges']} | "
        f"Episodes={len(episodes)} (fresh={sum(1 for e in episodes if e['episode_kind']=='fresh_from_flat')}, "
        f"dust_flip={sum(1 for e in episodes if e['episode_kind']=='dust_flip')})"
    )
    print(
        f"Merge=${totals['merge_micro']/1e6:+.4f} | Settle=${totals['settle_micro']/1e6:+.4f} | "
        f"Unreal=${totals['unreal_micro']/1e6:+.4f} | Net=${totals['net_micro']/1e6:+.4f} | "
        f"Sum(EpPnL)=${sum(e['episode_total_pnl_micro'] for e in episodes)/1e6:+.4f}"
    )
    print(f"Exact raw poly_trade <-> replay fill timestamp matches (0ms diff): {total_fill_matched} / {total_fill_count}")
    print(f"Raw event counts: {dict(raw_totals)}")
    print(f"Binance tick variants: {dict(bin_var_totals)} | Poly trade sides: {dict(trade_side_totals)}")

    # Dwell time and PendingCancel stats
    dwells = [ep["dwell_ms"] for ep in episodes]
    dq = _quantiles(dwells, [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])
    pending_cancel_eps = [ep for ep in episodes if ep["cancel_in_flight"]]
    print(
        f"Order dwell (fill - submit) ms: min={dq[0.0]:.0f}, p25={dq[0.25]:.0f}, p50={dq[0.5]:.0f}, "
        f"p75={dq[0.75]:.0f}, p90={dq[0.9]:.0f}, max={dq[1.0]:.0f} | PendingCancel fills={len(pending_cancel_eps)}"
    )
    print(f"Submit kinds: {dict(Counter(ep['submit_kind'] for ep in episodes))}")

    print("\n" + "=" * 100)
    print("2. EXPOSURE EPISODE 6-CLASS TAXONOMY (ALL 241 WINDOWS)")
    print("=" * 100)
    class_order = [
        "normally_paired",
        "adverse_but_recovered",
        "persistently_adverse",
        "material_stranded",
        "dust_exposure",
        "incomplete_censored",
    ]
    for scope_name, subset in [
        ("ALL EPISODES", episodes),
        ("FRESH FROM FLAT ONLY", [e for e in episodes if e["episode_kind"] == "fresh_from_flat"]),
    ]:
        print(f"\n[{scope_name}: n={len(subset)}]")
        for cls in class_order:
            gs = [e for e in subset if e["outcome_class"] == cls]
            if not gs:
                continue
            mg = sum(e["episode_merge_gain_micro"] for e in gs) / 1e6
            st = sum(e["episode_settle_pnl_micro"] for e in gs) / 1e6
            un = sum(e["episode_unreal_pnl_micro"] for e in gs) / 1e6
            tot = sum(e["episode_total_pnl_micro"] for e in gs) / 1e6
            wins = sum(1 for e in gs if e["episode_total_pnl_micro"] > 0)
            losses = sum(1 for e in gs if e["episode_total_pnl_micro"] < 0)
            print(
                f"  {cls:22s}: n={len(gs):3d} (W={wins:2d}/L={losses:2d}) | "
                f"Merge=${mg:+8.4f} | Settle=${st:+8.4f} | Unreal=${un:+7.4f} | Total=${tot:+8.4f}"
            )
        tot_w = sum(1 for e in subset if e["episode_total_pnl_micro"] > 0)
        tot_l = sum(1 for e in subset if e["episode_total_pnl_micro"] < 0)
        tot_z = sum(1 for e in subset if e["episode_total_pnl_micro"] == 0)
        print(
            f"  Unconditional episode loss rate: {tot_l}/{len(subset)} ({tot_l/len(subset)*100:.1f}%) "
            f"[wins={tot_w}, zero={tot_z}] vs 40-window conditional settlement loss rate 85.0%"
        )

    # Feature list & missing-data audit
    feature_names = [
        "tau_secs",
        "first_fill_px",
        "dwell_ms",
        "btc_dist_strike_bps",
        "btc_ret_5s",
        "btc_ret_10s",
        "btc_ret_20s",
        "btc_ret_30s",
        "btc_accel_5_10",
        "btc_accel_10_20",
        "btc_vol_1s_bps",
        "btc_z_5s",
        "btc_z_10s",
        "btc_z_20s",
        "btc_z_30s",
        "btc_persist_10s",
        "btc_persist_20s",
        "poly_adv_5s",
        "poly_adv_10s",
        "poly_adv_20s",
        "poly_adv_30s",
        "poly_accel_5_10",
        "poly_eff_ratio_20s",
        "entry_spread",
        "opp_spread",
        "opp_spread_widen_20s",
        "spot_poly_staleness",
        "spot_poly_div_chg_5s",
        "imb1_entry",
        "imb5_entry",
        "imb1_opp",
        "imb5_opp",
        "opp_ask1_sh",
        "opp_ask_tot_sh",
        "opp_depth_ratio_10s",
        "entry_q_at_px_sh",
        "flow_net_5s",
        "flow_net_10s",
        "flow_net_20s",
        "flow_net_30s",
        "vwap_plus_opp_ask",
    ]

    def _get_feat(ep: dict[str, Any], dp: str, fname: str) -> float | None:
        if fname == "first_fill_px":
            return ep["first_fill_px_micro"] / MICRO_SCALE
        if fname == "dwell_ms":
            return float(ep["dwell_ms"])
        fdict = ep.get(dp)
        if not fdict:
            return None
        val = fdict.get(fname)
        return float(val) if val is not None else None

    print("\n" + "=" * 100)
    print("3. FEATURE MISSING-DATA AUDIT (N=" + str(len(episodes)) + " EPISODES)")
    print("=" * 100)
    for fn in feature_names:
        m_a = sum(1 for e in episodes if _get_feat(e, "submit_feats", fn) is None)
        m_b = sum(1 for e in episodes if _get_feat(e, "cancel_eval_feats", fn) is None)
        if m_a > 0 or m_b > 0:
            print(f"  {fn:24s}: missing_A={m_a:3d} ({m_a/len(episodes)*100:4.1f}%) | missing_B={m_b:3d} ({m_b/len(episodes)*100:4.1f}%)")
    print("  (All unlisted features have 0.0% missing rate at both Decision Point A and B.)")

    # Target vs Control Episode Comparison
    print("\n" + "=" * 100)
    print("4. TARGET WINDOWS (#15, #86, #227, #238) vs MEAN-REVERSION CONTROLS (#29, #33, #66, #81, #176, #123)")
    print("=" * 100)
    highlight_wins = sorted(TARGET_SLUGS_ELIGIBLE | CONTROL_WINDOWS | {123})
    for wid in highlight_wins:
        weps = [e for e in episodes if e["win_idx"] == wid]
        tag = "TARGET" if wid in TARGET_SLUGS_ELIGIBLE else ("CTRL" if wid in CONTROL_WINDOWS else "MERGE_LOSS")
        for e in weps:
            sf = e["submit_feats"]
            cf = e["cancel_eval_feats"]
            print(
                f"  [{tag:10s}] win#{wid:3d} {e['episode_id']:8s} ({e['episode_kind'][:5]}) "
                f"{e['side']:4s}@${e['first_fill_px_micro']/1e6:.2f}x{e['first_fill_qty_micro']/1e6:.1f} "
                f"totPnL=${e['episode_total_pnl_micro']/1e6:+7.4f} cls={e['outcome_class']:18s} "
                f"dwell={e['dwell_ms']:5d}ms maxComb=${e['max_adverse_combined_micro']/1e6:.2f}"
            )
            for lbl, d in [("    @Submit(A)", sf), ("    @Cancel(B)", cf)]:
                def _fmt(v: float | None, fmt: str) -> str:
                    return format(v, fmt) if v is not None else "   None"
                print(
                    f"{lbl} tau={d['tau_secs']:5.1f}s | btc10={_fmt(d['btc_ret_10s'], '+6.2f')}bp "
                    f"z10={_fmt(d['btc_z_10s'], '+5.2f')} z20={_fmt(d['btc_z_20s'], '+5.2f')} "
                    f"poly10={_fmt(d['poly_adv_10s'], '+6.3f')} poly20={_fmt(d['poly_adv_20s'], '+6.3f')} "
                    f"stale={_fmt(d['spot_poly_staleness'], '+6.3f')} flow10={_fmt(d['flow_net_10s'], '+6.1f')} "
                    f"imb5e={_fmt(d['imb5_entry'], '+5.2f')}"
                )

    # Univariate Separation (AUROC) on fresh_from_flat complete episodes & all episodes
    complete_eps = [e for e in episodes if e["complete"]]
    fresh_complete = [e for e in complete_eps if e["episode_kind"] == "fresh_from_flat"]

    targets_all = [e for e in complete_eps if e["outcome_class"] == "material_stranded"]
    nontarg_all = [e for e in complete_eps if e["outcome_class"] != "material_stranded"]

    severe_loss = [e for e in complete_eps if e["episode_total_pnl_micro"] <= -1_500_000]
    prof_eps = [e for e in complete_eps if e["episode_total_pnl_micro"] > 0]

    pers_adv = [e for e in complete_eps if e["outcome_class"] in ("material_stranded", "persistently_adverse")]
    rec_adv = [e for e in complete_eps if e["is_adverse_recovered_any"]]

    print("\n" + "=" * 100)
    print(
        f"5. UNIVARIATE SEPARATION (AUROC) — Complete Episodes (n={len(complete_eps)}, "
        f"targets={len(targets_all)}, severe_loss<=-$1.50={len(severe_loss)}, prof={len(prof_eps)}, "
        f"pers_adv={len(pers_adv)}, rec_adv={len(rec_adv)})"
    )
    print("=" * 100)

    auroc_results: list[dict[str, Any]] = []
    for dp_name, dp_key in [("A_Submit", "submit_feats"), ("B_CancelEval", "cancel_eval_feats")]:
        rows = []
        for fn in feature_names:
            p1 = [v for e in targets_all if (v := _get_feat(e, dp_key, fn)) is not None]
            n1 = [v for e in nontarg_all if (v := _get_feat(e, dp_key, fn)) is not None]
            auc_t, r_t = compute_auroc(p1, n1)

            p2 = [v for e in severe_loss if (v := _get_feat(e, dp_key, fn)) is not None]
            n2 = [v for e in prof_eps if (v := _get_feat(e, dp_key, fn)) is not None]
            auc_s, r_s = compute_auroc(p2, n2)

            p3 = [v for e in pers_adv if (v := _get_feat(e, dp_key, fn)) is not None]
            n3 = [v for e in rec_adv if (v := _get_feat(e, dp_key, fn)) is not None]
            auc_pr, r_pr = compute_auroc(p3, n3)

            # Also check fresh_complete targets vs non-targets
            pf = [v for e in fresh_complete if e["outcome_class"] == "material_stranded" and (v := _get_feat(e, dp_key, fn)) is not None]
            nf = [v for e in fresh_complete if e["outcome_class"] != "material_stranded" and (v := _get_feat(e, dp_key, fn)) is not None]
            auc_ft, _ = compute_auroc(pf, nf)

            rows.append(
                {
                    "dp": dp_name,
                    "feature": fn,
                    "auc_target": auc_t,
                    "r_target": r_t,
                    "auc_fresh_target": auc_ft,
                    "auc_severe": auc_s,
                    "r_severe": r_s,
                    "auc_pers_vs_rec": auc_pr,
                    "r_pers_vs_rec": r_pr,
                    "med_target": statistics.median(p1) if p1 else float("nan"),
                    "med_nontarget": statistics.median(n1) if n1 else float("nan"),
                    "med_rec_adv": statistics.median(n3) if n3 else float("nan"),
                }
            )
        rows.sort(key=lambda x: abs(x["auc_severe"] - 0.5) if not math.isnan(x["auc_severe"]) else -1, reverse=True)
        auroc_results.extend(rows)
        print(f"\n--- Top 18 Signals by |AUROC_severe - 0.5| at {dp_name} ---")
        for r in rows[:18]:
            print(
                f"  {r['feature']:22s} | TargAUC={r['auc_target']:.3f} (med {r['med_target']:+7.3f} vs {r['med_nontarget']:+7.3f}) "
                f"| SevAUC={r['auc_severe']:.3f} | PersVsRecAUC={r['auc_pers_vs_rec']:.3f} (recMed={r['med_rec_adv']:+7.3f})"
            )

    # Pre-defined threshold screening (non-causal exploratory window/episode PnL impact!)
    print("\n" + "=" * 100)
    print("6. EXPLORATORY NON-CAUSAL THRESHOLD SCREENING (EPISODE-LEVEL; FOR HYPOTHESIS FILTERING ONLY)")
    print("=" * 100)
    candidate_rules = [
        ("A_Submit: btc_z_10s >= 1.5", "submit_feats", "btc_z_10s", ">=", 1.5),
        ("A_Submit: btc_z_10s >= 2.0", "submit_feats", "btc_z_10s", ">=", 2.0),
        ("A_Submit: btc_z_20s >= 1.5", "submit_feats", "btc_z_20s", ">=", 1.5),
        ("A_Submit: btc_ret_10s >= 5bps", "submit_feats", "btc_ret_10s", ">=", 5.0),
        ("A_Submit: poly_adv_10s >= 0.05", "submit_feats", "poly_adv_10s", ">=", 0.05),
        ("A_Submit: poly_adv_20s >= 0.05", "submit_feats", "poly_adv_20s", ">=", 0.05),
        ("A_Submit: poly_adv_20s >= 0.10", "submit_feats", "poly_adv_20s", ">=", 0.10),
        ("A_Submit: spot_poly_staleness >= 0.03", "submit_feats", "spot_poly_staleness", ">=", 0.03),
        ("A_Submit: spot_poly_staleness >= 0.05", "submit_feats", "spot_poly_staleness", ">=", 0.05),
        ("A_Submit: flow_net_10s >= 50", "submit_feats", "flow_net_10s", ">=", 50.0),
        ("A_Submit: imb5_entry <= -0.50", "submit_feats", "imb5_entry", "<=", -0.50),
        ("B_Cancel: btc_z_10s >= 1.5", "cancel_eval_feats", "btc_z_10s", ">=", 1.5),
        ("B_Cancel: btc_z_10s >= 2.0", "cancel_eval_feats", "btc_z_10s", ">=", 2.0),
        ("B_Cancel: btc_z_20s >= 1.5", "cancel_eval_feats", "btc_z_20s", ">=", 1.5),
        ("B_Cancel: poly_adv_10s >= 0.05", "cancel_eval_feats", "poly_adv_10s", ">=", 0.05),
        ("B_Cancel: poly_adv_20s >= 0.05", "cancel_eval_feats", "poly_adv_20s", ">=", 0.05),
        ("B_Cancel: spot_poly_staleness >= 0.03", "cancel_eval_feats", "spot_poly_staleness", ">=", 0.03),
        ("B_Cancel: spot_poly_staleness >= 0.05", "cancel_eval_feats", "spot_poly_staleness", ">=", 0.05),
        ("B_Cancel: flow_net_10s >= 50", "cancel_eval_feats", "flow_net_10s", ">=", 50.0),
        ("B_Cancel: imb5_entry <= -0.50", "cancel_eval_feats", "imb5_entry", "<=", -0.50),
        ("B_Cancel: vwap_plus_opp_ask >= 1.05", "cancel_eval_feats", "vwap_plus_opp_ask", ">=", 1.05),
        ("A_Submit: first_fill_px < 0.35 (REF)", "submit_feats", "first_fill_px", "<", 0.35),
    ]

    rule_summaries: list[dict[str, Any]] = []
    for label, dp_key, fname, op, thresh in candidate_rules:
        blocked = []
        for e in episodes:
            v = _get_feat(e, dp_key, fname)
            if v is None:
                continue
            hit = (v >= thresh) if op == ">=" else ((v <= thresh) if op == "<=" else (v < thresh))
            if hit:
                blocked.append(e)
        targs_hit = sorted({e["win_idx"] for e in blocked if e["win_idx"] in TARGET_SLUGS_ELIGIBLE})
        ctrls_hit = sorted({e["win_idx"] for e in blocked if e["win_idx"] in CONTROL_WINDOWS})
        n_prof_blk = sum(1 for e in blocked if e["episode_total_pnl_micro"] > 0)
        n_loss_blk = sum(1 for e in blocked if e["episode_total_pnl_micro"] < 0)
        lost_profit = sum(e["episode_total_pnl_micro"] for e in blocked if e["episode_total_pnl_micro"] > 0) / 1e6
        avoided_loss = -sum(e["episode_total_pnl_micro"] for e in blocked if e["episode_total_pnl_micro"] < 0) / 1e6
        net_delta = -sum(e["episode_total_pnl_micro"] for e in blocked) / 1e6
        net_delta_no_c21 = -sum(e["episode_total_pnl_micro"] for e in blocked if e["cap_idx"] != 21) / 1e6
        # Per-capture impact
        cap_deltas: dict[int, int] = defaultdict(int)
        for e in blocked:
            cap_deltas[e["cap_idx"]] -= e["episode_total_pnl_micro"]
        caps_imp = sum(1 for d in cap_deltas.values() if d > 0)
        caps_deg = sum(1 for d in cap_deltas.values() if d < 0)
        print(
            f"  {label:38s} | blk={len(blocked):2d} (L={n_loss_blk:2d}/W={n_prof_blk:2d}) "
            f"| targ={targs_hit} ctrl={ctrls_hit} | avoid=${avoided_loss:+6.2f} sac=${lost_profit:+6.2f} "
            f"| dNet=${net_delta:+7.2f} (exC21=${net_delta_no_c21:+6.2f}) | caps(+/-)={caps_imp}/{caps_deg}"
        )
        rule_summaries.append(
            {
                "label": label,
                "blocked_episodes": len(blocked),
                "loss_blocked": n_loss_blk,
                "win_blocked": n_prof_blk,
                "targets_hit": targs_hit,
                "controls_hit": ctrls_hit,
                "avoided_loss": avoided_loss,
                "sacrificed_profit": lost_profit,
                "illustrative_net_delta": net_delta,
                "illustrative_net_delta_ex_cap21": net_delta_no_c21,
                "caps_improved": caps_imp,
                "caps_degraded": caps_deg,
            }
        )

    # Stratification by side, tau, entry price
    print("\n" + "=" * 100)
    print("7. STRATIFICATION BY SIDE, TAU, AND ENTRY PRICE (ALL EPISODES)")
    print("=" * 100)
    for title, gfn in [
        ("By Side", lambda e: e["side"]),
        ("By Entry Price", lambda e: "<$0.35" if e["first_fill_px_micro"] < 350_000 else ("$0.35-$0.50" if e["first_fill_px_micro"] <= 500_000 else ">$0.50")),
        ("By Tau at Fill", lambda e: ">=240s" if e["fill_diag_feats"]["tau_secs"] >= 240 else ("180-240s" if e["fill_diag_feats"]["tau_secs"] >= 180 else "<180s")),
    ]:
        print(f"\n  [{title}]")
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in episodes:
            groups[gfn(e)].append(e)
        for k in sorted(groups):
            gs = groups[k]
            mg = sum(e["episode_merge_gain_micro"] for e in gs) / 1e6
            st = sum(e["episode_settle_pnl_micro"] for e in gs) / 1e6
            tot = sum(e["episode_total_pnl_micro"] for e in gs) / 1e6
            nt = sum(1 for e in gs if e["outcome_class"] == "material_stranded")
            print(
                f"    {k:14s}: n={len(gs):3d}, targets={nt}, Merge=${mg:+8.4f}, Settle=${st:+8.4f}, Total=${tot:+8.4f}"
            )

    if args.out_json:
        out_path = Path(args.out_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "totals": totals,
            "raw_event_counts": dict(raw_totals),
            "binance_variant_counts": dict(bin_var_totals),
            "trade_side_counts": dict(trade_side_totals),
            "fill_alignment": {"matched": total_fill_matched, "total": total_fill_count},
            "episodes": episodes,
            "auroc_top": auroc_results,
            "exploratory_rules": rule_summaries,
        }
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nWrote detailed summary JSON to {out_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
