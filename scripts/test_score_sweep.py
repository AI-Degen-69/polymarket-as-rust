#!/usr/bin/env python3
"""Unit tests for the log-label parsing in score_sweep.py.

The engine reworded its lifecycle block (`Net (0% reb)` became `Net P&L (no
reb)`, `EPOCH ROLLOVER` gained padding, `Notional $` gained a colon). A scorer
that only knows one wording reports every capture as `$0.00` and trips its own
integrity check. These tests pin both vintages on synthetic files.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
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
