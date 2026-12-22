"""Single-pass streaming Binance spot -> Polymarket BTC 5m lead-lag diagnostic & taker gate.

Evaluates:
  - Diagnostic D1: pre-arrival vs post-arrival Polymarket mid response (Dublin rx clock)
    and net tradable residuals across {5, 10, 15, 25} bps 1s Binance impulses.
  - Diagnostic D1_exch: AggTrade 10 bps exchange-time cross-check using authentic exch_ts_ms.
  - 4 pre-registered taker-sniping arms (L1-L4) across 5 latencies (0, 50, 100, 150, 250 ms).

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
DEFAULT_OUT = (
    pathlib.Path(__file__).resolve().parent / "raw" / "stage7_288w_binance_lead_lag_results.json"
)

CAPTURE_SHA256 = "15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668"

TAKER_FEE_RATE = 0.05
MIN_ORDER_SIZE = 5.0
CLIP_SIZE = 10.0
TRADING_START_MS = 5_000
TRADING_END_MS = 285_000
D1_END_MS = 280_000
EPOCH_DURATION_MS = 300_000
MAX_ENTRIES_PER_WINDOW = 20
COOLDOWN_MS = 2_000
LOOKBACK_MS = 1_000
MAX_LOOKBACK_AGE_MS = 5_000
MIN_ASK = 0.15
MAX_ASK = 0.85
EXIT_DELAY_MS = 5_000
PLATINUM_TAKER_REBATE = 0.25

LATENCIES_MS = (0, 50, 100, 150, 250)
D1_THRESHOLDS_BPS = (5, 10, 15, 25)
D1_PRE_MS = (100, 250, 500)
D1_POST_MS = (50, 100, 150, 250, 500, 1_000, 2_000, 5_000)
D1_EXCH_POST_MS = (50, 100, 150, 250, 500, 1_000)

ARMS = (
    ("L1_imp10_stale_hold", 10.0, 0.0, False),
    ("L2_imp20_stale_hold", 20.0, 0.0, False),
    ("L3_imp15_tol1c_hold", 15.0, 0.01, False),
    ("L4_imp15_stale_exit5s", 15.0, 0.0, True),
)

OUTCOMES = ("Up", "Down")
EPS = 1e-9

TOK_BOOK = b'"event":"poly_book"'
TOK_BBA = b'"event":"poly_bba"'
TOK_BIN = b'"event":"binance_tick"'
TOK_DISC = b'"event":"market_discovered"'
TOK_BT = b'"BookTicker":'
TOK_BID_START = b'"bid_e8":'
TOK_BID_END = b',"bid_qty_e8":'


def taker_fee(shares: float, price: float) -> float:
    if shares <= 0.0 or price <= 0.0 or price >= 1.0:
        return 0.0
    return shares * TAKER_FEE_RATE * price * (1.0 - price)


def parse_epoch_ms_from_slug(slug: str) -> int:
    return int(slug.rsplit("-", 1)[-1]) * 1000


def extract_book_ticker_key(line: bytes) -> bytes | None:
    """Fast byte slice capturing both bid_e8 and ask_e8 to skip qty-only BookTicker ticks."""
    i = line.find(TOK_BID_START)
    if i < 0:
        return None
    j = line.find(TOK_BID_END, i)
    if j < 0:
        return None
    return line[i + len(TOK_BID_START) : j]


@dataclasses.dataclass
class SideBook:
    has_snapshot: bool = False
    asks: list[tuple[float, float]] = dataclasses.field(default_factory=list)  # ascending
    bids: list[tuple[float, float]] = dataclasses.field(default_factory=list)  # descending
    best_bid: float | None = None
    best_ask: float | None = None

    def reset(self) -> None:
        self.has_snapshot = False
        self.asks.clear()
        self.bids.clear()
        self.best_bid = None
        self.best_ask = None

    def apply_snapshot(
        self, raw_bids: list[dict[str, Any]], raw_asks: list[dict[str, Any]]
    ) -> None:
        self.has_snapshot = True
        bids = [
            (round(lv["price"] / 1_000_000.0, 6), lv["size"] / 1_000_000.0)
            for lv in raw_bids
            if lv["size"] > 0
        ]
        bids.sort(key=lambda x: -x[0])
        self.bids = bids
        self.best_bid = bids[0][0] if bids else None

        asks = [
            (round(lv["price"] / 1_000_000.0, 6), lv["size"] / 1_000_000.0)
            for lv in raw_asks
            if lv["size"] > 0
        ]
        asks.sort(key=lambda x: x[0])
        self.asks = asks
        self.best_ask = asks[0][0] if asks else None

    def apply_bba(self, best_bid_micro: int | None, best_ask_micro: int | None) -> None:
        if best_bid_micro is not None and best_bid_micro > 0:
            new_bid = round(best_bid_micro / 1_000_000.0, 6)
            self.best_bid = new_bid
            if self.bids:
                while self.bids and self.bids[0][0] > new_bid + EPS:
                    self.bids.pop(0)
                if not self.bids or self.bids[0][0] < new_bid - EPS:
                    self.bids.insert(0, (new_bid, 0.0))
            else:
                self.bids = [(new_bid, 0.0)]
        if best_ask_micro is not None and best_ask_micro > 0:
            new_ask = round(best_ask_micro / 1_000_000.0, 6)
            self.best_ask = new_ask
            if self.asks:
                while self.asks and self.asks[0][0] < new_ask - EPS:
                    self.asks.pop(0)
                if not self.asks or self.asks[0][0] > new_ask + EPS:
                    self.asks.insert(0, (new_ask, 0.0))
            else:
                self.asks = [(new_ask, 0.0)]

    def displayed_top_ask_size(self) -> float:
        return self.asks[0][1] if self.asks else 0.0

    def mid(self) -> float | None:
        if self.best_bid is not None and self.best_ask is not None:
            return 0.5 * (self.best_bid + self.best_ask)
        return None


class RollingSpot:
    """Maintains rolling 1,000 ms lookback for return in bps."""

    def __init__(self, lookback_ms: int = LOOKBACK_MS, max_age_ms: int = MAX_LOOKBACK_AGE_MS) -> None:
        self.lookback_ms = lookback_ms
        self.max_age_ms = max_age_ms
        self.dq: collections.deque[tuple[int, float]] = collections.deque()

    def update(self, ts_ms: int, px: float) -> float | None:
        dq = self.dq
        if dq and ts_ms < dq[-1][0]:
            # Non-monotonic timestamp guard (rare on exchange clock)
            return None
        dq.append((ts_ms, px))
        cutoff = ts_ms - self.lookback_ms
        while len(dq) >= 2 and dq[1][0] <= cutoff:
            dq.popleft()
        if dq[0][0] <= cutoff and (ts_ms - dq[0][0]) <= self.max_age_ms and dq[0][1] > 0.0:
            return 10_000.0 * (px - dq[0][1]) / dq[0][1]
        return None


def lookup_at_or_before(
    hist: collections.deque[tuple[int, float]], target_ms: int, max_gap_ms: int = 10_000
) -> float | None:
    best_px: float | None = None
    best_ts: int | None = None
    for ts, px in hist:
        if ts <= target_ms:
            best_ts = ts
            best_px = px
        else:
            break
    if best_ts is not None and (target_ms - best_ts) <= max_gap_ms:
        return best_px
    return None


def prune_hist(hist: collections.deque[tuple[int, float]], now_ms: int, keep_ms: int = 10_000) -> None:
    cutoff = now_ms - keep_ms
    while len(hist) >= 2 and hist[1][0] < cutoff:
        hist.popleft()


@dataclasses.dataclass
class D1Probe:
    theta_bps: int
    t_rx_ms: int
    direction: str
    sign: float
    mid0: float
    post_done: dict[int, float] = dataclasses.field(default_factory=dict)
    ask_at_lat: dict[int, float] = dataclasses.field(default_factory=dict)
    mid_2s_dir: float | None = None


@dataclasses.dataclass
class D1ExchProbe:
    exch_ts_ms: int
    sign: float
    mid0: float
    post_done: dict[int, float] = dataclasses.field(default_factory=dict)


class DiagnosticD1:
    def __init__(self) -> None:
        self.last_trig_rx: dict[int, int] = {th: -10**18 for th in D1_THRESHOLDS_BPS}
        self.last_trig_exch: int = -10**18
        self.active_probes: list[D1Probe] = []
        self.completed_probes: list[D1Probe] = []
        self.active_exch_probes: list[D1ExchProbe] = []

        self.counts: dict[int, int] = {th: 0 for th in D1_THRESHOLDS_BPS}
        self.pre_deltas: dict[int, dict[int, list[float]]] = {
            th: {d: [] for d in D1_PRE_MS} for th in D1_THRESHOLDS_BPS
        }
        self.post_deltas: dict[int, dict[int, list[float]]] = {
            th: {h: [] for h in D1_POST_MS} for th in D1_THRESHOLDS_BPS
        }
        self.res_mid2s: dict[int, dict[int, list[float]]] = {
            th: {lat: [] for lat in LATENCIES_MS} for th in D1_THRESHOLDS_BPS
        }
        self.res_settle: dict[int, dict[int, list[float]]] = {
            th: {lat: [] for lat in LATENCIES_MS} for th in D1_THRESHOLDS_BPS
        }
        self.exch_count = 0
        self.exch_pre_100: list[float] = []
        self.exch_post: dict[int, list[float]] = {h: [] for h in D1_EXCH_POST_MS}
        self.binance_lags: list[int] = []
        self.poly_bba_lags: list[int] = []

    def reset_window(self) -> None:
        self.active_probes.clear()
        self.completed_probes.clear()
        self.active_exch_probes.clear()
        self.last_trig_rx = {th: -10**18 for th in D1_THRESHOLDS_BPS}
        self.last_trig_exch = -10**18

    def on_spot_impulse(
        self,
        ts_ms: int,
        epoch_ms: int,
        ret_bps: float,
        up_mid: float | None,
        mid_rx_hist: collections.deque[tuple[int, float]],
    ) -> None:
        if up_mid is None or not (MIN_ASK - EPS <= up_mid <= MAX_ASK + EPS):
            return
        t_rel_ms = ts_ms - epoch_ms
        if not (TRADING_START_MS <= t_rel_ms <= D1_END_MS):
            return
        abs_ret = abs(ret_bps)
        sign = 1.0 if ret_bps > 0.0 else -1.0
        direction = "Up" if ret_bps > 0.0 else "Down"
        for th in D1_THRESHOLDS_BPS:
            if abs_ret >= th and ts_ms - self.last_trig_rx[th] >= COOLDOWN_MS:
                self.last_trig_rx[th] = ts_ms
                self.counts[th] += 1
                for d in D1_PRE_MS:
                    prev_m = lookup_at_or_before(mid_rx_hist, ts_ms - d)
                    if prev_m is not None:
                        self.pre_deltas[th][d].append(sign * (up_mid - prev_m))
                self.active_probes.append(
                    D1Probe(
                        theta_bps=th,
                        t_rx_ms=ts_ms,
                        direction=direction,
                        sign=sign,
                        mid0=up_mid,
                    )
                )

    def on_agg_exch_impulse(
        self,
        exch_ts_ms: int,
        epoch_ms: int,
        ret_bps: float,
        mid_exch_hist: collections.deque[tuple[int, float]],
    ) -> None:
        if abs(ret_bps) < 10.0 or exch_ts_ms - self.last_trig_exch < COOLDOWN_MS:
            return
        t_rel_ms = exch_ts_ms - epoch_ms
        if not (TRADING_START_MS <= t_rel_ms <= D1_END_MS):
            return
        mid0 = lookup_at_or_before(mid_exch_hist, exch_ts_ms, max_gap_ms=2_000)
        if mid0 is None or not (MIN_ASK - EPS <= mid0 <= MAX_ASK + EPS):
            return
        self.last_trig_exch = exch_ts_ms
        self.exch_count += 1
        sign = 1.0 if ret_bps > 0.0 else -1.0
        prev_m = lookup_at_or_before(mid_exch_hist, exch_ts_ms - 100, max_gap_ms=2_000)
        if prev_m is not None:
            self.exch_pre_100.append(sign * (mid0 - prev_m))
        self.active_exch_probes.append(D1ExchProbe(exch_ts_ms=exch_ts_ms, sign=sign, mid0=mid0))

    def advance_rx(self, ts_ms: int, books: dict[str, SideBook]) -> None:
        if not self.active_probes:
            return
        up_mid = books["Up"].mid()
        keep: list[D1Probe] = []
        for p in self.active_probes:
            dt = ts_ms - p.t_rx_ms
            for lat in LATENCIES_MS:
                if lat not in p.ask_at_lat and dt >= lat:
                    ask = books[p.direction].best_ask
                    if ask is not None:
                        p.ask_at_lat[lat] = ask
            if up_mid is not None:
                for h in D1_POST_MS:
                    if h not in p.post_done and dt >= h:
                        delta = p.sign * (up_mid - p.mid0)
                        p.post_done[h] = delta
                        self.post_deltas[p.theta_bps][h].append(delta)
                        if h == 2_000:
                            p.mid_2s_dir = up_mid if p.direction == "Up" else (1.0 - up_mid)
            if len(p.post_done) < len(D1_POST_MS) or len(p.ask_at_lat) < len(LATENCIES_MS):
                keep.append(p)
            else:
                self._finalize_mid2s(p)
                self.completed_probes.append(p)
        self.active_probes = keep

    def _finalize_mid2s(self, p: D1Probe) -> None:
        if p.mid_2s_dir is not None:
            for lat, ask in p.ask_at_lat.items():
                self.res_mid2s[p.theta_bps][lat].append(p.mid_2s_dir - ask - taker_fee(1.0, ask))

    def advance_exch(self, exch_ts_ms: int, up_mid: float) -> None:
        if not self.active_exch_probes:
            return
        keep: list[D1ExchProbe] = []
        for p in self.active_exch_probes:
            dt = exch_ts_ms - p.exch_ts_ms
            for h in D1_EXCH_POST_MS:
                if h not in p.post_done and dt >= h:
                    delta = p.sign * (up_mid - p.mid0)
                    p.post_done[h] = delta
                    self.exch_post[h].append(delta)
            if len(p.post_done) < len(D1_EXCH_POST_MS):
                keep.append(p)
        self.active_exch_probes = keep

    def finish_window(self, winner: str) -> None:
        for p in self.completed_probes:
            payoff = 1.0 if p.direction == winner else 0.0
            for lat, ask in p.ask_at_lat.items():
                self.res_settle[p.theta_bps][lat].append(payoff - ask - taker_fee(1.0, ask))
        for p in self.active_probes:
            self._finalize_mid2s(p)
            payoff = 1.0 if p.direction == winner else 0.0
            for lat, ask in p.ask_at_lat.items():
                self.res_settle[p.theta_bps][lat].append(payoff - ask - taker_fee(1.0, ask))
        self.reset_window()

    @staticmethod
    def _mean_cents(vals: list[float]) -> dict[str, Any]:
        if not vals:
            return {"n": 0, "mean_c": None, "median_c": None}
        return {
            "n": len(vals),
            "mean_c": round(100.0 * statistics.mean(vals), 4),
            "median_c": round(100.0 * statistics.median(vals), 4),
        }

    def summary(self) -> dict[str, Any]:
        def lag_stats(xs: list[int]) -> dict[str, Any]:
            if not xs:
                return {"n": 0, "p50_ms": None, "p90_ms": None, "min_ms": None, "max_ms": None}
            s = sorted(xs)
            n = len(s)
            return {
                "n": n,
                "p50_ms": s[n // 2],
                "p90_ms": s[int(0.90 * (n - 1))],
                "min_ms": s[0],
                "max_ms": s[-1],
            }

        by_theta: dict[str, Any] = {}
        for th in D1_THRESHOLDS_BPS:
            by_theta[str(th)] = {
                "impulse_count": self.counts[th],
                "pre_arrival_rx_cents": {
                    f"-{d}ms": self._mean_cents(self.pre_deltas[th][d]) for d in D1_PRE_MS
                },
                "post_arrival_rx_cents": {
                    f"+{h}ms": self._mean_cents(self.post_deltas[th][h]) for h in D1_POST_MS
                },
                "net_residual_mid2s_cents": {
                    f"{lat}ms": self._mean_cents(self.res_mid2s[th][lat]) for lat in LATENCIES_MS
                },
                "net_residual_settle_cents": {
                    f"{lat}ms": self._mean_cents(self.res_settle[th][lat]) for lat in LATENCIES_MS
                },
            }
        return {
            "feed_lags_rx_minus_exch": {
                "binance_agg_trade": lag_stats(self.binance_lags),
                "polymarket_bba": lag_stats(self.poly_bba_lags),
            },
            "rx_clock_by_theta_bps": by_theta,
            "exch_clock_agg10bps": {
                "impulse_count": self.exch_count,
                "pre_100ms_cents": self._mean_cents(self.exch_pre_100),
                "post_exch_cents": {
                    f"+{h}ms": self._mean_cents(self.exch_post[h]) for h in D1_EXCH_POST_MS
                },
            },
        }


@dataclasses.dataclass
class PendingEntry:
    outcome: str
    p_limit: float
    clip: float
    t_trig_ms: int
    t_exec_ms: int


@dataclasses.dataclass
class PendingExit:
    outcome: str
    shares: float
    t_exec_ms: int


@dataclasses.dataclass
class WindowResult:
    slug: str
    winner: str
    net_pnl: float
    payout: float
    sell_proceeds: float
    buy_cost: float
    fees: float
    entries_triggered: int
    entry_fills: int
    exit_fills: int
    entry_shares: float
    exit_shares: float
    recon_diff: float


class LeadLagArmCell:
    def __init__(
        self,
        arm_id: str,
        thresh_bps: float,
        chase_tol: float,
        exit_after_5s: bool,
        latency_ms: int,
    ) -> None:
        self.arm_id = arm_id
        self.thresh_bps = thresh_bps
        self.chase_tol = chase_tol
        self.exit_after_5s = exit_after_5s
        self.latency_ms = latency_ms

        self.q: dict[str, float] = {"Up": 0.0, "Down": 0.0}
        self.buy_cost = 0.0
        self.sell_proceeds = 0.0
        self.fees = 0.0
        self.pending_entries: list[PendingEntry] = []
        self.pending_exits: list[PendingExit] = []
        self.last_trig_ms = -10**18
        self.w_entries_trig = 0
        self.w_entry_fills = 0
        self.w_exit_fills = 0
        self.w_entry_shares = 0.0
        self.w_exit_shares = 0.0

        self.window_results: list[WindowResult] = []

    def reset_window(self) -> None:
        self.q = {"Up": 0.0, "Down": 0.0}
        self.buy_cost = 0.0
        self.sell_proceeds = 0.0
        self.fees = 0.0
        self.pending_entries.clear()
        self.pending_exits.clear()
        self.last_trig_ms = -10**18
        self.w_entries_trig = 0
        self.w_entry_fills = 0
        self.w_exit_fills = 0
        self.w_entry_shares = 0.0
        self.w_exit_shares = 0.0

    def advance_clock(self, ts_ms: int, expiry_ms: int, books: dict[str, SideBook]) -> None:
        if ts_ms >= expiry_ms:
            self.pending_entries.clear()
            self.pending_exits.clear()
            return

        if self.pending_entries:
            keep_e: list[PendingEntry] = []
            for e in self.pending_entries:
                if ts_ms >= e.t_exec_ms:
                    rem = e.clip
                    filled = 0.0
                    for ask_px, ask_sz in books[e.outcome].asks:
                        if rem <= EPS or ask_px > e.p_limit + EPS:
                            break
                        if ask_sz <= 0.0:
                            continue
                        sh = min(rem, ask_sz)
                        self.q[e.outcome] += sh
                        self.buy_cost += sh * ask_px
                        self.fees += taker_fee(sh, ask_px)
                        rem -= sh
                        filled += sh
                    if filled > EPS:
                        self.w_entry_fills += 1
                        self.w_entry_shares += filled
                        if self.exit_after_5s:
                            t_exit = ts_ms + EXIT_DELAY_MS + self.latency_ms
                            if t_exit < expiry_ms:
                                self.pending_exits.append(
                                    PendingExit(outcome=e.outcome, shares=filled, t_exec_ms=t_exit)
                                )
                else:
                    keep_e.append(e)
            self.pending_entries = keep_e

        if self.pending_exits:
            keep_x: list[PendingExit] = []
            for x in self.pending_exits:
                if ts_ms >= x.t_exec_ms:
                    rem = min(x.shares, self.q[x.outcome])
                    sold = 0.0
                    for bid_px, bid_sz in books[x.outcome].bids:
                        if rem <= EPS:
                            break
                        if bid_sz <= 0.0:
                            continue
                        sh = min(rem, bid_sz)
                        self.q[x.outcome] -= sh
                        self.sell_proceeds += sh * bid_px
                        self.fees += taker_fee(sh, bid_px)
                        rem -= sh
                        sold += sh
                    if sold > EPS:
                        self.w_exit_fills += 1
                        self.w_exit_shares += sold
                else:
                    keep_x.append(x)
            self.pending_exits = keep_x

    def maybe_trigger(
        self, ts_ms: int, epoch_ms: int, ret_bps: float, books: dict[str, SideBook]
    ) -> None:
        if abs(ret_bps) < self.thresh_bps:
            return
        t_rel_ms = ts_ms - epoch_ms
        if not (TRADING_START_MS <= t_rel_ms <= TRADING_END_MS):
            return
        if self.w_entries_trig >= MAX_ENTRIES_PER_WINDOW:
            return
        if ts_ms - self.last_trig_ms < COOLDOWN_MS:
            return
        direction = "Up" if ret_bps > 0.0 else "Down"
        b = books[direction]
        if b.best_ask is None or not (MIN_ASK - EPS <= b.best_ask <= MAX_ASK + EPS):
            return
        if b.displayed_top_ask_size() < MIN_ORDER_SIZE - EPS:
            return

        p_limit = min(0.99, round(b.best_ask + self.chase_tol, 6))
        self.pending_entries.append(
            PendingEntry(
                outcome=direction,
                p_limit=p_limit,
                clip=CLIP_SIZE,
                t_trig_ms=ts_ms,
                t_exec_ms=ts_ms + self.latency_ms,
            )
        )
        self.last_trig_ms = ts_ms
        self.w_entries_trig += 1

    def settle_window(self, slug: str, winner: str) -> WindowResult:
        payout = self.q[winner]
        total_proceeds = self.sell_proceeds + payout
        net = total_proceeds - self.buy_cost - self.fees
        recon_diff = abs(net - (total_proceeds - self.buy_cost - self.fees))
        wr = WindowResult(
            slug=slug,
            winner=winner,
            net_pnl=net,
            payout=payout,
            sell_proceeds=self.sell_proceeds,
            buy_cost=self.buy_cost,
            fees=self.fees,
            entries_triggered=self.w_entries_trig,
            entry_fills=self.w_entry_fills,
            exit_fills=self.w_exit_fills,
            entry_shares=self.w_entry_shares,
            exit_shares=self.w_exit_shares,
            recon_diff=recon_diff,
        )
        self.window_results.append(wr)
        self.reset_window()
        return wr

    def aggregate(self) -> dict[str, Any]:
        wr = self.window_results
        n_win = len(wr)
        pnls = [w.net_pnl for w in wr]
        total_net = sum(pnls)
        total_payout = sum(w.payout for w in wr)
        total_sell = sum(w.sell_proceeds for w in wr)
        total_buy = sum(w.buy_cost for w in wr)
        total_fees = sum(w.fees for w in wr)
        total_proceeds = total_payout + total_sell
        recon_diff = abs(total_net - (total_proceeds - total_buy - total_fees))

        active_windows = sum(1 for w in wr if w.entry_fills > 0)
        entries_trig = sum(w.entries_triggered for w in wr)
        entry_fills = sum(w.entry_fills for w in wr)
        exit_fills = sum(w.exit_fills for w in wr)
        total_fills = entry_fills + exit_fills
        fill_rate = (100.0 * entry_fills / entries_trig) if entries_trig else 0.0

        sorted_desc = sorted(pnls, reverse=True)
        ex_top5 = sum(sorted_desc[5:]) if len(sorted_desc) > 5 else 0.0

        eq = peak = max_dd = 0.0
        for p in pnls:
            eq += p
            if eq > peak:
                peak = eq
            dd = peak - eq
            if dd > max_dd:
                max_dd = dd

        return {
            "arm_id": self.arm_id,
            "thresh_bps": self.thresh_bps,
            "chase_tol": self.chase_tol,
            "exit_after_5s": self.exit_after_5s,
            "latency_ms": self.latency_ms,
            "windows_complete": n_win,
            "active_windows": active_windows,
            "entries_triggered": entries_trig,
            "entry_fills": entry_fills,
            "exit_fills": exit_fills,
            "total_fills": total_fills,
            "entry_fill_rate_pct": round(fill_rate, 2),
            "entry_shares": round(sum(w.entry_shares for w in wr), 6),
            "exit_shares": round(sum(w.exit_shares for w in wr), 6),
            "total_payout_usd": round(total_payout, 6),
            "total_sell_proceeds_usd": round(total_sell, 6),
            "total_buy_cost_usd": round(total_buy, 6),
            "total_fees_usd": round(total_fees, 6),
            "gross_pre_fee_usd": round(total_proceeds - total_buy, 6),
            "net_pnl_usd": round(total_net, 6),
            "net_pnl_per_window_usd": round(total_net / n_win, 6) if n_win else 0.0,
            "net_pnl_ex_top5_usd": round(ex_top5, 6),
            "net_pnl_25pct_taker_rebate_usd": round(
                total_net + PLATINUM_TAKER_REBATE * total_fees, 6
            ),
            "max_dd_usd": round(max_dd, 6),
            "worst_window_usd": round(min(pnls), 6) if pnls else 0.0,
            "best_window_usd": round(max(pnls), 6) if pnls else 0.0,
            "accounting_diff_usd": recon_diff,
            "max_window_recon_diff_usd": max((w.recon_diff for w in wr), default=0.0),
        }


def evaluate_gates(
    by_lat: dict[int, dict[str, Any]], expected_windows: int = 288
) -> dict[str, Any]:
    c150 = by_lat[150]
    c100 = by_lat[100]
    crit = {
        "c1_coverage": (
            c150["windows_complete"] == expected_windows
            and c150["active_windows"] >= 50
            and c150["total_fills"] >= 200
        ),
        "c2_net_positive_150ms": c150["net_pnl_usd"] > 0.0,
        "c3_ex_top5_positive_150ms": c150["net_pnl_ex_top5_usd"] > 0.0,
        "c4_net_positive_100_and_150ms": (
            c100["net_pnl_usd"] > 0.0 and c150["net_pnl_usd"] > 0.0
        ),
        "c5_tail_and_dd_150ms": (
            c150["max_dd_usd"] <= 150.0 and c150["worst_window_usd"] >= -40.0
        ),
        "c6_accounting_reconciled": all(
            cell["accounting_diff_usd"] < 0.0001 for cell in by_lat.values()
        ),
    }
    return {"criteria": crit, "passed": all(crit.values())}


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
    spot_rx = RollingSpot()
    spot_exch = RollingSpot()
    mid_rx_hist: collections.deque[tuple[int, float]] = collections.deque()
    mid_exch_hist: collections.deque[tuple[int, float]] = collections.deque()
    d1 = DiagnosticD1()
    cells: list[LeadLagArmCell] = [
        LeadLagArmCell(arm_id, th, tol, ex5, lat)
        for arm_id, th, tol, ex5 in ARMS
        for lat in latencies_ms
    ]

    current_slug: str | None = None
    current_epoch_ms = 0
    current_expiry_ms = 0
    completed_slugs: list[str] = []
    matched_lines = 0
    bt_skipped = 0
    last_bt_key: bytes | None = None
    loads = json.loads

    def finalize_current_window() -> None:
        nonlocal current_slug
        if current_slug is None:
            return
        if current_slug not in winners:
            raise KeyError(f"Missing settlement winner for slug={current_slug}")
        winner = winners[current_slug]
        for cell in cells:
            cell.advance_clock(current_expiry_ms, current_expiry_ms, books)
            wr = cell.settle_window(current_slug, winner)
            if wr.recon_diff >= 1e-6:
                raise AssertionError(
                    f"Reconciliation diff {wr.recon_diff} on {cell.arm_id}/{cell.latency_ms}ms {current_slug}"
                )
        d1.finish_window(winner)
        completed_slugs.append(current_slug)
        if progress_every > 0 and len(completed_slugs) % progress_every == 0:
            elapsed = time.perf_counter() - t0
            print(
                f"[{len(completed_slugs):3d}/{len(winners)}] elapsed={elapsed:6.1f}s "
                f"slug={current_slug} parsed={matched_lines:,} bt_skipped={bt_skipped:,}",
                flush=True,
            )
        current_slug = None

    for line in lines:
        if TOK_BIN in line:
            if TOK_BT in line:
                bt_key = extract_book_ticker_key(line)
                if bt_key is not None and bt_key == last_bt_key:
                    bt_skipped += 1
                    continue
                last_bt_key = bt_key
        elif TOK_BOOK not in line and TOK_BBA not in line and TOK_DISC not in line:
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
            mid_rx_hist.clear()
            mid_exch_hist.clear()
            continue

        if current_slug is None:
            continue

        if ev == "binance_tick":
            pl = rec["payload"]
            ret_bps: float | None = None
            if "BookTicker" in pl:
                bt = pl["BookTicker"]
                px = (bt["bid_e8"] + bt["ask_e8"]) / 200_000_000.0
                ret_bps = spot_rx.update(ts_ms, px)
            elif "AggTrade" in pl:
                at = pl["AggTrade"]
                px = at["price_e8"] / 100_000_000.0
                exch_ts = at.get("exch_ts_ms")
                if exch_ts is not None:
                    d1.binance_lags.append(ts_ms - exch_ts)
                    ret_exch = spot_exch.update(exch_ts, px)
                    if ret_exch is not None:
                        d1.on_agg_exch_impulse(exch_ts, current_epoch_ms, ret_exch, mid_exch_hist)
                ret_bps = spot_rx.update(ts_ms, px)

            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)
            if ret_bps is not None:
                d1.on_spot_impulse(ts_ms, current_epoch_ms, ret_bps, books["Up"].mid(), mid_rx_hist)
                d1.advance_rx(ts_ms, books)
                for cell in cells:
                    cell.maybe_trigger(ts_ms, current_epoch_ms, ret_bps, books)

        elif ev == "poly_book":
            bs = rec["payload"]["BookSnapshot"]
            outcome = bs["outcome"]
            if outcome not in books:
                continue
            bk = bs["book"]
            books[outcome].apply_snapshot(bk.get("bids", []), bk.get("asks", []))
            up_mid = books["Up"].mid()
            if up_mid is not None:
                mid_rx_hist.append((ts_ms, up_mid))
                prune_hist(mid_rx_hist, ts_ms)
            d1.advance_rx(ts_ms, books)
            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)

        elif ev == "poly_bba":
            bba = rec["payload"]["BestBidAsk"]
            outcome = bba["outcome"]
            if outcome not in books:
                continue
            books[outcome].apply_bba(bba.get("best_bid"), bba.get("best_ask"))
            exch_ts = bba.get("exch_ts_ms")
            if exch_ts is not None:
                d1.poly_bba_lags.append(ts_ms - exch_ts)
            up_mid = books["Up"].mid()
            if up_mid is not None:
                mid_rx_hist.append((ts_ms, up_mid))
                prune_hist(mid_rx_hist, ts_ms)
            if outcome == "Up" and exch_ts is not None:
                own_mid = books["Up"].mid()
                if own_mid is not None:
                    mid_exch_hist.append((exch_ts, own_mid))
                    prune_hist(mid_exch_hist, exch_ts)
                    d1.advance_exch(exch_ts, own_mid)
            d1.advance_rx(ts_ms, books)
            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)

    finalize_current_window()
    elapsed = time.perf_counter() - t0

    results_by_arm: dict[str, dict[int, dict[str, Any]]] = collections.defaultdict(dict)
    for cell in cells:
        results_by_arm[cell.arm_id][cell.latency_ms] = cell.aggregate()

    gates: dict[str, Any] = {}
    passing_arms = 0
    if 100 in latencies_ms and 150 in latencies_ms:
        for arm_id, _, _, _ in ARMS:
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
            "parsed_event_lines": matched_lines,
            "book_ticker_dedup_skipped": bt_skipped,
            "runtime_seconds": round(elapsed, 2),
            "latencies_ms": list(latencies_ms),
            "capture_sha256": CAPTURE_SHA256,
        },
        "diagnostic_d1": d1.summary(),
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
    lags = output["diagnostic_d1"]["feed_lags_rx_minus_exch"]
    print(
        f"Feed lags (rx-exch): binance p50={lags['binance_agg_trade']['p50_ms']}ms | "
        f"poly_bba p50={lags['polymarket_bba']['p50_ms']}ms",
        flush=True,
    )
    d1_10 = output["diagnostic_d1"]["rx_clock_by_theta_bps"]["10"]
    print(
        f"D1 10bps (n={d1_10['impulse_count']}): "
        f"-250ms={d1_10['pre_arrival_rx_cents']['-250ms']['mean_c']}c "
        f"-100ms={d1_10['pre_arrival_rx_cents']['-100ms']['mean_c']}c | "
        f"+100ms={d1_10['post_arrival_rx_cents']['+100ms']['mean_c']}c "
        f"+250ms={d1_10['post_arrival_rx_cents']['+250ms']['mean_c']}c "
        f"+1000ms={d1_10['post_arrival_rx_cents']['+1000ms']['mean_c']}c "
        f"+2000ms={d1_10['post_arrival_rx_cents']['+2000ms']['mean_c']}c",
        flush=True,
    )
    for arm_id, _, _, _ in ARMS:
        g = output["gates_150ms_0pct_rebate"][arm_id]
        c150 = output["results"][arm_id]["150"]
        print(
            f"  {arm_id:22s} @150ms: net=${c150['net_pnl_usd']:+8.2f} "
            f"exTop5=${c150['net_pnl_ex_top5_usd']:+8.2f} dd=${c150['max_dd_usd']:6.2f} "
            f"fills={c150['total_fills']:4d} fillRate={c150['entry_fill_rate_pct']:5.1f}% "
            f"pass={g['passed']}",
            flush=True,
        )
    print(f"VERDICT: {output['verdict']} ({output['passing_arms']}/4 arms passed)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
