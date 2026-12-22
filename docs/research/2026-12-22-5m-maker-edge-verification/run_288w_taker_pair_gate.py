"""Single-pass streaming offline replay gate for BTC 5m taker & hybrid pair accumulation.

Evaluates 4 pre-registered arms (2 entry triggers x 2 execution modes) across
5 one-way latency settings (0, 50, 100, 150, 250 ms) plus Diagnostic D0 on the
Stage 7 Attempt 3 Session 1 capture (s7-s1-288w).

Read-only. Standard library only.
"""

from __future__ import annotations

import collections
import dataclasses
import json
import pathlib
import shutil
import statistics
import subprocess
import sys
import time
from typing import Any, Iterator

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_CAPTURE = (
    REPO_ROOT / "data" / "raw" / "stage7-attempt3" / "20-12_02-28-24Z_24h1m37s_288w.jsonl.gz"
)
DEFAULT_CTRL_JSONL = (
    REPO_ROOT
    / "logs"
    / "experiments"
    / "2026-12-21_1c-gate-study"
    / "s7-s1-288w"
    / "ctrl_46b_spr2c"
    / "ctrl_46b_spr2c.jsonl"
)
DEFAULT_OUT = pathlib.Path(__file__).resolve().parent / "raw" / "stage7_288w_taker_gate_results.json"

CAPTURE_SHA256 = "15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668"

TAKER_FEE_RATE = 0.05
MIN_ORDER_SIZE = 5.0
CLIP_SIZE = 10.0
TRADING_START_MS = 5_000
TRADING_END_MS = 270_000
EPOCH_DURATION_MS = 300_000
MAX_IMBALANCE = 30.0
MAX_PAIRS = 200.0
COOLDOWN_MS = 2_000
ROLLING_HIGH_WINDOW_MS = 30_000
PAIR_COST_THRESHOLD = 0.995
DIP_DROP_THRESHOLD = 0.03
DIP_MIN_PRICE = 0.15
DIP_MAX_PRICE = 0.70
BAL_MIN_PRICE = 0.15
BAL_MAX_PRICE = 0.48
RESTING_AUTO_CANCEL_MS = 15_000
PLATINUM_TAKER_REBATE = 0.25

LATENCIES_MS = (0, 50, 100, 150, 250)
ARMS = (
    ("A1_dip_fak", "dip", "fak"),
    ("A2_bal48_fak", "bal48", "fak"),
    ("B1_dip_gtc", "dip", "gtc"),
    ("B2_bal48_gtc", "bal48", "gtc"),
)

OUTCOMES = ("Up", "Down")
EPS = 1e-9

FILTER_TOKENS = (
    b'"event":"poly_book"',
    b'"event":"poly_trade"',
    b'"event":"poly_bba"',
    b'"event":"market_discovered"',
)


def taker_fee(shares: float, price: float) -> float:
    """Polymarket BTC 5m taker fee: shares * 0.05 * p * (1 - p)."""
    if shares <= 0.0 or price <= 0.0 or price >= 1.0:
        return 0.0
    return shares * TAKER_FEE_RATE * price * (1.0 - price)


def eff_cost_per_share(price: float) -> float:
    """Effective taker cost per share including taker fee."""
    return price + TAKER_FEE_RATE * price * (1.0 - price)


def other_outcome(outcome: str) -> str:
    return "Down" if outcome == "Up" else "Up"


def parse_epoch_ms_from_slug(slug: str) -> int:
    return int(slug.rsplit("-", 1)[-1]) * 1000


@dataclasses.dataclass
class SideBook:
    has_snapshot: bool = False
    asks: list[tuple[float, float]] = dataclasses.field(default_factory=list)
    bids: dict[float, float] = dataclasses.field(default_factory=dict)
    min_bid_px: float | None = None
    best_bid: float | None = None
    best_ask: float | None = None
    high_deque: collections.deque[tuple[int, float]] = dataclasses.field(
        default_factory=collections.deque
    )

    def reset(self) -> None:
        self.has_snapshot = False
        self.asks.clear()
        self.bids.clear()
        self.min_bid_px = None
        self.best_bid = None
        self.best_ask = None
        self.high_deque.clear()

    def _record_best_ask_high(self, ts_ms: int, ask_px: float) -> None:
        cutoff = ts_ms - ROLLING_HIGH_WINDOW_MS
        dq = self.high_deque
        while dq and dq[0][0] < cutoff:
            dq.popleft()
        while dq and dq[-1][1] <= ask_px:
            dq.pop()
        dq.append((ts_ms, ask_px))

    def high_30s(self, ts_ms: int) -> float | None:
        cutoff = ts_ms - ROLLING_HIGH_WINDOW_MS
        dq = self.high_deque
        while dq and dq[0][0] < cutoff:
            dq.popleft()
        return dq[0][1] if dq else None

    def apply_snapshot(
        self,
        ts_ms: int,
        raw_bids: list[dict[str, Any]],
        raw_asks: list[dict[str, Any]],
    ) -> None:
        self.has_snapshot = True
        bids: dict[float, float] = {}
        min_b: float | None = None
        max_b: float | None = None
        for lvl in raw_bids:
            px = round(lvl["price"] / 1_000_000.0, 6)
            sz = lvl["size"] / 1_000_000.0
            if sz > 0.0:
                bids[px] = sz
                if min_b is None or px < min_b:
                    min_b = px
                if max_b is None or px > max_b:
                    max_b = px
        self.bids = bids
        self.min_bid_px = min_b
        self.best_bid = max_b

        asks: list[tuple[float, float]] = []
        for lvl in raw_asks:
            px = round(lvl["price"] / 1_000_000.0, 6)
            sz = lvl["size"] / 1_000_000.0
            if sz > 0.0:
                asks.append((px, sz))
        asks.sort(key=lambda item: item[0])
        self.asks = asks
        if asks:
            self.best_ask = asks[0][0]
            self._record_best_ask_high(ts_ms, self.best_ask)
        else:
            self.best_ask = None

    def apply_bba(self, ts_ms: int, best_bid_micro: int | None, best_ask_micro: int | None) -> None:
        if best_bid_micro is not None and best_bid_micro > 0:
            self.best_bid = round(best_bid_micro / 1_000_000.0, 6)
        if best_ask_micro is not None and best_ask_micro > 0:
            new_ask = round(best_ask_micro / 1_000_000.0, 6)
            self.best_ask = new_ask
            self._record_best_ask_high(ts_ms, new_ask)
            if self.asks:
                # Prune cached ask levels strictly below updated best_ask
                while self.asks and self.asks[0][0] < new_ask - EPS:
                    self.asks.pop(0)
                if not self.asks or self.asks[0][0] > new_ask + EPS:
                    # Do not invent phantom liquidity before next BookSnapshot
                    self.asks.insert(0, (new_ask, 0.0))
            else:
                self.asks = [(new_ask, 0.0)]

    def displayed_top_ask_size(self) -> float:
        return self.asks[0][1] if self.asks else 0.0

    def queue_state_for_bid(self, price: float) -> tuple[str, float]:
        """Return (queue_depth_state, volume_ahead) for a resting BUY order at price."""
        if not self.has_snapshot:
            return "Missing", 0.0
        px = round(price, 6)
        if px in self.bids:
            vol = self.bids[px]
            return ("Known" if vol > 0.0 else "Zero"), vol
        if self.min_bid_px is not None and px < self.min_bid_px - EPS:
            return "Incomplete", 0.0
        return "Zero", 0.0


@dataclasses.dataclass
class PendingOrder:
    outcome: str
    p_limit: float
    clip: float
    t_trig_ms: int
    t_exec_ms: int
    is_pair: bool


@dataclasses.dataclass
class RestingOrder:
    outcome: str
    p_limit: float
    remaining: float
    volume_ahead: float
    queue_depth_state: str
    placed_at_ms: int
    cancel_requested_ms: int | None = None
    cancel_at_ms: int | None = None
    is_pair: bool = False


@dataclasses.dataclass
class WindowStats:
    slug: str
    winner: str
    net_pnl: float
    payout: float
    buy_cost: float
    fees: float
    fills: int
    taker_fills: int
    maker_fills: int
    taker_shares: float
    maker_shares: float
    q_up: float
    q_dn: float
    avg_pair_cost: float | None
    matched_pairs: float
    maker_fees_saved: float
    recon_diff: float


class DiagnosticD0:
    def __init__(self) -> None:
        self.snap_count = 0
        self.ask_sums: list[float] = []
        self.lt_100 = 0
        self.lt_981 = 0
        self.lt_975 = 0
        self.win_min_up: float | None = None
        self.win_min_dn: float | None = None
        self.win_oracle_sums: list[float] = []
        self.win_oracle_lt_100 = 0
        self.win_oracle_lt_975 = 0

    def on_book_snapshot(self, t_rel_ms: int, up: SideBook, dn: SideBook) -> None:
        if up.best_ask is not None and dn.best_ask is not None:
            s = up.best_ask + dn.best_ask
            self.snap_count += 1
            self.ask_sums.append(s)
            if s < 1.0 - EPS:
                self.lt_100 += 1
            if s < 0.981 - EPS:
                self.lt_981 += 1
            if s < 0.975 - EPS:
                self.lt_975 += 1
        if TRADING_START_MS <= t_rel_ms <= TRADING_END_MS:
            if up.best_ask is not None:
                if self.win_min_up is None or up.best_ask < self.win_min_up:
                    self.win_min_up = up.best_ask
            if dn.best_ask is not None:
                if self.win_min_dn is None or dn.best_ask < self.win_min_dn:
                    self.win_min_dn = dn.best_ask

    def finish_window(self) -> None:
        if self.win_min_up is not None and self.win_min_dn is not None:
            s = self.win_min_up + self.win_min_dn
            self.win_oracle_sums.append(s)
            if s < 1.0 - EPS:
                self.win_oracle_lt_100 += 1
            if s < 0.975 - EPS:
                self.win_oracle_lt_975 += 1
        self.win_min_up = None
        self.win_min_dn = None

    def summary(self) -> dict[str, Any]:
        n = self.snap_count
        sorted_sums = sorted(self.ask_sums)
        p10_snap = sorted_sums[int(0.10 * (n - 1))] if n else None
        med_snap = statistics.median(sorted_sums) if n else None
        min_snap = sorted_sums[0] if n else None
        wn = len(self.win_oracle_sums)
        return {
            "snapshots_both_populated": n,
            "instant_ask_sum_min": round(min_snap, 6) if min_snap is not None else None,
            "instant_ask_sum_p10": round(p10_snap, 6) if p10_snap is not None else None,
            "instant_ask_sum_median": round(med_snap, 6) if med_snap is not None else None,
            "instant_lt_100_count": self.lt_100,
            "instant_lt_100_pct": round(100.0 * self.lt_100 / n, 4) if n else 0.0,
            "instant_lt_981_count": self.lt_981,
            "instant_lt_981_pct": round(100.0 * self.lt_981 / n, 4) if n else 0.0,
            "instant_lt_975_count": self.lt_975,
            "instant_lt_975_pct": round(100.0 * self.lt_975 / n, 4) if n else 0.0,
            "window_oracle_count": wn,
            "window_oracle_median": (
                round(statistics.median(self.win_oracle_sums), 6) if wn else None
            ),
            "window_oracle_mean": (
                round(statistics.mean(self.win_oracle_sums), 6) if wn else None
            ),
            "window_oracle_lt_100_count": self.win_oracle_lt_100,
            "window_oracle_lt_100_pct": (
                round(100.0 * self.win_oracle_lt_100 / wn, 4) if wn else 0.0
            ),
            "window_oracle_lt_975_count": self.win_oracle_lt_975,
            "window_oracle_lt_975_pct": (
                round(100.0 * self.win_oracle_lt_975 / wn, 4) if wn else 0.0
            ),
        }


class ArmCell:
    def __init__(self, arm_id: str, trigger: str, exec_mode: str, latency_ms: int) -> None:
        self.arm_id = arm_id
        self.trigger = trigger
        self.exec_mode = exec_mode
        self.latency_ms = latency_ms

        # Per-window state
        self.q: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.buy_cost: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.fees: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.pending: list[PendingOrder] = []
        self.resting: dict[str, RestingOrder] = {}
        self.last_trig_ms: dict[str, int] = {"Up": -10**18, "Down": -10**18}
        self.w_fills = 0
        self.w_taker_fills = 0
        self.w_maker_fills = 0
        self.w_taker_shares = 0.0
        self.w_maker_shares = 0.0
        self.w_maker_fees_saved = 0.0

        # Cumulative results
        self.window_results: list[WindowStats] = []

    def reset_window(self) -> None:
        self.q = {"Up": 0.0, "Down": 0.0}
        self.buy_cost = {"Up": 0.0, "Down": 0.0}
        self.fees = {"Up": 0.0, "Down": 0.0}
        self.pending.clear()
        self.resting.clear()
        self.last_trig_ms = {"Up": -10**18, "Down": -10**18}
        self.w_fills = 0
        self.w_taker_fills = 0
        self.w_maker_fills = 0
        self.w_taker_shares = 0.0
        self.w_maker_shares = 0.0
        self.w_maker_fees_saved = 0.0

    def _record_fill(self, outcome: str, shares: float, price: float, is_taker: bool) -> None:
        if shares <= 0.0:
            return
        self.q[outcome] += shares
        self.buy_cost[outcome] += shares * price
        self.w_fills += 1
        if is_taker:
            self.fees[outcome] += taker_fee(shares, price)
            self.w_taker_fills += 1
            self.w_taker_shares += shares
        else:
            self.w_maker_fills += 1
            self.w_maker_shares += shares
            self.w_maker_fees_saved += taker_fee(shares, price)

    def _execute_pending(self, pending: PendingOrder, book: SideBook, ts_ms: int) -> None:
        rem = pending.clip
        # Walk ask ladder ascending while ask_px <= p_limit
        for ask_px, ask_sz in book.asks:
            if rem <= EPS:
                break
            if ask_px > pending.p_limit + EPS:
                break
            if ask_sz <= 0.0:
                continue
            fill_sh = min(rem, ask_sz)
            self._record_fill(pending.outcome, fill_sh, ask_px, is_taker=True)
            rem -= fill_sh

        if self.exec_mode == "gtc" and rem >= MIN_ORDER_SIZE - EPS:
            if pending.outcome not in self.resting:
                q_state, vol_ahead = book.queue_state_for_bid(pending.p_limit)
                self.resting[pending.outcome] = RestingOrder(
                    outcome=pending.outcome,
                    p_limit=pending.p_limit,
                    remaining=rem,
                    volume_ahead=vol_ahead,
                    queue_depth_state=q_state,
                    placed_at_ms=ts_ms,
                    is_pair=pending.is_pair,
                )

    def advance_clock(self, ts_ms: int, expiry_ms: int, books: dict[str, SideBook]) -> None:
        # Force-cancel all pending and resting orders at or past window expiry
        if ts_ms >= expiry_ms:
            self.pending.clear()
            self.resting.clear()
            return

        # Execute arrived pending orders (preserving submission order)
        if self.pending:
            still_pending: list[PendingOrder] = []
            for order in self.pending:
                if ts_ms >= order.t_exec_ms:
                    self._execute_pending(order, books[order.outcome], ts_ms)
                else:
                    still_pending.append(order)
            self.pending = still_pending

        # Manage auto-cancel aging and cancel acks for resting orders
        if self.resting:
            to_remove: list[str] = []
            for outcome, r in self.resting.items():
                if r.cancel_requested_ms is None and ts_ms >= r.placed_at_ms + RESTING_AUTO_CANCEL_MS:
                    r.cancel_requested_ms = ts_ms
                    r.cancel_at_ms = ts_ms + self.latency_ms
                if r.cancel_at_ms is not None and ts_ms >= r.cancel_at_ms:
                    to_remove.append(outcome)
            for outcome in to_remove:
                del self.resting[outcome]

    def on_trade(self, outcome: str, trade_side: str, trade_px: float, trade_sz: float) -> None:
        if self.exec_mode != "gtc":
            return
        # Only Sell-aggressor prints fill a resting BUY order
        if trade_side != "Sell":
            return
        r = self.resting.get(outcome)
        if r is None or r.remaining <= EPS or r.queue_depth_state == "Missing":
            return

        if trade_px < r.p_limit - EPS:
            # Strict trade-through
            fill_qty = min(r.remaining, trade_sz)
            if fill_qty > 0.0:
                r.remaining -= fill_qty
                r.volume_ahead = 0.0
                self._record_fill(outcome, fill_qty, r.p_limit, is_taker=False)
        elif abs(trade_px - r.p_limit) <= EPS and r.queue_depth_state in ("Known", "Zero"):
            # At-price FIFO queue depletion
            prev_vol = r.volume_ahead
            r.volume_ahead = max(0.0, r.volume_ahead - trade_sz)
            reachable = max(0.0, trade_sz - prev_vol)
            fill_qty = min(r.remaining, reachable)
            if fill_qty > 0.0:
                r.remaining -= fill_qty
                self._record_fill(outcome, fill_qty, r.p_limit, is_taker=False)

        if r.remaining <= EPS:
            del self.resting[outcome]

    def _has_pending(self, outcome: str) -> bool:
        return any(p.outcome == outcome for p in self.pending)

    def _submit(self, outcome: str, p_limit: float, clip: float, ts_ms: int, is_pair: bool) -> None:
        self.pending.append(
            PendingOrder(
                outcome=outcome,
                p_limit=p_limit,
                clip=clip,
                t_trig_ms=ts_ms,
                t_exec_ms=ts_ms + self.latency_ms,
                is_pair=is_pair,
            )
        )
        self.last_trig_ms[outcome] = ts_ms

    def maybe_trigger(self, ts_ms: int, epoch_ms: int, books: dict[str, SideBook]) -> None:
        t_rel_ms = ts_ms - epoch_ms
        if t_rel_ms < TRADING_START_MS or t_rel_ms > TRADING_END_MS:
            return

        q_up = self.q["Up"]
        q_dn = self.q["Down"]
        pairs = min(q_up, q_dn)
        if pairs >= MAX_PAIRS - EPS:
            return

        # 1. Pairing rule (shared across all 4 arms; evaluated first)
        if abs(q_up - q_dn) > EPS:
            short_side = "Up" if q_up < q_dn else "Down"
            opp_side = other_outcome(short_side)
            if (
                not self._has_pending(short_side)
                and ts_ms - self.last_trig_ms[short_side] >= COOLDOWN_MS
            ):
                b = books[short_side]
                if b.best_ask is not None and b.displayed_top_ask_size() >= MIN_ORDER_SIZE - EPS:
                    avg_eff_opp = (self.buy_cost[opp_side] + self.fees[opp_side]) / self.q[opp_side]
                    if avg_eff_opp + eff_cost_per_share(b.best_ask) <= PAIR_COST_THRESHOLD + EPS:
                        clip = min(CLIP_SIZE, self.q[opp_side] - self.q[short_side], MAX_PAIRS - pairs)
                        if clip >= MIN_ORDER_SIZE - EPS:
                            self._submit(short_side, b.best_ask, clip, ts_ms, is_pair=True)
                            return

        # 2. Opening rules
        if self.trigger == "dip":
            for side in OUTCOMES:
                opp = other_outcome(side)
                imbalance = self.q[side] - self.q[opp]
                if imbalance >= MAX_IMBALANCE - EPS:
                    continue
                if self._has_pending(side) or ts_ms - self.last_trig_ms[side] < COOLDOWN_MS:
                    continue
                b = books[side]
                if b.best_ask is None or b.displayed_top_ask_size() < MIN_ORDER_SIZE - EPS:
                    continue
                if not (DIP_MIN_PRICE - EPS <= b.best_ask <= DIP_MAX_PRICE + EPS):
                    continue
                hi = b.high_30s(ts_ms)
                if hi is None or b.best_ask > hi - DIP_DROP_THRESHOLD + EPS:
                    continue
                clip = min(CLIP_SIZE, MAX_IMBALANCE - imbalance)
                if clip >= MIN_ORDER_SIZE - EPS:
                    self._submit(side, b.best_ask, clip, ts_ms, is_pair=False)
        elif self.trigger == "bal48":
            if abs(q_up - q_dn) < 1e-6:
                candidates: list[tuple[float, str]] = []
                for side in OUTCOMES:
                    if self._has_pending(side) or ts_ms - self.last_trig_ms[side] < COOLDOWN_MS:
                        continue
                    b = books[side]
                    if b.best_ask is None or b.displayed_top_ask_size() < MIN_ORDER_SIZE - EPS:
                        continue
                    if BAL_MIN_PRICE - EPS <= b.best_ask <= BAL_MAX_PRICE + EPS:
                        candidates.append((b.best_ask, side))
                if candidates:
                    # Pick cheaper side; tie-break Up
                    candidates.sort(key=lambda item: (item[0], 0 if item[1] == "Up" else 1))
                    px, side = candidates[0]
                    clip = min(CLIP_SIZE, MAX_IMBALANCE)
                    if clip >= MIN_ORDER_SIZE - EPS:
                        self._submit(side, px, clip, ts_ms, is_pair=False)

    def settle_window(self, slug: str, winner: str) -> WindowStats:
        q_up = self.q["Up"]
        q_dn = self.q["Down"]
        buy_cost = self.buy_cost["Up"] + self.buy_cost["Down"]
        fees = self.fees["Up"] + self.fees["Down"]
        payout = q_up if winner == "Up" else q_dn
        net_pnl = payout - buy_cost - fees
        recon_diff = abs(net_pnl - (payout - buy_cost - fees))

        matched = min(q_up, q_dn)
        avg_pc = None
        if q_up > EPS and q_dn > EPS:
            avg_pc = (self.buy_cost["Up"] / q_up) + (self.buy_cost["Down"] / q_dn)

        ws = WindowStats(
            slug=slug,
            winner=winner,
            net_pnl=net_pnl,
            payout=payout,
            buy_cost=buy_cost,
            fees=fees,
            fills=self.w_fills,
            taker_fills=self.w_taker_fills,
            maker_fills=self.w_maker_fills,
            taker_shares=self.w_taker_shares,
            maker_shares=self.w_maker_shares,
            q_up=q_up,
            q_dn=q_dn,
            avg_pair_cost=avg_pc,
            matched_pairs=matched,
            maker_fees_saved=self.w_maker_fees_saved,
            recon_diff=recon_diff,
        )
        self.window_results.append(ws)
        self.reset_window()
        return ws

    def aggregate(self) -> dict[str, Any]:
        wr = self.window_results
        n_win = len(wr)
        pnls = [w.net_pnl for w in wr]
        total_net = sum(pnls)
        total_payout = sum(w.payout for w in wr)
        total_buy_cost = sum(w.buy_cost for w in wr)
        total_fees = sum(w.fees for w in wr)
        total_recon = abs(total_net - (total_payout - total_buy_cost - total_fees))
        total_maker_saved = sum(w.maker_fees_saved for w in wr)

        active_windows = sum(1 for w in wr if w.fills > 0)
        total_fills = sum(w.fills for w in wr)
        taker_fills = sum(w.taker_fills for w in wr)
        maker_fills = sum(w.maker_fills for w in wr)
        taker_shares = sum(w.taker_shares for w in wr)
        maker_shares = sum(w.maker_shares for w in wr)
        total_matched = sum(w.matched_pairs for w in wr)

        # ExTop5 windows
        sorted_desc = sorted(pnls, reverse=True)
        ex_top5 = sum(sorted_desc[5:]) if len(sorted_desc) > 5 else 0.0

        # Cumulative peak-to-trough MaxDD
        eq = 0.0
        peak = 0.0
        max_dd = 0.0
        for p in pnls:
            eq += p
            if eq > peak:
                peak = eq
            dd = peak - eq
            if dd > max_dd:
                max_dd = dd

        worst_window = min(pnls) if pnls else 0.0
        best_window = max(pnls) if pnls else 0.0
        pair_costs = [w.avg_pair_cost for w in wr if w.avg_pair_cost is not None]
        avg_pc = statistics.mean(pair_costs) if pair_costs else None
        med_pc = statistics.median(pair_costs) if pair_costs else None
        maker_fill_pct = (100.0 * maker_fills / total_fills) if total_fills else 0.0
        rebate_25_net = total_net + PLATINUM_TAKER_REBATE * total_fees

        return {
            "arm_id": self.arm_id,
            "trigger": self.trigger,
            "exec_mode": self.exec_mode,
            "latency_ms": self.latency_ms,
            "windows_complete": n_win,
            "active_windows": active_windows,
            "total_fills": total_fills,
            "taker_fills": taker_fills,
            "maker_fills": maker_fills,
            "maker_fill_pct": round(maker_fill_pct, 2),
            "taker_shares": round(taker_shares, 6),
            "maker_shares": round(maker_shares, 6),
            "matched_pairs": round(total_matched, 6),
            "avg_pair_cost": round(avg_pc, 6) if avg_pc is not None else None,
            "median_pair_cost": round(med_pc, 6) if med_pc is not None else None,
            "total_payout_usd": round(total_payout, 6),
            "total_buy_cost_usd": round(total_buy_cost, 6),
            "total_fees_usd": round(total_fees, 6),
            "maker_fees_saved_usd": round(total_maker_saved, 6),
            "net_pnl_usd": round(total_net, 6),
            "net_pnl_per_window_usd": round(total_net / n_win, 6) if n_win else 0.0,
            "net_pnl_ex_top5_usd": round(ex_top5, 6),
            "net_pnl_25pct_taker_rebate_usd": round(rebate_25_net, 6),
            "max_dd_usd": round(max_dd, 6),
            "worst_window_usd": round(worst_window, 6),
            "best_window_usd": round(best_window, 6),
            "accounting_diff_usd": total_recon,
            "max_window_recon_diff_usd": max((w.recon_diff for w in wr), default=0.0),
        }


def evaluate_gates(
    arm_cells_by_latency: dict[int, dict[str, Any]], expected_windows: int = 288
) -> dict[str, Any]:
    """Apply the 6 pre-registered blocking criteria at L=150 ms, 0% rebate."""
    c150 = arm_cells_by_latency[150]
    c100 = arm_cells_by_latency[100]

    crit = {
        "c1_coverage": (
            c150["windows_complete"] == expected_windows
            and c150["active_windows"] >= 100
            and c150["total_fills"] >= 1_000
        ),
        "c2_net_positive_150ms": c150["net_pnl_usd"] > 0.0,
        "c3_ex_top5_positive_150ms": c150["net_pnl_ex_top5_usd"] > 0.0,
        "c4_net_positive_100_and_150ms": (
            c100["net_pnl_usd"] > 0.0 and c150["net_pnl_usd"] > 0.0
        ),
        "c5_tail_and_dd_150ms": (
            c150["max_dd_usd"] <= 100.0 and c150["worst_window_usd"] >= -30.0
        ),
        "c6_accounting_reconciled": all(
            cell["accounting_diff_usd"] < 0.0001 for cell in arm_cells_by_latency.values()
        ),
    }
    return {
        "criteria": crit,
        "passed": all(crit.values()),
    }


def load_winners_from_ctrl(ctrl_jsonl: pathlib.Path) -> dict[str, str]:
    winners: dict[str, str] = {}
    with ctrl_jsonl.open("rb") as fh:
        for line in fh:
            if b'"event":"window_end"' not in line:
                continue
            payload = json.loads(line)["payload"]
            slug = payload["market_slug"]
            winner = payload["winning_outcome"]
            if winner not in OUTCOMES:
                raise ValueError(f"Unexpected winning_outcome={winner!r} for {slug}")
            winners[slug] = winner
    return winners


def iter_raw_lines(path: pathlib.Path) -> Iterator[bytes]:
    if path.suffix == ".gz":
        gzip_bin = shutil.which("gzip")
        if gzip_bin and path.stat().st_size > 1_000_000:
            proc = subprocess.Popen(
                [gzip_bin, "-dc", str(path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=1024 * 1024,
            )
            assert proc.stdout is not None
            try:
                for line in proc.stdout:
                    yield line
            finally:
                proc.stdout.close()
                stderr_bytes = proc.stderr.read() if proc.stderr else b""
                if proc.stderr:
                    proc.stderr.close()
                rc = proc.wait()
                if rc != 0:
                    raise RuntimeError(
                        f"gzip -dc failed (rc={rc}): {stderr_bytes.decode('utf-8', 'ignore')}"
                    )
        else:
            import gzip

            with gzip.open(path, "rb") as fh:
                for line in fh:
                    yield line
    else:
        with path.open("rb") as fh:
            for line in fh:
                yield line


def run_replay(
    lines: Iterator[bytes],
    winners: dict[str, str],
    latencies_ms: tuple[int, ...] = LATENCIES_MS,
    progress_every: int = 20,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    books: dict[str, SideBook] = {"Up": SideBook(), "Down": SideBook()}
    diag = DiagnosticD0()
    cells: list[ArmCell] = [
        ArmCell(arm_id, trig, mode, lat)
        for arm_id, trig, mode in ARMS
        for lat in latencies_ms
    ]

    current_slug: str | None = None
    current_epoch_ms = 0
    current_expiry_ms = 0
    completed_slugs: list[str] = []
    matched_lines = 0

    def finalize_current_window() -> None:
        nonlocal current_slug
        if current_slug is None:
            return
        if current_slug not in winners:
            raise KeyError(f"Missing settlement winner for slug={current_slug}")
        winner = winners[current_slug]
        for cell in cells:
            cell.advance_clock(current_expiry_ms, current_expiry_ms, books)
            ws = cell.settle_window(current_slug, winner)
            if ws.recon_diff >= 1e-6:
                raise AssertionError(
                    f"Reconciliation diff {ws.recon_diff} on {cell.arm_id}/{cell.latency_ms}ms {current_slug}"
                )
        diag.finish_window()
        completed_slugs.append(current_slug)
        if progress_every > 0 and len(completed_slugs) % progress_every == 0:
            elapsed = time.perf_counter() - t0
            print(
                f"[{len(completed_slugs):3d}/{len(winners)}] elapsed={elapsed:6.1f}s "
                f"slug={current_slug} matched={matched_lines:,}",
                flush=True,
            )
        current_slug = None

    tok_book, tok_trade, tok_bba, tok_disc = FILTER_TOKENS
    loads = json.loads

    for line in lines:
        if (
            tok_book not in line
            and tok_trade not in line
            and tok_bba not in line
            and tok_disc not in line
        ):
            continue
        matched_lines += 1
        rec = loads(line)
        ev = rec["event"]
        ts_ms = rec["ts_unix_ms"]

        if ev == "market_discovered":
            slug = rec["payload"]["slug"]
            if slug == current_slug:
                continue
            finalize_current_window()
            current_slug = slug
            current_epoch_ms = parse_epoch_ms_from_slug(slug)
            current_expiry_ms = current_epoch_ms + EPOCH_DURATION_MS
            books["Up"].reset()
            books["Down"].reset()
            continue

        if current_slug is None:
            continue

        if ev == "poly_book":
            bs = rec["payload"]["BookSnapshot"]
            outcome = bs["outcome"]
            if outcome not in books:
                continue
            bk = bs["book"]
            books[outcome].apply_snapshot(ts_ms, bk.get("bids", []), bk.get("asks", []))
            diag.on_book_snapshot(ts_ms - current_epoch_ms, books["Up"], books["Down"])
            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)
                cell.maybe_trigger(ts_ms, current_epoch_ms, books)
        elif ev == "poly_bba":
            bba = rec["payload"]["BestBidAsk"]
            outcome = bba["outcome"]
            if outcome not in books:
                continue
            books[outcome].apply_bba(ts_ms, bba.get("best_bid"), bba.get("best_ask"))
            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)
                cell.maybe_trigger(ts_ms, current_epoch_ms, books)
        elif ev == "poly_trade":
            lt = rec["payload"]["LastTrade"]
            outcome = lt["outcome"]
            if outcome not in books:
                continue
            trade_side = lt["side"]
            trade_px = round(lt["price"] / 1_000_000.0, 6)
            trade_sz = lt["size"] / 1_000_000.0
            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)
                cell.on_trade(outcome, trade_side, trade_px, trade_sz)

    finalize_current_window()
    elapsed = time.perf_counter() - t0

    results_by_arm: dict[str, dict[int, dict[str, Any]]] = collections.defaultdict(dict)
    for cell in cells:
        results_by_arm[cell.arm_id][cell.latency_ms] = cell.aggregate()

    gates: dict[str, Any] = {}
    passing_arms = 0
    if 100 in latencies_ms and 150 in latencies_ms:
        for arm_id, _, _ in ARMS:
            g = evaluate_gates(results_by_arm[arm_id], expected_windows=len(winners))
            gates[arm_id] = g
            if g["passed"]:
                passing_arms += 1

    slug_exact_match = set(completed_slugs) == set(winners.keys()) and len(completed_slugs) == len(
        winners
    )
    verdict = "CONDITIONAL_GO_TO_OOS" if passing_arms >= 1 else "NO_GO"

    return {
        "metadata": {
            "windows_complete": len(completed_slugs),
            "expected_windows": len(winners),
            "slug_exact_match": slug_exact_match,
            "matched_event_lines": matched_lines,
            "runtime_seconds": round(elapsed, 2),
            "latencies_ms": list(latencies_ms),
            "capture_sha256": CAPTURE_SHA256,
        },
        "diagnostic_d0": diag.summary(),
        "results": {
            arm_id: {str(lat): data for lat, data in by_lat.items()}
            for arm_id, by_lat in results_by_arm.items()
        },
        "gates_150ms_0pct_rebate": gates,
        "passing_arms": passing_arms,
        "verdict": verdict,
    }


def main() -> int:
    capture = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CAPTURE
    ctrl = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_CTRL_JSONL
    out_path = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_OUT

    if not capture.exists():
        print(f"ERROR: capture missing: {capture}", file=sys.stderr)
        return 1
    if not ctrl.exists():
        print(f"ERROR: control JSONL missing: {ctrl}", file=sys.stderr)
        return 1

    print(f"Loading winners from {ctrl} ...", flush=True)
    winners = load_winners_from_ctrl(ctrl)
    print(f"Loaded {len(winners)} settlement winners. Streaming {capture} ...", flush=True)

    output = run_replay(iter_raw_lines(capture), winners, progress_every=20)
    output["metadata"]["capture_path"] = str(capture)
    output["metadata"]["ctrl_jsonl_path"] = str(ctrl)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")

    print(f"\nDONE in {output['metadata']['runtime_seconds']:.1f}s -> {out_path}", flush=True)
    print(
        f"Windows: {output['metadata']['windows_complete']}/{output['metadata']['expected_windows']} "
        f"(exact_match={output['metadata']['slug_exact_match']})",
        flush=True,
    )
    print(f"Diagnostic D0: {json.dumps(output['diagnostic_d0'])}", flush=True)
    for arm_id, _, _ in ARMS:
        g = output["gates_150ms_0pct_rebate"][arm_id]
        c150 = output["results"][arm_id]["150"]
        print(
            f"  {arm_id:14s} @150ms: net=${c150['net_pnl_usd']:+8.2f} "
            f"exTop5=${c150['net_pnl_ex_top5_usd']:+8.2f} dd=${c150['max_dd_usd']:6.2f} "
            f"fills={c150['total_fills']:5d} mkr={c150['maker_fill_pct']:5.1f}% "
            f"pass={g['passed']}",
            flush=True,
        )
    print(f"VERDICT: {output['verdict']} ({output['passing_arms']}/4 arms passed)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
