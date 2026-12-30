"""Conservative FIFO passive-maker & swing-pairing simulator for BTC 15m JSONLs.

Implements the three frozen arms from PREREG.md (stdlib Python only, 0% rebate floor,
40 ms placement delay, mirror-safe trade deduplication, exact cashflow reconciliation).

Supports either a single multi-window `.jsonl` capture or a directory of `*_1w.jsonl`
files (e.g., `data/pristine-15m/`).

Usage:
    python docs/research/2026-12-29-btc-15m-ws-observation/sim_15m_fifo.py \
        --input logs/research/2026-12-29-btc-15m-ws-observation/btc-15m-4w.jsonl \
        --out docs/research/2026-12-29-btc-15m-ws-observation/sim_4w_smoke.json
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import hashlib
import json
import math
import pathlib
import re
import urllib.parse
import urllib.request
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
MICRO = 1_000_000
CENT = 10_000
DELAY_MS = 40
CLIP_SH = 20.0
UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)", "Accept": "application/json"}


@dataclasses.dataclass(frozen=True)
class ArmConfig:
    name: str
    lo_micro: int
    hi_micro: int
    t_start_s: int
    t_end_s: int
    min_edge_micro: int
    clip_sh: float = CLIP_SH


ARMS = [
    ArmConfig("fav_maker_75_92", 750_000, 920_000, 60, 720, 40_000),
    ArmConfig("mid_swing_30_45", 300_000, 450_000, 30, 600, 60_000),
    ArmConfig("cheap_buy_05_24", 50_000, 240_000, 30, 720, 60_000),
]


def opp(outcome: str) -> str:
    return "Down" if outcome == "Up" else "Up"


def floor_cent(px_micro: int) -> int:
    return (px_micro // CENT) * CENT


def fetch_winner(slug: str) -> tuple[str | None, str]:
    try:
        url = f"https://gamma-api.polymarket.com/events?slug={urllib.parse.quote(slug)}"
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r:
            ev = json.loads(r.read().decode("utf-8"))
        if isinstance(ev, list) and ev:
            m = (ev[0].get("markets") or [{}])[0]
            outs = m.get("outcomes")
            prs = m.get("outcomePrices")
            if isinstance(outs, str):
                outs = json.loads(outs)
            if isinstance(prs, str):
                prs = json.loads(prs)
            if m.get("closed") and outs and prs and len(outs) == len(prs):
                for o, p in zip(outs, prs):
                    if float(p) >= 0.99:
                        return str(o), "gamma_closed"
    except Exception:  # noqa: BLE001
        pass
    return None, "pending"


@dataclasses.dataclass
class Order:
    token: str
    target_px: int
    activate_ts: int
    active: bool = False
    limit_px: int = 0
    queue_ahead: float = 0.0
    rem_sh: float = 0.0


class ArmEpochState:
    def __init__(self, cfg: ArmConfig, w0_ms: int) -> None:
        self.cfg = cfg
        self.w0_ms = w0_ms
        self.leg1_orders: dict[str, Order | None] = {"Up": None, "Down": None}
        self.leg2_order: Order | None = None
        self.leg1_token: str | None = None
        self.leg1_locked: bool = False
        self.leg1_entry_done: bool = False  # max 1 Leg-1 entry per epoch

        # Inventory & cashflow ledger (exact floats, cross-checked against raw cashflows)
        self.inv_sh: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.inv_cost: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.total_buy_cost: float = 0.0
        self.total_buy_sh: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.merged_pairs: float = 0.0
        self.merge_gain: float = 0.0
        self.merge_events: int = 0
        self.fills: list[dict[str, Any]] = []
        self.peak_capital: float = 0.0
        self.cur_capital: float = 0.0

    def _activate_order(self, order: Order, ts_ms: int, bids: dict[str, dict[int, int]], is_leg1: bool) -> bool:
        b = bids[order.token]
        if not b:
            return False
        bb = max(b)
        if is_leg1 and not (self.cfg.lo_micro <= bb <= self.cfg.hi_micro):
            return False
        limit_px = min(order.target_px, bb)
        if limit_px < CENT:
            return False
        order.limit_px = limit_px
        order.queue_ahead = b.get(limit_px, 0) / MICRO
        order.active = True
        return True

    def _record_fill(self, ts_ms: int, token: str, fill_sh: float, px_micro: int, leg: str) -> None:
        if fill_sh <= 1e-9:
            return
        px = px_micro / MICRO
        cost = fill_sh * px
        self.inv_sh[token] += fill_sh
        self.inv_cost[token] += cost
        self.total_buy_cost += cost
        self.total_buy_sh[token] += fill_sh
        self.cur_capital += cost
        if self.cur_capital > self.peak_capital:
            self.peak_capital = self.cur_capital
        self.fills.append({
            "t_s": round((ts_ms - self.w0_ms) / 1000.0, 2),
            "leg": leg,
            "token": token,
            "px": round(px, 4),
            "sh": round(fill_sh, 4),
            "cost": round(cost, 4),
        })
        if leg == "L1" and not self.leg1_locked:
            self.leg1_locked = True
            self.leg1_token = token
            self.leg1_entry_done = True
            # Cancel opposite Leg-1 quote immediately
            self.leg1_orders[opp(token)] = None

        # Merge immediately if both sides hold inventory
        paired = min(self.inv_sh["Up"], self.inv_sh["Down"])
        if paired > 1e-9:
            cost_u = paired * (self.inv_cost["Up"] / self.inv_sh["Up"])
            cost_d = paired * (self.inv_cost["Down"] / self.inv_sh["Down"])
            gain = paired - (cost_u + cost_d)
            self.inv_sh["Up"] = max(0.0, self.inv_sh["Up"] - paired)
            self.inv_sh["Down"] = max(0.0, self.inv_sh["Down"] - paired)
            self.inv_cost["Up"] = max(0.0, self.inv_cost["Up"] - cost_u)
            self.inv_cost["Down"] = max(0.0, self.inv_cost["Down"] - cost_d)
            self.cur_capital = self.inv_cost["Up"] + self.inv_cost["Down"]
            self.merged_pairs += paired
            self.merge_gain += gain
            self.merge_events += 1

    def on_book_tick(self, ts_ms: int, bids: dict[str, dict[int, int]], asks: dict[str, dict[int, int]]) -> None:
        t_s = (ts_ms - self.w0_ms) / 1000.0
        # 1. Activate pending orders if delayed wire time passed
        for tok in ("Up", "Down"):
            od = self.leg1_orders[tok]
            if od is not None and not od.active and ts_ms >= od.activate_ts:
                if not self._activate_order(od, ts_ms, bids, is_leg1=True):
                    self.leg1_orders[tok] = None
        if self.leg2_order is not None and not self.leg2_order.active and ts_ms >= self.leg2_order.activate_ts:
            if not self._activate_order(self.leg2_order, ts_ms, bids, is_leg1=False):
                self.leg2_order = None

        # 2. Manage Leg-1 orders
        if not self.leg1_entry_done:
            if self.cfg.t_start_s <= t_s <= self.cfg.t_end_s:
                for tok in ("Up", "Down"):
                    b = bids[tok]
                    bb = max(b) if b else None
                    od = self.leg1_orders[tok]
                    in_band = bb is not None and self.cfg.lo_micro <= bb <= self.cfg.hi_micro
                    if od is not None:
                        if not in_band:
                            self.leg1_orders[tok] = None
                        # Keep queue priority while bb stays inside band (no cancel-chase!)
                    elif in_band and bb is not None:
                        self.leg1_orders[tok] = Order(
                            token=tok,
                            target_px=bb,
                            activate_ts=ts_ms + DELAY_MS,
                            rem_sh=self.cfg.clip_sh,
                        )
            else:
                self.leg1_orders["Up"] = None
                self.leg1_orders["Down"] = None
        else:
            # Leg-1 already locked on self.leg1_token; keep remainder resting only while in band & window
            tok = self.leg1_token
            assert tok is not None
            od = self.leg1_orders[tok]
            if od is not None:
                b = bids[tok]
                bb = max(b) if b else None
                in_band = bb is not None and self.cfg.lo_micro <= bb <= self.cfg.hi_micro
                if t_s > self.cfg.t_end_s or not in_band or od.rem_sh <= 1e-9:
                    self.leg1_orders[tok] = None

        # 3. Manage Leg-2 opposite-side cover after Leg-1 fill
        if self.leg1_locked and self.leg1_token is not None:
            l1_tok = self.leg1_token
            l2_tok = opp(l1_tok)
            needed = self.inv_sh[l1_tok] - self.inv_sh[l2_tok]
            if needed > 1e-9 and t_s <= 895.0:
                avg_l1_micro = int(round((self.inv_cost[l1_tok] / self.inv_sh[l1_tok]) * MICRO))
                max_l2_px = floor_cent(MICRO - avg_l1_micro - self.cfg.min_edge_micro)
                opp_b = bids[l2_tok]
                opp_bb = max(opp_b) if opp_b else None
                if opp_bb is not None and max_l2_px >= CENT:
                    target = min(opp_bb, max_l2_px)
                    if target >= CENT:
                        od2 = self.leg2_order
                        if od2 is None:
                            self.leg2_order = Order(
                                token=l2_tok,
                                target_px=target,
                                activate_ts=ts_ms + DELAY_MS,
                                rem_sh=needed,
                            )
                        else:
                            # Bump size conservatively without resetting queue if price unchanged
                            if od2.active and od2.limit_px == target:
                                od2.rem_sh = needed
                            elif not od2.active and od2.target_px == target:
                                od2.rem_sh = needed
                            elif target < (od2.limit_px if od2.active else od2.target_px):
                                # Only lower if avg_l1 worsened; reset queue conservatively
                                self.leg2_order = Order(
                                    token=l2_tok,
                                    target_px=target,
                                    activate_ts=ts_ms + DELAY_MS,
                                    rem_sh=needed,
                                )
                            else:
                                # Keep resting order's queue priority
                                od2.rem_sh = needed
            else:
                self.leg2_order = None

    def _drain_order(self, order: Order | None, ts_ms: int, hit_px: int, hit_sz: float, leg: str) -> Order | None:
        if order is None or not order.active or order.rem_sh <= 1e-9:
            return order
        if hit_px < order.limit_px:
            # Traded strictly through our bid => fill entire remaining size at our limit price
            fill = order.rem_sh
            order.rem_sh = 0.0
            self._record_fill(ts_ms, order.token, fill, order.limit_px, leg)
            return None
        if hit_px == order.limit_px:
            if order.queue_ahead >= hit_sz:
                order.queue_ahead -= hit_sz
                return order
            overflow = hit_sz - order.queue_ahead
            order.queue_ahead = 0.0
            fill = min(overflow, order.rem_sh)
            order.rem_sh -= fill
            self._record_fill(ts_ms, order.token, fill, order.limit_px, leg)
            if order.rem_sh <= 1e-9:
                return None
        return order

    def on_normalized_trade(self, ts_ms: int, hit_token: str, hit_px: int, hit_sz: float) -> None:
        if not self.leg1_locked:
            od = self.leg1_orders[hit_token]
            if od is not None:
                self.leg1_orders[hit_token] = self._drain_order(od, ts_ms, hit_px, hit_sz, "L1")
        else:
            if hit_token == self.leg1_token and self.leg1_orders[hit_token] is not None:
                self.leg1_orders[hit_token] = self._drain_order(self.leg1_orders[hit_token], ts_ms, hit_px, hit_sz, "L1")
            elif self.leg2_order is not None and hit_token == self.leg2_order.token:
                self.leg2_order = self._drain_order(self.leg2_order, ts_ms, hit_px, hit_sz, "L2")

    def finalize(self, slug: str, winner: str, winner_src: str) -> dict[str, Any]:
        payout = self.inv_sh[winner]
        rem_cost = self.inv_cost["Up"] + self.inv_cost["Down"]
        settle_pnl = payout - rem_cost
        net_pnl = self.merge_gain + settle_pnl

        # Independent raw-cashflow reconciliation check
        cash_in = self.merged_pairs + payout
        cash_out = self.total_buy_cost
        recon_diff = abs((cash_in - cash_out) - net_pnl)
        assert recon_diff < 1e-6, f"{self.cfg.name} {slug} recon_diff={recon_diff}"

        active = (self.total_buy_sh["Up"] + self.total_buy_sh["Down"]) > 1e-9
        stranded = active and (self.inv_sh["Up"] + self.inv_sh["Down"]) > 1e-6 and self.merged_pairs < 1e-6
        return {
            "slug": slug,
            "winner": winner,
            "winner_src": winner_src,
            "active": active,
            "paired_full": active and (self.inv_sh["Up"] + self.inv_sh["Down"]) <= 1e-6,
            "stranded_1leg": stranded,
            "merged_pairs": round(self.merged_pairs, 4),
            "merge_gain": round(self.merge_gain, 6),
            "settle_pnl": round(settle_pnl, 6),
            "net_pnl": round(net_pnl, 6),
            "total_buy_cost": round(self.total_buy_cost, 6),
            "peak_capital": round(self.peak_capital, 6),
            "reconcile_diff": recon_diff,
            "fills": self.fills,
        }


def iter_input_files(inp: pathlib.Path) -> list[pathlib.Path]:
    if inp.is_dir():
        files = sorted(inp.glob("*.jsonl"))
        return [f for f in files if not f.name.endswith(".inprogress.jsonl")]
    return [inp]


def process_file(path: pathlib.Path, no_resolutions: bool) -> list[dict[str, Any]]:
    """Stream one JSONL capture (1w or multi-window) through all frozen arms."""
    epochs: list[dict[str, Any]] = []
    cur_slug: str | None = None
    cur_w0_ms: int = 0
    bids: dict[str, dict[int, int]] = {"Up": {}, "Down": {}}
    asks: dict[str, dict[int, int]] = {"Up": {}, "Down": {}}
    states: dict[str, ArmEpochState] = {}
    recent_norm: collections.deque[tuple[int, str, int, float]] = collections.deque(maxlen=64)
    last_book_mid_up: float | None = None
    last_tick_ms: dict[str, int] = {"Up": 0, "Down": 0}

    def close_epoch() -> None:
        nonlocal cur_slug, states
        if not cur_slug or not states:
            return
        if no_resolutions:
            w, wsrc = None, "skipped"
        else:
            w, wsrc = fetch_winner(cur_slug)
        if w is None:
            if last_book_mid_up is not None:
                w = "Up" if last_book_mid_up >= 0.5 else "Down"
                wsrc = f"inferred_mid_{last_book_mid_up:.3f}"
            else:
                w, wsrc = "Up", "fallback_no_mid"
        res_arms = {name: st.finalize(cur_slug, w, wsrc) for name, st in states.items()}
        epochs.append({"slug": cur_slug, "winner": w, "winner_src": wsrc, "arms": res_arms})
        cur_slug = None
        states = {}

    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            ev = row.get("event")
            ts_ms = int(row.get("ts_unix_ms") or 0)
            pl = row.get("payload") or {}

            if ev == "market_discovered":
                close_epoch()
                cur_slug = pl.get("slug", "")
                m = re.search(r"-(\d{10})$", cur_slug)
                cur_w0_ms = (int(m.group(1)) * 1000) if m else (ts_ms // 900_000) * 900_000
                bids = {"Up": {}, "Down": {}}
                asks = {"Up": {}, "Down": {}}
                recent_norm.clear()
                last_book_mid_up = None
                last_tick_ms = {"Up": 0, "Down": 0}
                states = {cfg.name: ArmEpochState(cfg, cur_w0_ms) for cfg in ARMS}
                continue

            if not states:
                continue

            if ev == "poly_book" and "BookSnapshot" in pl:
                bs = pl["BookSnapshot"]
                tok = bs.get("outcome")
                if tok in ("Up", "Down"):
                    bk = bs.get("book") or {}
                    bids[tok] = {int(r["price"]): int(r["size"]) for r in (bk.get("bids") or []) if int(r["price"]) > 0 and int(r["size"]) > 0}
                    asks[tok] = {int(r["price"]): int(r["size"]) for r in (bk.get("asks") or []) if int(r["price"]) > 0 and int(r["size"]) > 0}
                    if tok == "Up":
                        if bids["Up"] and asks["Up"]:
                            last_book_mid_up = (max(bids["Up"]) + min(asks["Up"])) / (2.0 * MICRO)
                        elif bids["Up"] and max(bids["Up"]) >= 900_000:
                            last_book_mid_up = max(bids["Up"]) / MICRO
                        elif asks["Up"] and min(asks["Up"]) <= 100_000:
                            last_book_mid_up = min(asks["Up"]) / MICRO
                    for st in states.values():
                        st.on_book_tick(ts_ms, bids, asks)

            elif ev == "poly_price_change" and "PriceChange" in pl:
                pc = pl["PriceChange"]
                tok = pc.get("outcome")
                if tok in ("Up", "Down"):
                    p = int(pc["price"])
                    s = int(pc["size"])
                    tgt = bids[tok] if pc.get("side") == "Buy" else asks[tok]
                    if s <= 0:
                        tgt.pop(p, None)
                    else:
                        tgt[p] = s
                    if tok == "Up" and bids["Up"] and asks["Up"]:
                        last_book_mid_up = (max(bids["Up"]) + min(asks["Up"])) / (2.0 * MICRO)
                    # Evaluate resting/pending orders on tick change (throttle >= 10ms unless pending)
                    has_pending = any(
                        (st.leg1_orders[tok] is not None and not st.leg1_orders[tok].active)
                        or (st.leg2_order is not None and not st.leg2_order.active)
                        for st in states.values()
                    )
                    if has_pending or (ts_ms - last_tick_ms[tok] >= 10):
                        last_tick_ms[tok] = ts_ms
                        for st in states.values():
                            st.on_book_tick(ts_ms, bids, asks)

            elif ev == "poly_trade" and "LastTrade" in pl:
                lt = pl["LastTrade"]
                tok = lt.get("outcome")
                side = lt.get("side")
                if tok in ("Up", "Down") and side in ("Buy", "Sell"):
                    exch_ts = int(lt.get("exch_ts_ms") or ts_ms)
                    px = int(lt["price"])
                    sz = int(lt["size"]) / MICRO
                    # Normalize to passive BUY hit event
                    if side == "Sell":
                        hit_tok, hit_px = tok, px
                    else:
                        hit_tok, hit_px = opp(tok), MICRO - px
                    # Deduplicate mirrored prints (same exchange match within 50ms, 1.1c, 1e-4 sh)
                    dup = False
                    for r_ts, r_tok, r_px, r_sz in recent_norm:
                        if r_tok == hit_tok and abs(exch_ts - r_ts) <= 50 and abs(hit_px - r_px) <= 11_000 and abs(sz - r_sz) <= 1e-4:
                            dup = True
                            break
                    if not dup:
                        recent_norm.append((exch_ts, hit_tok, hit_px, sz))
                        for st in states.values():
                            st.on_normalized_trade(ts_ms, hit_tok, hit_px, sz)
                            st.on_book_tick(ts_ms, bids, asks)

    close_epoch()
    return epochs


def summarize_arm(name: str, epoch_rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [e["arms"][name] for e in epoch_rows]
    n = len(rows)
    act = [r for r in rows if r["active"]]
    act_pnls = [r["net_pnl"] for r in act]
    tot_net = sum(r["net_pnl"] for r in rows)
    tot_merge = sum(r["merge_gain"] for r in rows)
    tot_settle = sum(r["settle_pnl"] for r in rows)
    tot_cost = sum(r["total_buy_cost"] for r in rows)
    peak_win_cap = max((r["peak_capital"] for r in rows), default=0.0)
    paired_full = sum(1 for r in rows if r["paired_full"])
    stranded = sum(1 for r in rows if r["stranded_1leg"])
    max_recon = max((r["reconcile_diff"] for r in rows), default=0.0)

    # Max drawdown across chronological epochs
    eq = 0.0
    hi = 0.0
    max_dd = 0.0
    for r in rows:
        eq += r["net_pnl"]
        if eq > hi:
            hi = eq
        dd = hi - eq
        if dd > max_dd:
            max_dd = dd

    # ExTop3
    sorted_p = sorted((r["net_pnl"] for r in rows), reverse=True)
    ex_top3 = sum(sorted_p[3:]) if len(sorted_p) > 3 else 0.0

    # Active-window t-stat
    t_stat = None
    if len(act_pnls) >= 2:
        mu = sum(act_pnls) / len(act_pnls)
        var = sum((x - mu) ** 2 for x in act_pnls) / (len(act_pnls) - 1)
        sd = math.sqrt(var)
        t_stat = round(mu / (sd / math.sqrt(len(act_pnls))), 3) if sd > 0 else 0.0

    dd_limit = 0.25 * peak_win_cap if peak_win_cap > 0 else 0.0
    gates = {
        "net_gt_0": tot_net > 0,
        "ex_top3_gt_0": ex_top3 > 0,
        "active_ge_20": len(act) >= 20,
        "t_ge_1_5": (t_stat is not None and t_stat >= 1.5),
        "max_dd_le_25pct_peak": (peak_win_cap > 0 and max_dd <= dd_limit),
    }
    return {
        "arm": name,
        "windows": n,
        "active_windows": len(act),
        "paired_full": paired_full,
        "stranded_1leg": stranded,
        "merged_pairs": round(sum(r["merged_pairs"] for r in rows), 3),
        "merge_gain": round(tot_merge, 4),
        "settle_pnl": round(tot_settle, 4),
        "net_pnl": round(tot_net, 4),
        "ex_top3": round(ex_top3, 4),
        "total_buy_cost": round(tot_cost, 4),
        "roi_pct": round(tot_net / tot_cost * 100.0, 2) if tot_cost > 0 else 0.0,
        "peak_win_cap": round(peak_win_cap, 4),
        "max_dd": round(max_dd, 4),
        "t_stat": t_stat,
        "reconcile_diff_max": max_recon,
        "gates": gates,
        "verdict": "GO" if all(gates.values()) else "NO_GO",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Single JSONL file or directory of *_1w.jsonl")
    ap.add_argument("--out", default=str(HERE / "sim_results.json"))
    ap.add_argument("--no-resolutions", action="store_true")
    args = ap.parse_args()

    inp = pathlib.Path(args.input)
    files = iter_input_files(inp)
    if not files:
        raise FileNotFoundError(f"No JSONL files found at {inp}")

    all_epochs: list[dict[str, Any]] = []
    for f in files:
        all_epochs.extend(process_file(f, args.no_resolutions))

    # Sort chronologically by slug epoch suffix and deduplicate by slug
    seen = {}
    for e in all_epochs:
        seen[e["slug"]] = e
    all_epochs = sorted(seen.values(), key=lambda x: x["slug"])

    summaries = {cfg.name: summarize_arm(cfg.name, all_epochs) for cfg in ARMS}
    out_doc = {
        "input": str(inp).replace("\\", "/"),
        "files_count": len(files),
        "epochs_count": len(all_epochs),
        "arms_summary": summaries,
        "epochs": all_epochs,
    }
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_doc, indent=2), encoding="utf-8")

    print(f"=== SIM BTC 15m CONSERVATIVE FIFO ({len(all_epochs)} epochs from {len(files)} file(s), 0% rebate, 40ms delay) ===")
    print(f"{'Arm':17s} | {'Act':>3s} | {'Pair':>4s} | {'Str':>3s} | {'Merge$':>8s} | {'Settle$':>8s} | {'Net$':>8s} | {'ExTop3':>7s} | {'ROI%':>6s} | {'MaxDD':>6s} | {'t':>6s} | {'RecDiff':>7s} | {'Verdict'}")
    for cfg in ARMS:
        s = summaries[cfg.name]
        t_s = f"{s['t_stat']:+.2f}" if s["t_stat"] is not None else "n/a"
        print(
            f"{s['arm']:17s} | {s['active_windows']:3d} | {s['paired_full']:4d} | {s['stranded_1leg']:3d} | "
            f"{s['merge_gain']:+8.2f} | {s['settle_pnl']:+8.2f} | {s['net_pnl']:+8.2f} | {s['ex_top3']:+7.2f} | "
            f"{s['roi_pct']:+5.2f}% | {s['max_dd']:6.2f} | {t_s:>6s} | {s['reconcile_diff_max']:7.1e} | {s['verdict']}"
        )
    print("\n=== PER-EPOCH BREAKDOWN ===")
    for e in all_epochs:
        parts = [f"{cfg.name}={e['arms'][cfg.name]['net_pnl']:+.2f}(m={e['arms'][cfg.name]['merged_pairs']:.0f},f={len(e['arms'][cfg.name]['fills'])})" for cfg in ARMS]
        print(f"  {e['slug']} ({e['winner']}/{e['winner_src']}): " + " | ".join(parts))
    print(f"WROTE {out_path}")


if __name__ == "__main__":
    main()
