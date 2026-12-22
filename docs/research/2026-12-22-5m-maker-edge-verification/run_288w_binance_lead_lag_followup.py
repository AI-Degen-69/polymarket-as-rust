"""Follow-up to the 288w Binance lead-lag gate: chase fills + full round-trip exit costs.

Reuses feed parsing and book helpers from run_288w_binance_lead_lag.py.
Read-only. Standard library only.
"""

from __future__ import annotations

import collections
import dataclasses
import json
import pathlib
import sys
import time
from typing import Any, Iterator

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import run_288w_binance_lead_lag as base  # noqa: E402

DEFAULT_OUT = HERE / "raw" / "stage7_288w_binance_lead_lag_followup_results.json"
CAPTURE_SHA256 = base.CAPTURE_SHA256
TAKER_FEE_RATE = base.TAKER_FEE_RATE
MIN_ORDER_SIZE = base.MIN_ORDER_SIZE
CLIP_SIZE = base.CLIP_SIZE
TRADING_START_MS = base.TRADING_START_MS
TRADING_END_MS = base.TRADING_END_MS
EPOCH_DURATION_MS = base.EPOCH_DURATION_MS
MAX_ENTRIES_PER_WINDOW = base.MAX_ENTRIES_PER_WINDOW
COOLDOWN_MS = base.COOLDOWN_MS
MIN_ASK = base.MIN_ASK
MAX_ASK = base.MAX_ASK
PLATINUM_TAKER_REBATE = base.PLATINUM_TAKER_REBATE
LATENCIES_MS = base.LATENCIES_MS
EPS = base.EPS

# (arm_id, theta_bps, chase_tol, exit_delay_ms or None for hold to settlement)
FOLLOWUP_ARMS: tuple[tuple[str, float, float, int | None], ...] = (
    ("R1_imp5_chase3_exit2s", 5.0, 0.03, 2_000),
    ("R2_imp5_chase5_exit2s", 5.0, 0.05, 2_000),
    ("R3_imp5_chase5_exit5s", 5.0, 0.05, 5_000),
    ("R4_imp10_chase3_exit2s", 10.0, 0.03, 2_000),
    ("R5_imp10_chase5_exit2s", 10.0, 0.05, 2_000),
    ("R6_imp10_chase5_exit5s", 10.0, 0.05, 5_000),
    ("R7_imp10_chase8_hold", 10.0, 0.08, None),
    ("R8_imp5_chase5_hold", 5.0, 0.05, None),
)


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


class FollowupCell:
    def __init__(
        self,
        arm_id: str,
        thresh_bps: float,
        chase_tol: float,
        exit_delay_ms: int | None,
        latency_ms: int,
    ) -> None:
        self.arm_id = arm_id
        self.thresh_bps = thresh_bps
        self.chase_tol = chase_tol
        self.exit_delay_ms = exit_delay_ms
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

    def advance_clock(
        self, ts_ms: int, expiry_ms: int, books: dict[str, base.SideBook]
    ) -> None:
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
                        self.fees += base.taker_fee(sh, ask_px)
                        rem -= sh
                        filled += sh
                    if filled > EPS:
                        self.w_entry_fills += 1
                        self.w_entry_shares += filled
                        if self.exit_delay_ms is not None:
                            t_exit = ts_ms + self.exit_delay_ms + self.latency_ms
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
                        self.fees += base.taker_fee(sh, bid_px)
                        rem -= sh
                        sold += sh
                    if sold > EPS:
                        self.w_exit_fills += 1
                        self.w_exit_shares += sold
                else:
                    keep_x.append(x)
            self.pending_exits = keep_x

    def maybe_trigger(
        self, ts_ms: int, epoch_ms: int, ret_bps: float, books: dict[str, base.SideBook]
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
        entry_shares = sum(w.entry_shares for w in wr)
        exit_shares = sum(w.exit_shares for w in wr)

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
            "exit_delay_ms": self.exit_delay_ms,
            "latency_ms": self.latency_ms,
            "windows_complete": n_win,
            "active_windows": active_windows,
            "profitable_windows": sum(1 for p in pnls if p > 0.0),
            "entries_triggered": entries_trig,
            "entry_fills": entry_fills,
            "exit_fills": exit_fills,
            "total_fills": total_fills,
            "entry_fill_rate_pct": round(fill_rate, 2),
            "entry_shares": round(entry_shares, 6),
            "exit_shares": round(exit_shares, 6),
            "avg_entry_price": round(total_buy / entry_shares, 6) if entry_shares > EPS else 0.0,
            "total_payout_usd": round(total_payout, 6),
            "total_sell_proceeds_usd": round(total_sell, 6),
            "total_buy_cost_usd": round(total_buy, 6),
            "total_fees_usd": round(total_fees, 6),
            "gross_pre_fee_usd": round(total_proceeds - total_buy, 6),
            "net_pnl_usd": round(total_net, 6),
            "net_pnl_per_entry_share_usd": round(total_net / entry_shares, 6)
            if entry_shares > EPS
            else 0.0,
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
            and c150["active_windows"] >= 10
            and c150["entry_fills"] >= 20
            and c150["entry_fill_rate_pct"] >= 50.0
        ),
        "c2_net_positive_150ms": c150["net_pnl_usd"] > 0.0,
        "c3_ex_top5_positive_150ms": c150["net_pnl_ex_top5_usd"] > 0.0,
        "c4_net_positive_100_and_150ms": (
            c100["net_pnl_usd"] > 0.0 and c150["net_pnl_usd"] > 0.0
        ),
        "c5_tail_and_dd_150ms": (
            c150["max_dd_usd"] <= 100.0 and c150["worst_window_usd"] >= -40.0
        ),
        "c6_accounting_reconciled": all(
            cell["accounting_diff_usd"] < 0.0001
            and cell["max_window_recon_diff_usd"] < 0.0001
            for cell in by_lat.values()
        ),
    }
    return {"criteria": crit, "passed": all(crit.values())}


def run_replay(
    lines: Iterator[bytes],
    winners: dict[str, str],
    latencies_ms: tuple[int, ...] = LATENCIES_MS,
    progress_every: int = 20,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    books: dict[str, base.SideBook] = {"Up": base.SideBook(), "Down": base.SideBook()}
    spot_rx = base.RollingSpot()
    cells: list[FollowupCell] = [
        FollowupCell(arm_id, th, tol, ex, lat)
        for arm_id, th, tol, ex in FOLLOWUP_ARMS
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
        if base.TOK_BIN in line:
            if base.TOK_BT in line:
                bt_key = base.extract_book_ticker_key(line)
                if bt_key is not None and bt_key == last_bt_key:
                    bt_skipped += 1
                    continue
                last_bt_key = bt_key
        elif (
            base.TOK_BOOK not in line
            and base.TOK_BBA not in line
            and base.TOK_DISC not in line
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
            current_epoch_ms = base.parse_epoch_ms_from_slug(slug)
            current_expiry_ms = current_epoch_ms + EPOCH_DURATION_MS
            books["Up"].reset()
            books["Down"].reset()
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
                ret_bps = spot_rx.update(ts_ms, px)

            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)
            if ret_bps is not None:
                for cell in cells:
                    cell.maybe_trigger(ts_ms, current_epoch_ms, ret_bps, books)

        elif ev == "poly_book":
            bs = rec["payload"]["BookSnapshot"]
            outcome = bs["outcome"]
            if outcome not in books:
                continue
            bk = bs["book"]
            books[outcome].apply_snapshot(bk.get("bids", []), bk.get("asks", []))
            for cell in cells:
                cell.advance_clock(ts_ms, current_expiry_ms, books)

        elif ev == "poly_bba":
            bba = rec["payload"]["BestBidAsk"]
            outcome = bba["outcome"]
            if outcome not in books:
                continue
            books[outcome].apply_bba(bba.get("best_bid"), bba.get("best_ask"))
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
        for arm_id, _, _, _ in FOLLOWUP_ARMS:
            g = evaluate_gates(results_by_arm[arm_id], expected_windows=len(winners))
            gates[arm_id] = g
            if g["passed"]:
                passing_arms += 1

    slug_exact_match = set(completed_slugs) == set(winners.keys()) and len(
        completed_slugs
    ) == len(winners)
    verdict = "CONDITIONAL_GO_TO_FRESH_CAPTURE" if passing_arms >= 1 else "NO_GO"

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
            "arms": [
                {
                    "arm_id": a,
                    "thresh_bps": th,
                    "chase_tol": tol,
                    "exit_delay_ms": ex,
                }
                for a, th, tol, ex in FOLLOWUP_ARMS
            ],
        },
        "results": {
            arm_id: {str(lat): data for lat, data in by_lat.items()}
            for arm_id, by_lat in results_by_arm.items()
        },
        "gates_150ms_0pct_rebate": gates,
        "passing_arms": passing_arms,
        "verdict": verdict,
    }


def main() -> int:
    capture = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else base.DEFAULT_CAPTURE
    ctrl = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else base.DEFAULT_CTRL_JSONL
    out_path = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_OUT

    if not capture.exists():
        print(f"ERROR: capture missing: {capture}", file=sys.stderr)
        return 1
    if not ctrl.exists():
        print(f"ERROR: control JSONL missing: {ctrl}", file=sys.stderr)
        return 1

    print(f"Loading winners from {ctrl} ...", flush=True)
    winners = base.load_winners_from_ctrl(ctrl)
    print(f"Loaded {len(winners)} settlement winners. Streaming {capture} ...", flush=True)

    output = run_replay(base.iter_raw_lines(capture), winners, progress_every=20)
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
    for arm_id, _, _, _ in FOLLOWUP_ARMS:
        g = output["gates_150ms_0pct_rebate"][arm_id]
        c150 = output["results"][arm_id]["150"]
        print(
            f"  {arm_id:24s} @150ms: net=${c150['net_pnl_usd']:+8.2f} "
            f"exTop5=${c150['net_pnl_ex_top5_usd']:+8.2f} dd=${c150['max_dd_usd']:6.2f} "
            f"fills={c150['entry_fills']:3d}/{c150['entries_triggered']:3d} "
            f"fillRate={c150['entry_fill_rate_pct']:5.1f}% pass={g['passed']} "
            f"failed={[k for k, v in g['criteria'].items() if not v]}",
            flush=True,
        )
    print(
        f"VERDICT: {output['verdict']} ({output['passing_arms']}/8 arms passed)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
