#!/usr/bin/env python3
"""Unit tests for the log-label parsing in score_sweep.py.

The engine reworded its lifecycle block (`Net (0% reb)` became `Net P&L (no
reb)`, `EPOCH ROLLOVER` gained padding, `Notional $` gained a colon). A scorer
that only knows one wording reports every capture as `$0.00` and trips its own
integrity check. These tests pin both vintages on synthetic files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import score_sweep as scorer


CURRENT_LOG = """\
04:46:30Z T-209s [FILL]   [MAKER]    [T1] #113 BUY DN 3.27 @ 23c | Notional: $2.64           | Holding: 2.34/3.27
  EPOCH ROLLOVER   | btc-updown-5m-1795841100 -> awaiting-next | Winner: DOWN | Settle: +$0.00 | CumPnL: +$1.92
    Unrealized (MTM)              +$0.00 | Net P&L (no reb)              +$1.92 | Net + est rebate              +$1.93
"""

LEGACY_LOG = """\
04:46:30Z T-209s [FILL]   [MAKER]    [T1] #113 BUY DN 3.27 @ 23c | Notional $2.64           | Holding: 2.34/3.27
  EPOCH ROLLOVER | btc-updown-5m-1795841100 -> awaiting-next | Winner: DOWN | Settle: +$0.00 | CumPnL: +$1.92
    Unrealized (MTM)              +$0.00 | Net (0% reb)                  +$1.92 | Net + est rebate              +$1.93
"""


def _capture(tmp_path: Path, payload: str) -> Path:
    capture_dir = tmp_path / "2026-11-28_btc-updown-5m-1795841100_1w"
    capture_dir.mkdir(exist_ok=True)
    log_path = capture_dir / "g0p12_var-true_epx-0p65_ec-120.log"
    log_path.write_text(payload, encoding="utf-8")
    return log_path


def test_current_labels_parse(tmp_path: Path) -> None:
    run = scorer.parse_capture_log(_capture(tmp_path, CURRENT_LOG))
    assert run.net0 == 1.92
    assert [w.net for w in run.windows] == [1.92]
    assert run.windows[0].notional == 2.64


def test_legacy_labels_still_parse(tmp_path: Path) -> None:
    run = scorer.parse_capture_log(_capture(tmp_path, LEGACY_LOG))
    assert run.net0 == 1.92
    assert [w.net for w in run.windows] == [1.92]
    assert run.windows[0].notional == 2.64


TWO_WINDOW_LOG = """\
04:46:30Z T-209s [FILL]   [MAKER]    [T1] #30 BUY UP 0.01 @ 65c | Notional: $0.01           | Holding: 0.01/0
  EPOCH ROLLOVER   | btc-updown-5m-1 -> btc-updown-5m-2 | CumPnL: -$0.01
04:51:30Z T-209s [FILL]   [MAKER]    [T1] #31 BUY DN 2.50 @ 40c | Notional: $1.00           | Holding: 0/2.50
  EPOCH ROLLOVER   | btc-updown-5m-2 -> awaiting-next | CumPnL: +$1.00
    Unrealized (MTM)              +$0.00 | Net P&L (no reb)              +$1.00 | Net + est rebate              +$1.00
"""


def test_sub_half_share_window_is_not_active(tmp_path: Path) -> None:
    """A 0.01-share fill must not count as an active window."""
    run = scorer.parse_capture_log(_capture(tmp_path, TWO_WINDOW_LOG))
    assert [w.shares for w in run.windows] == [0.01, 2.50]
    assert [w.notional for w in run.windows] == [0.01, 1.00]

    cfg = scorer.ConfigRun(
        key="0.65/120",
        label="#1/1",
        rank=1,
        deployed=1.01,
        net0=1.00,
        net3=1.00,
        roi0_pct=99.0,
        is0=1.00,
        oos0=0.0,
        retain_pct=0.0,
        max_dd_pct=0.0,
        drag_pct=0.0,
        tail_pct=0.0,
        neighbor_pct=0.0,
        captures=[run],
    )
    scorer.compute_metrics(cfg)
    assert len([w for w in cfg.windows if w.notional > 0.0]) == 2
    assert cfg.metrics["profit_per_active_window"] == 1.00
    assert cfg.metrics["active_win_pct"] == 100.0


ORDER_LOG = """\
04:46:10Z T-209s [FILL]   [MAKER]    [T1] #1 BUY UP 0.015 @ 50c | Notional: $0.01           | Holding: 0.015/0
04:46:20Z T-209s [FILL]   [MAKER]    [T1] #2 BUY DN 0.141 @ 50c | Notional: $0.07           | Holding: 0/0.141
04:46:30Z T-209s [FILL]   [MAKER]    [T1] #3 BUY UP 0.344 @ 50c | Notional: $0.17           | Holding: 0.344/0
  EPOCH ROLLOVER   | btc-updown-5m-1 -> awaiting-next | CumPnL: -$0.25
    Unrealized (MTM)              +$0.00 | Net P&L (no reb)              -$0.25 | Net + est rebate              -$0.24
"""


def test_half_share_total_is_independent_of_fill_order(tmp_path: Path) -> None:
    """0.015 + 0.141 + 0.344 must count as exactly 0.5 shares."""
    run = scorer.parse_capture_log(_capture(tmp_path, ORDER_LOG))
    assert run.windows[0].shares_micro == 500_000
    assert run.windows[0].shares == 0.5


TRUNCATED_LOG = """\
04:46:10Z T-209s [FILL]   [MAKER]    [T1] #1 BUY UP 0.249 @ 50c | Notional: $0.12           | Holding: 0.249/0
04:46:20Z T-209s [FILL]   [MAKER]    [T1] #2 BUY DN 0.25 @ 50c | Notional: $0.13           | Holding: 0/0.25
  EPOCH ROLLOVER   | btc-updown-5m-1 -> awaiting-next | CumPnL: -$0.25
    Unrealized (MTM)              +$0.00 | Net P&L (no reb)              -$0.25 | Net + est rebate              -$0.24
"""


def test_jsonl_micro_shares_override_truncated_log(tmp_path: Path) -> None:
    """Two fills that print as 0.249 + 0.25 are 0.500 in the JSONL."""
    log_path = _capture(tmp_path, TRUNCATED_LOG)
    slug = "btc-updown-5m-1"
    fills = [
        {"event": "fill", "payload": {"market_slug": slug, "side": "BUY", "filled_shares_micro": 249_999}},
        {"event": "fill", "payload": {"market_slug": slug, "side": "BUY", "filled_shares_micro": 250_001}},
        {"event": "window_end", "payload": {"market_slug": slug, "window_index": 1}},
    ]
    log_path.with_suffix(".jsonl").write_text(
        "\n".join(json.dumps(f) for f in fills), encoding="utf-8"
    )

    run = scorer.parse_capture_log(log_path)
    assert run.windows[0].shares_micro == 500_000


def _uniform_configs(retains: list[float]) -> dict[int, scorer.ConfigRun]:
    """Nine configs whose every sub-metric sits at the same level."""
    keys = [k for dim in scorer.SUB_WEIGHTS.values() for k in dim]
    configs: dict[int, scorer.ConfigRun] = {}
    for i, retain in enumerate(retains, 1):
        cfg = scorer.ConfigRun(
            key=f"0.{60 + i}/105",
            label=f"#{i}/9",
            rank=i,
            deployed=0.0,
            net0=0.0,
            net3=0.0,
            roi0_pct=0.0,
            is0=0.0,
            oos0=0.0,
            retain_pct=retain,
            max_dd_pct=0.0,
            drag_pct=0.0,
            tail_pct=0.0,
            neighbor_pct=0.0,
        )
        cfg.metrics = {k: 50.0 for k in keys}
        cfg.metrics["retain_capped"] = retain
        configs[i] = cfg
    return configs


def test_retention_cap_saturation_is_a_tie() -> None:
    """Eight configs pinned to the 150 cap and one at 149 must tie.

    Min-max over that one-point range gave the capped eight 100 and the lone
    149 a 0. Worth 6 total points, it demoted 0.60/105 to second place on the
    769-window sweep despite the highest Net0.
    """
    configs = _uniform_configs([149.0] + [150.0] * 8)
    scorer.normalise(configs)
    assert {c.scores["retain_capped"] for c in configs.values()} == {100.0}


def test_real_spread_still_normalises() -> None:
    configs = _uniform_configs([150.0] * 9)
    for i, cfg in enumerate(configs.values()):
        cfg.metrics["net0"] = 10.0 * i
    scorer.normalise(configs)
    assert [c.scores["net0"] for c in configs.values()] == [
        0.0,
        12.5,
        25.0,
        37.5,
        50.0,
        62.5,
        75.0,
        87.5,
        100.0,
    ]
