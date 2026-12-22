"""Unit tests for run_288w_taker_pair_gate.py."""

from __future__ import annotations

import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import run_288w_taker_pair_gate as mod


def _book_line(ts_ms: int, outcome: str, bids: list[tuple[float, float]], asks: list[tuple[float, float]]) -> bytes:
    return (
        json.dumps(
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
            },
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _trade_line(ts_ms: int, outcome: str, side: str, price: float, size: float) -> bytes:
    return (
        json.dumps(
            {
                "ts_unix_ms": ts_ms,
                "event": "poly_trade",
                "payload": {
                    "LastTrade": {
                        "outcome": outcome,
                        "side": side,
                        "price": int(round(price * 1e6)),
                        "size": int(round(size * 1e6)),
                    }
                },
            },
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _disc_line(ts_ms: int, slug: str) -> bytes:
    return (
        json.dumps(
            {"ts_unix_ms": ts_ms, "event": "market_discovered", "payload": {"slug": slug}},
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def test_taker_fee_formula() -> None:
    assert math.isclose(mod.taker_fee(10.0, 0.50), 0.125, abs_tol=1e-12)
    assert math.isclose(mod.taker_fee(10.0, 0.49), 0.12495, abs_tol=1e-12)
    assert math.isclose(mod.taker_fee(10.0, 0.10), 0.045, abs_tol=1e-12)
    assert math.isclose(mod.taker_fee(10.0, 0.90), 0.045, abs_tol=1e-12)
    assert mod.taker_fee(0.0, 0.50) == 0.0


def test_latency_delay_fak_misses_and_gtc_rests() -> None:
    up = mod.SideBook()
    dn = mod.SideBook()
    books = {"Up": up, "Down": dn}
    epoch_ms = 1_000_000
    expiry_ms = epoch_ms + mod.EPOCH_DURATION_MS

    # Trigger at t=10s with ask=0.45, bid depth at 0.45 = 12 shares
    up.apply_snapshot(epoch_ms + 10_000, [{"price": 450000, "size": 12000000}], [{"price": 450000, "size": 10000000}])
    dn.apply_snapshot(epoch_ms + 10_000, [{"price": 540000, "size": 10000000}], [{"price": 550000, "size": 10000000}])

    fak = mod.ArmCell("A2_bal48_fak", "bal48", "fak", latency_ms=150)
    gtc = mod.ArmCell("B2_bal48_gtc", "bal48", "gtc", latency_ms=150)

    fak.maybe_trigger(epoch_ms + 10_000, epoch_ms, books)
    gtc.maybe_trigger(epoch_ms + 10_000, epoch_ms, books)
    assert len(fak.pending) == 1
    assert len(gtc.pending) == 1

    # Price jumps to 0.47 before arrival at t=10_150
    up.apply_snapshot(epoch_ms + 10_150, [{"price": 450000, "size": 12000000}], [{"price": 470000, "size": 20000000}])
    fak.advance_clock(epoch_ms + 10_150, expiry_ms, books)
    gtc.advance_clock(epoch_ms + 10_150, expiry_ms, books)

    assert fak.w_fills == 0 and not fak.resting
    assert gtc.w_fills == 0
    assert "Up" in gtc.resting
    r = gtc.resting["Up"]
    assert math.isclose(r.p_limit, 0.45)
    assert math.isclose(r.volume_ahead, 12.0)
    assert r.queue_depth_state == "Known"


def test_walk_the_book_multi_level_taker_sweep() -> None:
    up = mod.SideBook()
    books = {"Up": up, "Down": mod.SideBook()}
    epoch_ms = 1_000_000
    expiry_ms = epoch_ms + mod.EPOCH_DURATION_MS

    up.apply_snapshot(
        epoch_ms + 10_000,
        [{"price": 430000, "size": 10000000}],
        [
            {"price": 440000, "size": 4000000},
            {"price": 450000, "size": 4000000},
            {"price": 460000, "size": 10000000},
        ],
    )
    cell = mod.ArmCell("A2_bal48_fak", "bal48", "fak", latency_ms=0)
    cell._submit("Up", 0.45, 10.0, epoch_ms + 10_000, is_pair=False)
    cell.advance_clock(epoch_ms + 10_000, expiry_ms, books)

    assert cell.w_taker_fills == 2
    assert math.isclose(cell.q["Up"], 8.0)
    expected_cost = 4.0 * 0.44 + 4.0 * 0.45
    expected_fee = mod.taker_fee(4.0, 0.44) + mod.taker_fee(4.0, 0.45)
    assert math.isclose(cell.buy_cost["Up"], expected_cost, abs_tol=1e-9)
    assert math.isclose(cell.fees["Up"], expected_fee, abs_tol=1e-9)


def test_conservative_fifo_rules_and_pending_cancel() -> None:
    up = mod.SideBook()
    books = {"Up": up, "Down": mod.SideBook()}
    epoch_ms = 1_000_000
    expiry_ms = epoch_ms + mod.EPOCH_DURATION_MS

    up.apply_snapshot(epoch_ms + 10_000, [{"price": 450000, "size": 10000000}], [{"price": 470000, "size": 10000000}])
    cell = mod.ArmCell("B2_bal48_gtc", "bal48", "gtc", latency_ms=150)
    cell._submit("Up", 0.45, 10.0, epoch_ms + 10_000, is_pair=False)
    cell.advance_clock(epoch_ms + 10_150, expiry_ms, books)

    # 1. Book depth drop does NOT decrease volume_ahead
    up.apply_snapshot(epoch_ms + 11_000, [{"price": 450000, "size": 1000000}], [{"price": 470000, "size": 10000000}])
    cell.advance_clock(epoch_ms + 11_000, expiry_ms, books)
    assert math.isclose(cell.resting["Up"].volume_ahead, 10.0)

    # 2. Buy-aggressor trade does NOT fill resting BUY
    cell.on_trade("Up", "Buy", 0.45, 50.0)
    assert cell.w_maker_fills == 0
    assert math.isclose(cell.resting["Up"].volume_ahead, 10.0)

    # 3. Sell-aggressor at-price depletes queue and fills excess only
    cell.on_trade("Up", "Sell", 0.45, 13.0)
    assert cell.w_maker_fills == 1
    assert math.isclose(cell.q["Up"], 3.0)
    assert math.isclose(cell.resting["Up"].remaining, 7.0)
    assert math.isclose(cell.resting["Up"].volume_ahead, 0.0)
    assert cell.fees["Up"] == 0.0

    # 4. PendingCancel remains fillable until cancel_requested_ms + 150
    t_cancel = epoch_ms + 10_150 + mod.RESTING_AUTO_CANCEL_MS
    cell.advance_clock(t_cancel, expiry_ms, books)
    assert "Up" in cell.resting
    assert cell.resting["Up"].cancel_at_ms == t_cancel + 150

    cell.on_trade("Up", "Sell", 0.44, 4.0)  # strict trade-through during PendingCancel
    assert math.isclose(cell.q["Up"], 7.0)
    assert math.isclose(cell.resting["Up"].remaining, 3.0)

    # Cancel completes at t_cancel + 150
    cell.advance_clock(t_cancel + 150, expiry_ms, books)
    assert "Up" not in cell.resting
    cell.on_trade("Up", "Sell", 0.40, 10.0)
    assert math.isclose(cell.q["Up"], 7.0)


def test_incomplete_depth_trade_through_only() -> None:
    up = mod.SideBook()
    books = {"Up": up, "Down": mod.SideBook()}
    epoch_ms = 1_000_000
    expiry_ms = epoch_ms + mod.EPOCH_DURATION_MS

    # Lowest bid is 0.48, limit order rests at 0.45 -> Incomplete
    up.apply_snapshot(epoch_ms + 10_000, [{"price": 480000, "size": 10000000}], [{"price": 490000, "size": 10000000}])
    cell = mod.ArmCell("B2_bal48_gtc", "bal48", "gtc", latency_ms=0)
    cell._submit("Up", 0.45, 10.0, epoch_ms + 10_000, is_pair=False)
    cell.advance_clock(epoch_ms + 10_000, expiry_ms, books)
    assert cell.resting["Up"].queue_depth_state == "Incomplete"

    # At-price Sell must NOT fill Incomplete
    cell.on_trade("Up", "Sell", 0.45, 100.0)
    assert cell.w_maker_fills == 0

    # Strict trade-through MUST fill Incomplete
    cell.on_trade("Up", "Sell", 0.44, 6.0)
    assert cell.w_maker_fills == 1
    assert math.isclose(cell.q["Up"], 6.0)


def test_guardrails_imbalance_cooldown_and_time_window() -> None:
    up = mod.SideBook()
    dn = mod.SideBook()
    books = {"Up": up, "Down": dn}
    epoch_ms = 1_000_000
    expiry_ms = epoch_ms + mod.EPOCH_DURATION_MS
    up.apply_snapshot(epoch_ms + 1_000, [{"price": 440000, "size": 10000000}], [{"price": 450000, "size": 10000000}])
    dn.apply_snapshot(epoch_ms + 1_000, [{"price": 540000, "size": 10000000}], [{"price": 550000, "size": 10000000}])

    cell = mod.ArmCell("A1_dip_fak", "dip", "fak", latency_ms=0)
    # Seed 30s high at 0.50 then drop to 0.45
    up.apply_snapshot(epoch_ms + 2_000, [{"price": 490000, "size": 10000000}], [{"price": 500000, "size": 10000000}])
    up.apply_snapshot(epoch_ms + 4_000, [{"price": 440000, "size": 10000000}], [{"price": 450000, "size": 10000000}])

    # Before TRADING_START_MS (5s): blocked
    cell.maybe_trigger(epoch_ms + 4_000, epoch_ms, books)
    assert not cell.pending

    # At 6s: fires 10 shares
    cell.maybe_trigger(epoch_ms + 6_000, epoch_ms, books)
    cell.advance_clock(epoch_ms + 6_000, expiry_ms, books)
    assert math.isclose(cell.q["Up"], 10.0)

    # Cooldown: at 7s (1s later) blocked
    cell.maybe_trigger(epoch_ms + 7_000, epoch_ms, books)
    assert not cell.pending

    # Fill to imbalance cap 30
    cell.maybe_trigger(epoch_ms + 8_500, epoch_ms, books)
    cell.advance_clock(epoch_ms + 8_500, expiry_ms, books)
    cell.maybe_trigger(epoch_ms + 11_000, epoch_ms, books)
    cell.advance_clock(epoch_ms + 11_000, expiry_ms, books)
    assert math.isclose(cell.q["Up"], 30.0)

    # At 30 imbalance: blocked
    cell.maybe_trigger(epoch_ms + 14_000, epoch_ms, books)
    assert not cell.pending

    # After 270s: blocked
    cell2 = mod.ArmCell("A2_bal48_fak", "bal48", "fak", latency_ms=0)
    cell2.maybe_trigger(epoch_ms + 271_000, epoch_ms, books)
    assert not cell2.pending


def test_end_to_end_synthetic_two_window_replay_and_gates() -> None:
    e1 = 1_797_733_800
    e2 = 1_797_734_100
    s1 = f"btc-updown-5m-{e1}"
    s2 = f"btc-updown-5m-{e2}"
    winners = {s1: "Up", s2: "Down"}

    lines = [
        _disc_line(e1 * 1000 + 100, s1),
        _book_line(e1 * 1000 + 6_000, "Up", [(0.44, 20.0)], [(0.45, 20.0)]),
        _book_line(e1 * 1000 + 6_000, "Down", [(0.54, 20.0)], [(0.55, 20.0)]),
        _book_line(e1 * 1000 + 7_000, "Down", [(0.49, 20.0)], [(0.50, 20.0)]),
        _trade_line(e1 * 1000 + 7_200, "Up", "Sell", 0.44, 5.0),
        _disc_line(e2 * 1000 + 100, s2),
        _book_line(e2 * 1000 + 6_000, "Up", [(0.46, 20.0)], [(0.47, 20.0)]),
        _book_line(e2 * 1000 + 6_000, "Down", [(0.49, 20.0)], [(0.50, 20.0)]),
        _book_line(e2 * 1000 + 7_000, "Down", [(0.47, 20.0)], [(0.48, 20.0)]),
    ]
    out = mod.run_replay(iter(lines), winners, progress_every=0)
    assert out["metadata"]["windows_complete"] == 2
    assert out["metadata"]["slug_exact_match"] is True
    assert out["diagnostic_d0"]["snapshots_both_populated"] >= 2

    for arm_id, _, _ in mod.ARMS:
        for lat in mod.LATENCIES_MS:
            cell = out["results"][arm_id][str(lat)]
            assert cell["accounting_diff_usd"] < 1e-9
            assert cell["max_window_recon_diff_usd"] < 1e-9
        # Only 2 windows < 100 active -> must fail c1_coverage
        assert out["gates_150ms_0pct_rebate"][arm_id]["criteria"]["c1_coverage"] is False
    assert out["verdict"] == "NO_GO"
