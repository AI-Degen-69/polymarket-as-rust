from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tournament"))
import sweep_row

SUMMARY = """\
Captures: 12 (903w total) | V_max=$50 | Base=20sh | MaxPair=$0.98 | Decay=conservative
Latency  : 20 ms wire delay on place and cancel (--latency-ms)
CONFIG PARAMETERS (ranked by Net @ 0% Rebate desc)
  Rank | Config | Gamma | Bankroll
  -----+--------+-------+----------
     1 |   #1/2 |  0.12 |  large ($1000)
     2 |   #2/2 |  0.25 |  off
CONFIG LEADERBOARD - PERFORMANCE METRICS (sorted by Net @ 0% Rebate desc)
  Rank | Config | Deployed | Pairs | Returned | Win | Gross ROI / P&L | Fees | Net @ 0% Rebate | Rebate @ 3% | Net @ 3% Rebate | End Equity
     1 |   #1/2 |   $100.00 |  10.0 |   $110.00 | 55% |  +$10.00/+10.00% |  $0.00 |  +$10.00/+10.00% |  $0.30 |  +$10.30/+10.30% |  $260.00
     2 |   #2/2 |   $100.00 |  10.0 |   $101.00 | 50% |   +$1.00/+1.00% |  $0.00 |   +$1.00/+1.00% |  $0.30 |   +$1.30/+1.30% |  $251.00
  STRATEGY VERIFICATION - G1-G6 SURVIVAL GATES
     1    0%    +$10.00     +$5.00      80%/40%       8%     6%/19%      70%   APPROVED
     1    3%    +$10.30     +$5.30      82%/41%       8%     6%/19%      70%   APPROVED
     2    0%     +$1.00     +$0.50      10%/5%        9%     6%/19%      70%   FAIL(G3)
     2    3%     +$1.30     +$0.80      11%/6%        9%     6%/19%      70%   FAIL(G3)
  SPLIT DIAGNOSTICS - OOS_NET_0_USD random-median
     1    0%       600       303        +$4.00        +$6.00        +$5.00   random-median
     1    3%       600       303        +$4.30        +$6.30        +$5.30   random-median
     2    0%       n/a       n/a          n/a          n/a          n/a   none
"""


def _parse(tmp_path: Path) -> dict:
    p = tmp_path / "summary.txt"
    p.write_text(SUMMARY, encoding="utf-8")
    return sweep_row.parse_summary(p)


def test_parse_summary_sections(tmp_path: Path) -> None:
    r = _parse(tmp_path)
    assert r["head"] == {
        "captures": 12, "windows": 903, "vmax": 50.0, "base": 20.0,
        "maxpair": "980000", "latency": 20,
    }
    assert r["params"]["1"] == {"Gamma": "0.12", "Bankroll": "large ($1000)"}
    assert r["board"]["1"] == {
        "deployed": 100.0, "pairs": None, "returned": 110.0, "win": 55.0,
        "roi": 10.0, "net0": 10.0, "net3": 10.3, "equity": 260.0,
    }
    g = r["gates"][0]
    assert g["rank"] == 1 and g["tier"] == "0%" and g["verdict"] == "APPROVED"
    assert g["retention"] == 80.0 and g["retentionR"] == 40.0 and g["maxdd"] == 8.0
    assert r["splits"][(1, "0%")] == {
        "is_windows": 600, "oos_windows": 303, "oos_p10": 4.0,
        "chron_oos": 6.0, "chron_is": 5.0,
    }


def test_split_window_count_tolerates_na(tmp_path: Path) -> None:
    r = _parse(tmp_path)
    assert r["splits"][(2, "0%")]["is_windows"] is None
    assert r["splits"][(2, "0%")]["chron_is"] is None


def test_helpers() -> None:
    assert sweep_row.money("-$1,234.50") == -1234.5
    assert sweep_row.money("n/a") is None
    assert sweep_row.pct("n/a") is None
    assert sweep_row.sha256_of(Path(__file__).with_name("does-not-exist.txt")) is None
