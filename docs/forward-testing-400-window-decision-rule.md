# 400-Window Decision Rule — Pre-Registration

**Status:** pre-registration. Written before the 400-window dataset exists.
**Campaign:** `fwd-20261128-cand_b_v1`.
**Written:** 2026-11-29.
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
| Window count | 15 requested and 15 observed |

Excluded without exception:

- Captures with `integrity_ok == false`.
- The quarantined incomplete capture.
- Windows missing from either run.
- Any window where the paired replay reports an ordering or input mismatch.

**Target:** 400 accepted windows, which is 27 complete captures at 15 windows each.

**Day requirement:** at least 10 distinct UTC dates, and at least 3 captures on each included date.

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

The notional-weighted return is `sum(delta) / sum(notional_deployed)`, where notional is the sum of `price × shares` over baseline fills in the window.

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
| Worst single-window loss | `>= -$0.50` difference against baseline |
| Flatten attempts that failed | must be `0` |
| Stranded residual shares | must not exceed baseline |
| Residual dust ticks | must not exceed baseline |
| Fees paid | must be `0` |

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

Observed on the 120 paired windows available on 2026-11-29. These are observed values, not assumptions.

| Quantity | Value | Source |
|---|---|---|
| Mean notional-weighted return per window | `+0.249%` | Observed |
| Standard deviation of per-window return | `9.82%` | Observed, bootstrap |
| 95% confidence interval of the mean | `[-1.560%, +1.983%]` | Observed, bootstrap, 8,000 resamples |
| Ratio `sigma / mu` | `39.4` | Derived |

### 4.2 Sample size arithmetic

For a target 95% confidence half-width `E`, with infinite population:

```
n = (z * sigma / E)^2
```

| Target half-width | `n` |
|---|---|
| `±1.0%` | 370 |
| `±0.5%` | 1,480 |
| `±0.2%` | 9,252 |

The 400-window target corresponds to `±0.96%` at 95% confidence.

### 4.3 What 400 windows achieves

| Question | Answer at 400 windows |
|---|---|
| Half-width of 95% CI | `±0.96%` |
| Can the interval exclude zero if `mu = 0.249%`? | No |
| Probability of `p < 0.05` if `mu = 0.249%` | approximately `7%` |
| Windows needed for 80% power at `mu = 0.249%` | approximately `12,200` |

The last row is the important one. At the measured effect size, 400 windows is a **precision** choice, not a power choice.

State the consequence plainly: 400 windows bounds the effect. It does not prove the effect exists.

### 4.4 Sensitivity

The required sample size scales as `(sigma / mu)^2`. A fourfold drop in `mu` raises the requirement sixteenfold.

| Assumed `mu` | Windows for 80% power, `sigma = 9.82%` |
|---|---|
| `1.0%` | 760 |
| `0.5%` | 3,050 |
| `0.25%` | 12,200 |

The design was sized for a `mu` near `1%`. The measured `mu` is `0.249%`. This document records that gap rather than hiding it.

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

**GO** means the interval excludes zero and the effect exceeds half a percent per window. At the measured `mu`, this verdict is unlikely at 400 windows. It becomes reachable if the effect grows.

**CONDITIONAL** means the direction is positive but the magnitude is not resolved. Spending more windows is justified only because the interval already excludes zero.

**NO-GO** means the interval excludes zero on the negative side, or the candidate adds risk. Retire it. Do not tune parameters to rescue it.

**UNDETERMINED** is the expected verdict at the measured effect size. It is a legitimate outcome, not a failure of the campaign. It means the effect is smaller than the design can resolve.

### 5.2 Explicit prohibition

Do not change the metric, the thresholds, the window count, or the day requirement after unblinding. If a change is needed, write a new pre-registration with a new window count, and disclose the earlier attempt.

---

## 6. Confidence intervals

Use bootstrap resampling of windows, 10,000 resamples, seeded.

Report two intervals:

1. **Window-level.** Resample windows independently. This interval is too narrow when windows within a day correlate.
2. **Day-clustered.** Resample whole UTC dates. This interval is the binding one.

Report the day-clustered interval as the primary. If the two intervals disagree on the verdict, the verdict is **UNDETERMINED**.

Do not use a normal approximation for a metric with 70% zero values. Use the bootstrap.

---

## 7. Threats to validity, recorded in advance

These are known properties of the data before the 400-window result arrives.

### 7.1 The current dataset comes from one day

The 120 paired windows available on 2026-11-29 are 8 captures, all on 28 November. Every informative window in that dataset is on one UTC date.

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

This is why section 2 requires 10 distinct dates.

### 7.3 Most windows carry no information

Observed on 120 windows:

| Category | Windows | Share |
|---|---|---|
| No fills in either run | 83 | 69.2% |
| Identical fills in both runs | 31 | 25.8% |
| Different fills | 6 | 5.0% |

In the 114 tie windows the fill count differs by exactly zero. The gate suppressed 13,170 entries across 120 windows and changed no fill in those windows.

Consequence: the informative sample is far smaller than the window count. 400 windows contain roughly 20 informative windows at the observed rate.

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
| Windows per capture | 15 |
| Capture protocol | [forward-testing-smoke-test-and-collection-protocol.md](forward-testing-smoke-test-and-collection-protocol.md) |

No strategy parameter changes during collection. No change to the binary. No change to the gate thresholds.

---

## 9. Reporting

The verdict report states, in this order:

1. Accepted windows, captures, distinct dates.
2. Primary result: mean difference, window-level CI, day-clustered CI.
3. Notional-weighted return with CI.
4. Secondary metrics, each with a sign and a count.
5. Guardrail table, pass or fail per row.
6. Verdict, from section 5.
7. Actions taken.

Label every number as **Observed**, **Derived**, or **Interpretation**.

If the verdict is **UNDETERMINED**, the report states what sample size and effect size would be required to settle the question. It does not recommend more collection as a default.
