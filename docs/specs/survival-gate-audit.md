# Survival Gate Audit — G1 to G6

Status: `[Observed]` audit, plus two `[Implemented]` code fixes on 2026-12-10.
Scope: the six survival gates that blocked all `49` Stage 2 configs.

## 1. Why this audit exists

Stage 2 ran `18` blocks over `553` windows at `0%` and `3%` rebate.
No config was approved. `45/49` had positive Net and `31/49` had positive out-of-sample Net.
The gate table, not the strategy, stopped every promotion.
So the gates must be checked before the result is read as a verdict on the strategy.

## 2. Method

- Source: the `0%` tier rows of all `18` `summary.txt` files under `logs/sweeps/stage2-win-fix/` and `stage2-kellyfix/`.
- Each gate was evaluated from its own measured value, not from the first-failed label.
- Provenance: the gate rules come from `docs/specs/strategy-verification-spec.md`.
  That document states it adapts a framework from a YouTube video, with no calibration study.
- Pass counts at `0%` rebate:

| Gate | Rule | Pass | Measured spread |
| :--- | :--- | ---: | :--- |
| G1 | In-sample Net `> 0` | 45/49 | 4 configs negative |
| G2 | Out-of-sample Net `> 0` | 31/49 | min `-$43.0`, median `+$12.6`, max `+$90` |
| G3 | OOS retention `>= 50%` | 23/49 | spec labels this gate "planned, not enforced" |
| G4 | Max drawdown `<= 25%` | 18/49 | min `6%`, median `71%`, max `159%` |
| G5 | Drag `<= 30%` and tail `<= 50%` | 0/49 | drag min `34%`, tail min `65%` |
| G6 | Neighbour profitability `>= 60%` | 19/49 | proxy for the plateau test |
| All six | — | 0/49 | — |

## 3. Findings by gate

### G1 — sound
In-sample Net `> 0` is the minimum claim: the sample made money.
Keep it. No change.

### G2 — sound, but the sample was not a holdout
Out-of-sample Net `> 0` is a fair question. The defect was the split, not the question.
The chronological last `30%` was `166` windows: `37` Dec 01 + `89` Dec 02 + `16` Dec 07 + `24` Dec 08.
It held stress days and no calm day. Every config inherited the same tail.
That is why OOS ranged from `-$43` to `+$90` and `18/49` failed.
Fix: seeded random `70/30` over window order, `200` repeats, gate on the median.
The chronological tail stays in the run record as `ChronOOSNum`, as a diagnostic.

### G3 — defective in authority, not in math
The spec says `[Planned gate]` and "a G3 result is a scoreboard reading rather than a satisfied gate".
`Evaluate-SurvivalGateRow` enforces it anyway, and it can produce `FAIL(G3)`.
The retention measure also compares a `30%` slice with a `70%` slice of one sample, which is noisy: the promoted `#6/9` read `162%`, then `99.88%`, then `11.66%` on a bigger sample.
A gate must not bind while its own spec calls it planned.
Fix needed: a written decision. Either enforce it as a registered gate or report it only.
This audit does not change G3 authority. That is an owner decision.

### G4 — defective, now fixed
Old code: `MaxDD = (peak − trough of cumulative PnL) / allocated capital × 100`.
Allocated capital was one window of `V_max` (`$25` to `$100`), or the bankroll.
So a `$30` dip after `$250` of gains read as `60%`, and the metric grew with sample length.
That is not drawdown. Over `553` windows it almost always failed.
Normal drawdown is the peak-to-trough fall as a share of the value at the peak:
`(peak equity − equity) / peak equity`. A fall from `$1,500` to `$1,000` is `33%`.
See [Investopedia](https://www.investopedia.com/terms/m/maximum-drawdown-mdd.asp) and the [IBKR VAMI formula](https://www.ibkrguides.com/portfolioanalyst/risk-measures-and-exposure-white-paper-llc.pdf).
Implemented: equity starts at allocated capital, PnL is added in chronological order, and `MaxDD` is the largest peak-to-trough percentage.
The `25%` threshold is unchanged. It now has a meaning.

### G5 — unreachable on this sample
Measured drag minimum is `34%` against a `30%` cap. Measured tail minimum is `65%` against a `50%` cap.
No config can pass, so the gate carries no information and it is the only reason `13` extra blocks reran without changing a verdict.
The two rules are also mislabelled in the summary as one cell.
Fix needed: calibrate the caps on Stage 1, or demote G5 to a reported risk measure.
This audit does not change the threshold. A threshold change needs a pre-registered calibration.

### G6 — low information
The neighbour score is `19/49` and the spec itself says there is no `±1` collapse test.
A `60%` cut on a proxy is not a plateau test.
Keep it as a diagnostic until the real `±1` test exists.

## 4. What changed in code

1. `scripts/sweep-params.ps1` — `Get-SurvivalInputs` now computes drawdown against peak equity.
2. `scripts/sweep-params.ps1` — `Get-RandomSplitSummary` draws the `70/30` split from a fixed-seed shuffle (`20261210`), repeats it `200` times, and the gate reads the median. The equity path stays chronological.
3. `docs/specs/strategy-verification-spec.md` §2.2 and §5.1 item 2 now state both rules.

Tests: `scripts/sweep-style.tests.ps1` covers the `33.3%` peak-fall case, the `18.18%` and `9.52%` fallback cases, split determinism, and equal-window retention.

## 5. What this does not fix

- G5 is still unreachable. Stage 2 stays at `0` promotions until the cap is calibrated or demoted.
- G3 still binds, but only on the chronological tail. The spec now says so: the tail is not a locked holdout, because Stage 2 already spent that data.
- A random split is not new evidence. `92.8%` of the `553` windows were inspected in earlier campaigns, so only Stage 6 fresh captures supply untouched data.
- The threshold set still has no calibration study. That is the largest remaining weakness.

## 6. Recommendation

Pre-register one amendment before any Stage 2 rerun:

1. G4 = peak-equity drawdown (done).
2. G2 = median of the seeded random `70/30` split (done).
3. G5 = report-only for this sample (`-G5ReportOnly`, the cell reads `REPORT`). Done; see `tournament/stage-2/plan.md` §3.3.
4. G3 = read the chronological tail, normalized per window, so `50%` means the same edge per window on both sides. Done; `G3` stays a gate.
5. G6 = report only until a `±1` collapse test exists. Not done; `G6` still gates.

Then rerun the `18` blocks once and read the new verdict counts.
Read the new counts before you retire a family. A `0` promotion count is not evidence on its own: several gates can block the same row, and missing measurements read `UNDERPOWERED`. Inspect each row's first failed gate in the rerun, then attribute the outcome to Net, OOS retention or another measure before any parameter family retires.

## References

- Standard drawdown: Investopedia, <https://www.investopedia.com/terms/m/maximum-drawdown-mdd.asp>
- VAMI drawdown formula: IBKR, <https://www.ibkrguides.com/portfolioanalyst/risk-measures-and-exposure-white-paper-llc.pdf>
- Random versus purged time-series splits: ML4T Diagnostic, <https://www.ml4trading.io/docs/diagnostic/user-guide/cross-validation>
- Peak-equity drawdown implementation: PerformanceAnalytics `maxDrawdown`, <https://search.r-project.org/CRAN/refmans/PerformanceAnalytics/help/maxDrawdown.html>
