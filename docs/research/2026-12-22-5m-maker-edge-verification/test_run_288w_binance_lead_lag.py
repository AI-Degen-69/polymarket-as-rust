"""Unit tests for run_288w_binance_lead_lag.py."""

from __future__ import annotations

import collections
import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import run_288w_binance_lead_lag as mod


def _dumps(obj: dict) -> bytes:
    return (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")


def _book(ts_ms: int, outcome: str, bids: list[tuple[float, float]], asks: list[tuple[float, float]]) -> bytes:
    return _dumps(
        {
            "ts_unix_ms": ts_ms,
            "event": "poly_book",
            "payload": {
                "BookSnapshot": {
                    "outcome": outcome,
                    "book": {
                        "outcome": outcome,
                        "bids": [{"price": int(round(p * 1e6)), "size": int(round(s * 1e6))} for p, s in bids],
                        "asks": [{"price": int(round(p * 1e6)), "size": int(round(s * 1e6))} for p, s in asks],
                    },
                }
            },
        }
    )


def _bba(ts_ms: int, outcome: str, bid: float, ask: float, exch_ts_ms: int) -> bytes:
    return _dumps(
        {
            "ts_unix_ms": ts_ms,
            "event": "poly_bba",
            "payload": {
                "BestBidAsk": {
                    "outcome": outcome,
                    "best_bid": int(round(bid * 1e6)),
                    "best_ask": int(round(ask * 1e6)),
                    "exch_ts_ms": exch_ts_ms,
                }
            },
        }
    )


def _bt(ts_ms: int, bid_e8: int, ask_e8: int, qty_e8: int = 1000) -> bytes:
    return _dumps(
        {
            "ts_unix_ms": ts_ms,
            "event": "binance_tick",
            "payload": {
                "BookTicker": {
                    "bid_e8": bid_e8,
                    "ask_e8": ask_e8,
                    "bid_qty_e8": qty_e8,
                    "ask_qty_e8": qty_e8,
                }
            },
        }
    )


def _agg(ts_ms: int, price_e8: int, exch_ts_ms: int) -> bytes:
    return _dumps(
        {
            "ts_unix_ms": ts_ms,
            "event": "binance_tick",
            "payload": {"AggTrade": {"price_e8": price_e8, "qty_e8": 1000, "exch_ts_ms": exch_ts_ms}},
        }
    )


def _disc(ts_ms: int, slug: str) -> bytes:
    return _dumps({"ts_unix_ms": ts_ms, "event": "market_discovered", "payload": {"slug": slug}})


def test_book_ticker_key_dedup() -> None:
    l1 = _bt(1000, 5000000000000, 5000001000000, 100)
    l2 = _bt(1010, 5000000000000, 5000001000000, 999)  # qty-only change
    l3 = _bt(1020, 5000000000000, 5000002000000, 999)  # ask changed
    assert mod.extract_book_ticker_key(l1) == mod.extract_book_ticker_key(l2)
    assert mod.extract_book_ticker_key(l1) != mod.extract_book_ticker_key(l3)


def test_rolling_spot_1s_return_and_cooldown() -> None:
    rs = mod.RollingSpot()
    assert rs.update(1_000, 100.0) is None
    assert rs.update(1_500, 100.2) is None
    ret = rs.update(2_000, 100.2)
    assert ret is not None and math.isclose(ret, 20.0, abs_tol=1e-9)

    up = mod.SideBook()
    up.apply_snapshot([{"price": 490000, "size": 20000000}], [{"price": 500000, "size": 20000000}])
    books = {"Up": up, "Down": mod.SideBook()}
    cell = mod.LeadLagArmCell("L1", 10.0, 0.0, False, 150)

    # Firing at t=6s works
    cell.maybe_trigger(6_000, 0, 12.0, books)
    assert len(cell.pending_entries) == 1
    # Cooldown blocks t=7s
    cell.maybe_trigger(7_000, 0, 15.0, books)
    assert len(cell.pending_entries) == 1
    # Outside [0.15, 0.85] blocks t=9s
    up.apply_snapshot([{"price": 890000, "size": 20000000}], [{"price": 900000, "size": 20000000}])
    cell.maybe_trigger(9_000, 0, 15.0, books)
    assert len(cell.pending_entries) == 1


def test_d1_pre_and_post_arrival_and_exch_clock() -> None:
    d1 = mod.DiagnosticD1()
    mid_rx_hist: collections.deque[tuple[int, float]] = collections.deque(
        [(5_500, 0.48), (5_750, 0.50), (5_900, 0.52)]
    )
    mid_exch_hist: collections.deque[tuple[int, float]] = collections.deque(
        [(5_790, 0.49), (5_890, 0.51)]
    )
    up = mod.SideBook()
    up.apply_snapshot([{"price": 515000, "size": 20000000}], [{"price": 525000, "size": 20000000}])
    books = {"Up": up, "Down": mod.SideBook()}

    # Impulse arrives at t=6000 with mid=0.52 (already moved +2c in -250ms!)
    d1.on_spot_impulse(6_000, 0, +15.0, 0.52, mid_rx_hist)
    d1.on_agg_exch_impulse(5_894, 0, +15.0, mid_exch_hist)

    # Advance to +50ms..+5000ms
    up.apply_snapshot([{"price": 535000, "size": 20000000}], [{"price": 545000, "size": 20000000}])
    d1.advance_rx(6_050, books)
    d1.advance_rx(8_000, books)
    d1.advance_rx(11_000, books)
    d1.advance_exch(6_000, 0.54)
    d1.advance_exch(7_000, 0.54)
    d1.finish_window("Up")

    s = d1.summary()
    d10 = s["rx_clock_by_theta_bps"]["10"]
    assert math.isclose(d10["pre_arrival_rx_cents"]["-250ms"]["mean_c"], 2.0, abs_tol=1e-3)
    assert math.isclose(d10["post_arrival_rx_cents"]["+50ms"]["mean_c"], 2.0, abs_tol=1e-3)
    assert math.isclose(d10["post_arrival_rx_cents"]["+2000ms"]["mean_c"], 2.0, abs_tol=1e-3)
    assert s["exch_clock_agg10bps"]["impulse_count"] == 1
    assert math.isclose(s["exch_clock_agg10bps"]["pre_100ms_cents"]["mean_c"], 2.0, abs_tol=1e-3)
    assert math.isclose(s["exch_clock_agg10bps"]["post_exch_cents"]["+100ms"]["mean_c"], 3.0, abs_tol=1e-3)


def test_stale_fak_miss_vs_tol1c_chase() -> None:
    up = mod.SideBook()
    up.apply_snapshot([{"price": 490000, "size": 20000000}], [{"price": 500000, "size": 20000000}])
    books = {"Up": up, "Down": mod.SideBook()}
    l1 = mod.LeadLagArmCell("L1", 10.0, 0.0, False, 150)
    l3 = mod.LeadLagArmCell("L3", 15.0, 0.01, False, 150)

    l1.maybe_trigger(6_000, 0, 20.0, books)
    l3.maybe_trigger(6_000, 0, 20.0, books)

    # Ask jumps 1c from 0.50 -> 0.51 before t=6150
    up.apply_snapshot([{"price": 500000, "size": 20000000}], [{"price": 510000, "size": 20000000}])
    l1.advance_clock(6_150, 300_000, books)
    l3.advance_clock(6_150, 300_000, books)

    assert l1.w_entry_fills == 0
    assert l3.w_entry_fills == 1
    assert math.isclose(l3.q["Up"], 10.0)
    assert math.isclose(l3.buy_cost, 5.10, abs_tol=1e-9)
    assert math.isclose(l3.fees, mod.taker_fee(10.0, 0.51), abs_tol=1e-9)


def test_l4_exit_5s_and_settlement_fallback() -> None:
    up = mod.SideBook()
    up.apply_snapshot([{"price": 490000, "size": 20000000}], [{"price": 500000, "size": 20000000}])
    books = {"Up": up, "Down": mod.SideBook()}
    l4 = mod.LeadLagArmCell("L4", 15.0, 0.0, True, 150)

    # Entry fills at 6_150 -> exit scheduled for 6_150 + 5_000 + 150 = 11_300
    l4.maybe_trigger(6_000, 0, 20.0, books)
    l4.advance_clock(6_150, 300_000, books)
    assert math.isclose(l4.q["Up"], 10.0)
    assert len(l4.pending_exits) == 1
    assert l4.pending_exits[0].t_exec_ms == 11_300

    # At exit, bid is 0.55 for 6 shares and 0.54 for 10 shares
    up.apply_snapshot(
        [{"price": 550000, "size": 6000000}, {"price": 540000, "size": 10000000}],
        [{"price": 560000, "size": 20000000}],
    )
    l4.advance_clock(11_300, 300_000, books)
    assert math.isclose(l4.q["Up"], 0.0)
    expected_sell = 6.0 * 0.55 + 4.0 * 0.54
    expected_fees = mod.taker_fee(10.0, 0.50) + mod.taker_fee(6.0, 0.55) + mod.taker_fee(4.0, 0.54)
    assert math.isclose(l4.sell_proceeds, expected_sell, abs_tol=1e-9)
    assert math.isclose(l4.fees, expected_fees, abs_tol=1e-9)

    wr = l4.settle_window("w1", "Down")
    assert math.isclose(wr.net_pnl, expected_sell - 5.0 - expected_fees, abs_tol=1e-9)
    assert wr.recon_diff < 1e-12


def test_end_to_end_synthetic_two_window_replay() -> None:
    e1, e2 = 1_797_733_800, 1_797_734_100
    s1, s2 = f"btc-updown-5m-{e1}", f"btc-updown-5m-{e2}"
    winners = {s1: "Up", s2: "Down"}

    lines = [
        _disc(e1 * 1000 + 100, s1),
        _book(e1 * 1000 + 4_000, "Up", [(0.49, 20.0)], [(0.50, 20.0)]),
        _book(e1 * 1000 + 4_000, "Down", [(0.49, 20.0)], [(0.50, 20.0)]),
        _bba(e1 * 1000 + 4_500, "Up", 0.49, 0.50, e1 * 1000 + 4_488),
        _bt(e1 * 1000 + 4_500, 5000000000000, 5000000000000),
        _agg(e1 * 1000 + 5_600, 5015000000000, e1 * 1000 + 5_494),  # +30 bps impulse
        _book(e1 * 1000 + 6_000, "Up", [(0.52, 20.0)], [(0.53, 20.0)]),
        _bba(e1 * 1000 + 6_000, "Up", 0.52, 0.53, e1 * 1000 + 5_988),
        _disc(e2 * 1000 + 100, s2),
        _book(e2 * 1000 + 4_000, "Up", [(0.49, 20.0)], [(0.50, 20.0)]),
        _book(e2 * 1000 + 4_000, "Down", [(0.49, 20.0)], [(0.50, 20.0)]),
    ]
    out = mod.run_replay(iter(lines), winners, progress_every=0)
    assert out["metadata"]["windows_complete"] == 2
    assert out["metadata"]["slug_exact_match"] is True
    for arm_id, _, _, _ in mod.ARMS:
        for lat in mod.LATENCIES_MS:
            cell = out["results"][arm_id][str(lat)]
            assert cell["accounting_diff_usd"] < 1e-9
            assert cell["max_window_recon_diff_usd"] < 1e-9
        assert out["gates_150ms_0pct_rebate"][arm_id]["criteria"]["c1_coverage"] is False
    assert out["verdict"] == "NO_GO"
