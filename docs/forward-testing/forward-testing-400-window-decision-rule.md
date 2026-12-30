# 400-Window Decision Rule — Pre-Registration

**Status:** pre-registration. Written before the 400-window dataset exists.
**Campaign:** `fwd-20261128-cand_b_v1`.
**Written:** 2026-11-29. **Amended:** 2026-11-29, see section 10.
**Executable form:** [../scripts/forward_window_verdict.py](../../scripts/forward_window_verdict.py).
**Purpose:** fix the decision rule, the metric, and the sample size before any verdict is visible.

Read this document before looking at the 400-window result. Its value depends on that order.

---

## 1. What this document decides

The campaign tests one candidate against one baseline on identical recorded tapes.

- **Baseline:** shipped defaults.
- **Candidate:** shipped defaults plus the flat-only `admit-cancel` entry-toxicity gate.

This document fixes four things in advance:

1. Which dataset counts.
2. Which metric is primary.
3. The sample size and what it can settle.
4. The verdict thresholds and what action follows each verdict.

Everything else is diagnostic.

---

## 2. Dataset definition

A **window** is one 5-minute `btc-updown-5m` market window, evaluated in a paired replay of a recorded capture.

A window enters the dataset only if all of these hold:

| Condition | Check |
|---|---|
| Capture integrity | `integrity_ok == true` in metadata |
| Complete windows | `complete == true` for both runs |
| Paired replay | `all_passed == true` in the paired verification report |
| Determinism | `baseline_run2` reproduces `baseline_run1` |
| Both runs present | `scripts/build_paired_dataset.py` aborts on a window count or slug mismatch |

Excluded without exception:

- Captures with `integrity_ok == false`.
- The quarantined incomplete capture.
- Windows missing from either run.
- Any window where the paired replay reports an ordering or input mismatch.

**Partial captures.** A capture enters every window that passes the per-window checks above. A capture may request 15 windows and retain fewer, because the capture filter drops a broken window on its own. A per-window drop does not invalidate the capture or its remaining windows.

**Why a per-window drop is safe.** The capture filter reads four signals: window completeness, CLOB readiness, ring overflow, and feed gaps. It never reads fills or PnL. A drop cannot select on the outcome.

**Guardrail.** If the capture filter ever reads fills, PnL, or any outcome-derived value, partial captures become selection. Section 2 must then be revoked for partial captures.

**Enforcement.** Run `scripts/forward_window_verdict.py --campaign-dir <campaign dir>`.
The runner reads `metadata/*.metadata.json` and `reports/*.paired_verification.json`.
It rejects every capture that fails a row of the table above.
It reports the rejected windows and captures with the failing condition.
It reports the windows the capture filter dropped, with the count per reason.
A window whose capture is unknown to the campaign is rejected.

**Rebuild.** Run `scripts/build_paired_dataset.py --campaign-dir <campaign dir>`.
It reads the paired reports, follows each run `jsonl_path`, and writes `windows_paired.json` and `fills.json`.
The output for the 135-window dataset matches the previous extraction byte for byte.

**Target:** 400 accepted windows, which is about 27 captures of 15 windows each.

**Day requirement:** at least 3 distinct UTC dates (Amendment 5), and at least 3 captures on each included date.

The day requirement is not cosmetic. See section 7.

---

## 3. Metrics

Every metric is computed on all 400 windows. No metric is computed on a subset selected after seeing the outcome.

### 3.1 Primary

**Paired realized PnL difference per window**, in USD:

```
delta_i = candidate_realized_pnl_i - baseline_realized_pnl_i
```

Report the mean, the 95% confidence interval, and the notional-weighted return.

**Notional** is the sum of `price × shares` over baseline fills in the window.
A baseline fill is a `fills.json` row labelled `baseline_run1` by `build_paired_dataset.py`.

**Return** is `delta_i / notional_i`. The notional-weighted return is `sum(delta) / sum(notional)`.

Because notional varies by window, report both the per-window mean return and the notional-weighted return. The verdict uses the per-window mean.

`scripts/forward_window_verdict.py` computes all of this from `windows_paired.json` and `fills.json`.

### 3.2 Secondary

| Metric | Question |
|---|---|
| Notional-weighted return | Profit per dollar deployed |
| Fill count difference | Does the gate change activity volume |
| Merge count difference | Does the gate change pair recycling |
| Estimated rebate difference | Does the gate reduce rebate income |
| Settlement PnL difference | Does the gate change directional exposure |

### 3.3 Risk guardrails

These are pass/fail, not statistical. Any breach blocks promotion regardless of the primary result.

| Guardrail | Limit |
|---|---|
| Worst single-window loss | candidate worst `>=` baseline worst, over the same windows |
| Flatten attempts that failed | must be `0` |
| Stranded residual shares | must not exceed baseline |
| Residual dust ticks | must not exceed baseline |
| Fees paid | must be `0` |

The tail guardrail compares the two runs on identical windows. It does not use a fixed dollar cap. Section 10 explains why.

### 3.4 Diagnostic only

Not part of the verdict:

- Gate evaluations, activations, suppressions per window.
- Fill-level markout at 1s and 5s.
- Queue depth state at submit.
- Spread and trailing-flow distributions at activation.

These explain the result. They do not decide it.

---

## 4. Sample size and statistical power

### 4.1 Measured inputs

Observed on the 135 accepted windows from 9 captures, on 2026-11-29. `scripts/forward_window_verdict.py --campaign-dir` produces every row. These are observed values, not assumptions.

| Quantity | Value | Source |
|---|---|---|
| Mean return per window | `+1.229%` | Observed |
| Standard deviation of per-window return | `12.895%` | Observed |
| Coefficient of variation `sigma / mu` | `10.49` | Derived |
| Window-level 95% CI | `[-0.122%, +3.705%]` | Observed, bootstrap, 10,000 resamples |
| Day-clustered 95% CI | `[-0.156%, +1.402%]` | Observed, two UTC dates |
| Baseline notional per window | `$5.2578` | Observed |
| Mean delta per window | `$0.064613` | Observed |
| Standard deviation of delta | `$0.678018` | Observed |

The interval is wider above the mean than below it. The distribution is right-skewed, because most windows are ties and a few carry large gains.

### 4.2 Sample size arithmetic

For a target 95% confidence half-width `E`, with infinite population:

```
n = (z * sigma / E)^2
```

| Target half-width | `n` |
|---|---|
| `±1.0%` | 639 |
| `±0.5%` | 2,555 |
| `±0.2%` | 15,971 |

The 400-window target corresponds to `±1.26%` by this formula.

### 4.3 What 400 windows achieves

| Question | Answer at 400 windows |
|---|---|
| Half-width of 95% CI | `±1.26%` by formula, `±1.11%` when scaled from the observed bootstrap |
| Can the interval exclude zero if `mu = 1.229%`? | No by the formula, which needs `mu >= 1.26%` |
| Probability of `p < 0.05` if `mu = 1.229%` | approximately `48%` |
| Windows needed for 80% power at `mu = 1.229%` | approximately `864` |
| Windows needed for **GO** at `mu = 1.229%` | approximately `1,200` |

State the consequence plainly: 400 windows separates **CONDITIONAL** from **UNDETERMINED** only when the scaled bootstrap width holds. It does not reach **GO** at the current effect size.

#### 4.3.1 Required windows at other SD values

The SD is measured, not assumed. It moves as windows accumulate. Sections 4.1 and 4.2 use the 135-window sample. The rows below use the 161-window sample of `2026-11-29T20:31Z`.

Table: solve `n = (z * sigma / E)^2` for each SD value.

| Window SD | Windows for `±1%` | Windows for `±0.5%` | Half-width at 400 |
|---|---|---|---|
| `4.22%` | 68 | 274 | `±0.41%` |
| `6%` | 138 | 553 | `±0.59%` |
| `8%` | 246 | 983 | `±0.78%` |
| `10%` | 384 | 1,537 | `±0.98%` |
| `11%` (current `10.998%`) | 465 | 1,859 | `±1.08%` |
| `12%` | 553 | 2,213 | `±1.18%` |
| `14%` | 753 | 3,012 | `±1.37%` |
| `16%` | 983 | 3,934 | `±1.57%` |

400 windows reaches `±1%` only while the SD stays at or below `10.204%`. The 161-window sample measures `10.998%`.

State any planned sample size with the SD it assumes. The SD is not known in advance.

#### 4.3.2 Concentration of the delta

The 161 usable windows hold `+$8.9472` of total delta. That delta does not spread across them.

| Window | Return | Delta | Share of total delta |
|---|---|---|---|
| `btc-updown-5m-1795882200` | `+129.46%` | `+$7.8000` | `87.2%` |
| `btc-updown-5m-1795974300` | `+38.29%` | `+$2.3068` | `25.8%` |
| `btc-updown-5m-1795899900` | `+16.47%` | `+$0.9923` | `11.1%` |

These three windows sum to `124.1%` of the total delta.

One window sets the mean and the SD together:

| Sample | `n` | Mean return | SD | Windows for `±1%` | Windows for the CI to exclude zero |
|---|---|---|---|---|---|
| All windows | 161 | `+0.922%` | `10.998%` | 465 | 546 |
| Largest window removed | 160 | `+0.119%` | `4.219%` | 68 | 4,829 |

Leave-one-out tests that claim. Drop each window in turn, then rerun the section 5 classification:

| Check | Result |
|---|---|
| Samples | 161 |
| Final verdict changes | 0 |
| Window-level label changes | 0, all `UNDETERMINED` |
| Day-clustered label changes | 5, one `GO` and four `UNDETERMINED` |
| Window and day labels disagree | 157 of 161 |

The final verdict never moves. The two intervals disagree in 157 samples. The rule returns `UNDETERMINED` on disagreement, so a stable verdict is not evidence of a stable result.

Removal of the largest window drops the mean to `+0.119%`. That value sits below the `+0.25%` **CONDITIONAL** point floor.

#### 4.3.3 Why the day-clustered interval is fragile

The 161 windows span two UTC dates only. A bootstrap over two clusters produces three outcomes:

| Draw | Mean return | Probability |
|---|---|---|
| `11-28` twice | `+1.2234%` | 25% |
| one of each | `+0.9224%` | 50% |
| `11-29` twice | `+0.0411%` | 25% |

| Date | Windows | Mean return |
|---|---|---|
| `11-28` | 120 | `+1.2234%` |
| `11-29` | 41 | `+0.0411%` |

Each atom holds at least 25% of the mass. The 2.5 and 97.5 percentiles fall inside the outer atoms. The interval spans the two cluster means, not a sampling distribution.

The day-clustered `CONDITIONAL` label depends on `11-29` staying above zero. Removal of one `11-29` window moves the lower bound to `-0.92%`. Removal of another moves it to `+0.63%`.

The rule evaluates only after `3` distinct UTC dates exist (Amendment 5). This subsection shows why a date floor is needed at all.

### 4.4 Sensitivity

The required sample size scales as `(sigma / mu)^2`.

| Assumed `mu` | Windows for 80% power, `sigma = 12.895%` |
|---|---|
| `2.46%` | 216 |
| `1.23%` | 864 |
| `0.61%` | 3,455 |

`mu` must not be assumed to hold. The 135-window value rests on two captures, as section 7.2 shows. A drop of half in `mu` quadruples the sample requirement.

---

## 5. Verdict thresholds

Evaluated once, when 400 accepted windows exist.

| Verdict | Condition | Action |
|---|---|---|
| **GO** | 95% CI lower bound `>= +0.50%` and all guardrails pass | Promote the candidate to a separate holdout experiment |
| **CONDITIONAL** | 95% CI lower bound `> 0` and point estimate `>= +0.25%` and all guardrails pass | Continue collection to 1,500 windows before deciding |
| **NO-GO** | 95% CI upper bound `< 0`, or any guardrail breached | Retire this candidate |
| **UNDETERMINED** | Anything else | Report the interval. Do not promote, do not retire |

### 5.1 What each verdict means

**GO** means the interval excludes zero and the effect exceeds half a percent per window. At the measured `mu`, this needs roughly 1,200 windows, not 400.

**CONDITIONAL** means the direction is positive but the magnitude is not resolved. It is the plausible outcome at 400 windows. Spending more windows is justified only because the interval already excludes zero.

**NO-GO** means the interval excludes zero on the negative side, or the candidate adds risk. Retire it. Do not tune parameters to rescue it.

**UNDETERMINED** means the interval still contains zero, or a precondition failed. It is a legitimate outcome. It means the effect is smaller than the design can resolve, or the dataset is too thin.

### 5.2 Explicit prohibition

Do not change the metric, the thresholds, the window count, or the day requirement after unblinding. If a change is needed, write a new pre-registration with a new window count, and disclose the earlier attempt.

---

## 6. Confidence intervals

Use bootstrap resampling of windows, 10,000 resamples, seeded with `20261129`.

Report two intervals:

1. **Window-level.** Resample windows independently. This interval is too narrow when windows within a day correlate.
2. **Day-clustered.** Resample whole UTC dates. This interval is the binding one.

Report the day-clustered interval as the primary. If the two intervals disagree on the verdict, the verdict is **UNDETERMINED**.

The day-clustered interval needs at least two UTC dates. With one date the script reports `null` and refuses a verdict.

Do not use a normal approximation for a metric with 70% zero values. Use the bootstrap. The normal formula in section 4.2 exists only to size the collection.

---

## 7. Threats to validity, recorded in advance

These are known properties of the data before the 400-window result arrives.

### 7.1 The current dataset comes from one day

The 135 accepted windows available on 2026-11-29 are 9 captures on two UTC dates. 120 windows fall on 28 November and 15 on 29 November. Every informative window in that dataset is on one of those two dates.

### 7.2 Two single captures carry the whole current result

Observed per-capture realized PnL, in USD:

| Capture | Baseline | Candidate | Delta |
|---|---|---|---|
| 28-11 04:22 | `+0.8815` | `+0.8815` | `0` |
| 28-11 05:51 | `-2.3258` | `-2.9000` | `-0.5742` |
| 28-11 07:23 | `-1.8164` | `-1.8164` | `0` |
| 28-11 08:51 | `-0.6774` | `+0.0802` | `+0.7576` |
| 28-11 13:37 | `+1.3569` | `+1.3569` | `0` |
| 28-11 15:25 | `-1.3396` | `+6.4604` | `+7.8000` |
| 28-11 17:02 | `-2.3282` | `-2.3282` | `0` |
| 28-11 20:28 | `+0.4461` | `+1.3083` | `+0.8622` |
| 29-11 12:21 | `+10.0385` | `+9.9156` | `-0.1229` |
| **Total** | `+4.2356` | `+12.9583` | `+8.7227` |

Two facts follow.

**Fact 1.** One capture supplies `89.4%` of the PnL difference: `+7.8000` of `+8.7227`.

**Fact 2.** One capture supplies all of the absolute profit. On 28 November the baseline lost `$5.8029`. The single 29 November capture earned `+$10.0385`, and its PnL difference is `-0.1229`.

The absolute result and the relative result rest on two different captures, on two different dates.

This is why a date floor exists. Amendment 5 lowers that floor from `10` to `3`.

### 7.3 Most windows carry no information

Observed on 135 windows:

| Category | Windows | Share |
|---|---|---|
| No fills in either run | 93 | 68.9% |
| Identical fills in both runs | 34 | 25.2% |
| Different fills | 8 | 5.9% |

In the 127 tie windows the fill count differs by exactly zero. The gate suppressed 14,865 entries across 135 windows and changed no fill in those windows.

Consequence: the informative sample is far smaller than the window count. 400 windows contain roughly 24 informative windows at the observed rate.

### 7.4 The gate can add fills, not only remove them

One window shows `0` baseline fills and `3` candidate fills. Cancelling a resting quote frees a slot, and the strategy re-quotes.

Report the direction of the fill-count difference. Do not assume the gate only subtracts.

---

## 8. Frozen inputs

| Item | Value |
|---|---|
| Experiment | `fwd-20261128-cand_b_v1` |
| Engine commit | `7059363ae2a93f64cda376ee3a1dbbafd736e68a` |
| Binary SHA-256 | `a027c322fd8167393186768811b53c49d354f879be48f51a32f76c1c87742cdf` |
| Window length | 300 s |
| Windows per capture | 15 requested, every retained window enters |
| Bootstrap seed | `20261129`, 10,000 resamples |
| Capture protocol | [forward-testing-smoke-test-and-collection-protocol.md](forward-testing-smoke-test-and-collection-protocol.md) |

No strategy parameter changes during collection. No change to the binary. No change to the gate thresholds.

---

## 9. Reporting

The verdict report states, in this order:

1. Accepted windows, captures, distinct dates, and windows dropped by the capture filter.
2. Primary result: mean difference, window-level CI, day-clustered CI.
3. Notional-weighted return with CI.
4. Secondary metrics, each with a sign and a count.
5. Guardrail table, pass or fail per row.
6. Verdict, from section 5.
7. Actions taken.

Label every number as **Observed**, **Derived**, or **Interpretation**.

If the verdict is **UNDETERMINED**, the report states what sample size and effect size would be required to settle the question. It does not recommend more collection as a default.

---

## 10. Amendment log

Amendments 1 to 4 were made on 2026-11-29, before any verdict existed and before the 400-window dataset was collected. They precede section 5.2. Amendment 5 was made on 2026-12-01, after the `UNDETERMINED` report at 263 windows was read. Section 5.2 names the day requirement as a value that must not change after unblinding. Amendment 5 changes it anyway, by owner decision. Amendment 5 is therefore a recorded exception to section 5.2, not a compliant pre-registration. It is disclosed here so that no later reader treats the `3`-date floor as pre-registered. The verdict it produces carries that caveat.

### Amendment 1 — tail guardrail

**Was:** worst single-window loss `>= -$0.50` against baseline.

**Now:** candidate worst single-window realized PnL `>=` baseline worst, over the same windows.

**Reason.** A fixed dollar cap is a function of sample size. The expected worst window grows with the number of windows. At 400 windows the expected worst difference is `-$1.80` to `-$2.30` even when the candidate carries no new tail risk. The cap would therefore fail mechanically on a larger sample.

**Evidence.** Observed on 120 windows: baseline worst `-$7.8000`, candidate worst `-$5.6952`, worst difference `-$0.5742`, standard deviation of the difference `$0.718029`. The candidate improves the worst window. The fixed cap failed this dataset while the relative test passed it.

### Amendment 2 — section 4 inputs

**Was:** `mu = 0.249%`, `sigma = 9.82%`, `n = 370` for `±1%`.

**Now:** `mu = 1.448%`, `sigma = 14.106%`, `n = 764` for `±1%`.

**Reason.** The first pair mixed two different statistics. `0.249%` was the mean of per-window ratios. `9.82%` was the coefficient of variation of the USD series. Their ratio, `39.4`, belongs to neither. No artifact reproduces that pair together.

**Evidence.** `scripts/forward_window_verdict.py` now computes both from `windows_paired.json` and `fills.json`. The coefficient of variation is `9.74`, close to the old `9.82%`, which identifies the confusion.

**Effect on the document.** The conclusion changes. The first version predicted no verdict at 400 windows. The corrected arithmetic predicts **CONDITIONAL** at 400 windows and **GO** at roughly 850. The verdict thresholds in section 5 are unchanged. Amendment 3 supersedes the `850`.

### Amendment 3 — section 4 inputs refreshed, section 2 enforced

**Was:** `mu = 1.448%`, `sigma = 14.106%`, `n = 764` for `±1%`, observed on 120 windows from 8 captures. The runner trusted whatever window file it received.

**Now:** `mu = 1.229%`, `sigma = 12.895%`, `n = 639` for `±1%`, observed on 135 accepted windows from 9 captures. The runner enforces section 2 and reports every rejection.

**Reason.** The runner now applies the section 2 acceptance table, and the dataset gained the 29 November capture. Section 4 must describe the dataset the runner measures.

**Evidence.** On the 11 recorded captures the gate accepts 9 and rejects 2. The quarantined 28 November capture fails `integrity_ok` and has no paired verification. The 13-window capture requested 13 windows and has no paired verification. The 135 accepted windows span two UTC dates. Amendment 4 removes the window-count reason from the second capture.

**Effect on the document.** The required sample grows. Windows for 80% power rise from `745` to `864`. Windows for **GO** rise from `850` to `1,200`. The day-clustered interval now exists. Amendment 2 loses its `745` and `850` figures to this one.

### Amendment 4 — a broken window no longer rejects its capture

**Was:** a capture entered the dataset only when 15 windows were requested and 15 observed. A capture that kept 13 of 15 was rejected whole.

**Now:** a capture enters every window that passes the per-window checks. A broken window is dropped alone. The capture stays admissible. Section 2 no longer counts windows per capture.

**Reason.** The count rule discarded good data. On `29-11_14-20-42Z_1h19m19s_13w` the capture filter dropped two windows for feed gaps: `btc-updown-5m-1795963800` (`feed_gap_events(disconnects=1,stale_timeouts=1)`) and `btc-updown-5m-1795966500` (`feed_gap_events(disconnects=1)`). The other 13 windows are complete and clean. A broken window is not a reason to discard 13 good ones.

**Evidence.** `forward_test_pipeline.py` retains a window on four signals only: `incomplete_window`, `clob_ready_missing`, `ring_overflow_events`, and `feed_gap_events`. It reads no fill and no PnL. The record lives in the metadata field `truncation.excluded_window_reasons`. The 13-window capture now fails section 2 on one condition only: `no_paired_verification`. It enters after a paired replay reports `all_passed`.

**Effect on the document.** No accepted window changes. All 9 accepted captures hold 15 of 15, so the dataset stays at 135 windows on two dates and the verdict stays `UNDETERMINED`. The 13 retained windows from 29 November join the dataset after their replay.

### Amendment 5 — date floor reduced from 10 to 3

**Was:** at least 10 distinct UTC dates.

**Now:** at least 3 distinct UTC dates. The 400-window floor is unchanged.

**Reason.** Owner decision. The 10-date floor required about 4 more recording days for no decision gain. At 400 windows the window-level half-width is about `±1.03%` against a mean of `+0.3995%`, so the verdict is `UNDETERMINED` by arithmetic. Extra dates cannot change that.

**Evidence.** Snapshot `2026-11-30T22:14Z`: 263 usable windows on 3 UTC dates, `+$8.3549` total delta, `+$0.031768` per window, return standard deviation `10.5472%`, window CI `[-0.7838%, +1.7453%]`, day-clustered CI `[-1.9280%, +1.7144%]`, 427 windows needed for `±1%`, and all six guardrails pass.

**Effect on the document.** The date gate stops blocking at 3 dates. The verdict stays `UNDETERMINED` at 263 windows and at 400 windows. No threshold, metric, or window count changes.
