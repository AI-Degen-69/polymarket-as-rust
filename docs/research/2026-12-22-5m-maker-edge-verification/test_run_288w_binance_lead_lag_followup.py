"""Unit tests for run_288w_binance_lead_lag_followup.py."""

from __future__ import annotations

import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import run_288w_binance_lead_lag_followup as mod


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


def test_chase_entry_fill_and_exit_scheduling() -> None:
    up = mod.base.SideBook()
    up.apply_snapshot([{"price": 490000, "size": 20000000}], [{"price": 500000, "size": 20000000}])
    books = {"Up": up, "Down": mod.base.SideBook()}
    cell = mod.FollowupCell("R1", 5.0, 0.05, 2_000, 150)
    hold = mod.FollowupCell("R8", 5.0, 0.05, None, 150)

    cell.maybe_trigger(6_000, 0, 6.0, books)
    hold.maybe_trigger(6_000, 0, 6.0, books)
    assert len(cell.pending_entries) == 1
    assert cell.pending_entries[0].p_limit == 0.55

    # Ask jumps to 0.54 before t=6150: chase fills at 0.54; stale 0.50 would miss.
    up.apply_snapshot([{"price": 530000, "size": 20000000}], [{"price": 540000, "size": 20000000}])
    cell.advance_clock(6_150, 300_000, books)
    hold.advance_clock(6_150, 300_000, books)
    assert cell.w_entry_fills == 1
    assert math.isclose(cell.q["Up"], 10.0)
    assert math.isclose(cell.buy_cost, 5.40, abs_tol=1e-9)
    assert math.isclose(cell.fees, mod.base.taker_fee(10.0, 0.54), abs_tol=1e-9)
    assert len(cell.pending_exits) == 1
    assert cell.pending_exits[0].t_exec_ms == 6_150 + 2_000 + 150
    assert len(hold.pending_exits) == 0
    assert math.isclose(hold.q["Up"], 10.0)


def test_exit_partial_ladder_and_settlement_fallback() -> None:
    up = mod.base.SideBook()
    up.apply_snapshot([{"price": 490000, "size": 20000000}], [{"price": 500000, "size": 20000000}])
    books = {"Up": up, "Down": mod.base.SideBook()}
    cell = mod.FollowupCell("R1", 5.0, 0.0, 2_000, 0)

    cell.maybe_trigger(6_000, 0, 6.0, books)
    cell.advance_clock(6_000, 300_000, books)
    assert math.isclose(cell.buy_cost, 5.0)

    # Exit at 8_000: ladder only supplies 6 shares (5 @ 0.55 + 1 @ 0.54); 4 held.
    up.apply_snapshot(
        [{"price": 550000, "size": 5000000}, {"price": 540000, "size": 1000000}],
        [{"price": 560000, "size": 20000000}],
    )
    cell.advance_clock(8_000, 300_000, books)
    assert math.isclose(cell.q["Up"], 4.0)
    expected_sell = 5.0 * 0.55 + 1.0 * 0.54
    expected_fees = (
        mod.base.taker_fee(10.0, 0.50)
        + mod.base.taker_fee(5.0, 0.55)
        + mod.base.taker_fee(1.0, 0.54)
    )
    assert math.isclose(cell.sell_proceeds, expected_sell, abs_tol=1e-9)
    assert math.isclose(cell.fees, expected_fees, abs_tol=1e-9)

    wr = cell.settle_window("w1", "Up")
    assert math.isclose(wr.net_pnl, expected_sell + 4.0 - 5.0 - expected_fees, abs_tol=1e-9)
    assert wr.recon_diff < 1e-12


def test_end_to_end_synthetic_two_window_replay() -> None:
    e1, e2 = 1_797_733_800, 1_797_734_100
    s1, s2 = f"btc-updown-5m-{e1}", f"btc-updown-5m-{e2}"
    winners = {s1: "Up", s2: "Down"}

    lines = [
        _disc(e1 * 1000 + 100, s1),
        _book(e1 * 1000 + 4_000, "Up", [(0.49, 20.0)], [(0.50, 20.0)]),
        _book(e1 * 1000 + 4_000, "Down", [(0.49, 20.0)], [(0.50, 20.0)]),
        _bt(e1 * 1000 + 4_500, 5000000000000, 5000000000000),
        _agg(e1 * 1000 + 5_600, 5015000000000, e1 * 1000 + 5_494),  # +30 bps impulse
        _book(e1 * 1000 + 6_000, "Up", [(0.52, 20.0)], [(0.53, 20.0)]),
        _disc(e2 * 1000 + 100, s2),
        _book(e2 * 1000 + 4_000, "Up", [(0.49, 20.0)], [(0.50, 20.0)]),
        _book(e2 * 1000 + 4_000, "Down", [(0.49, 20.0)], [(0.50, 20.0)]),
    ]
    out = mod.run_replay(iter(lines), winners, progress_every=0)
    assert out["metadata"]["windows_complete"] == 2
    assert out["metadata"]["slug_exact_match"] is True
    for arm_id, _, _, _ in mod.FOLLOWUP_ARMS:
        for lat in mod.LATENCIES_MS:
            cell = out["results"][arm_id][str(lat)]
            assert cell["accounting_diff_usd"] < 1e-9
            assert cell["max_window_recon_diff_usd"] < 1e-9
        assert out["gates_150ms_0pct_rebate"][arm_id]["criteria"]["c1_coverage"] is False
    assert out["verdict"] == "NO_GO"
