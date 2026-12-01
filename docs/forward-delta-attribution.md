# Forward delta attribution

**Date:** 2026-12-01
**Source:** `.../forward-campaign-fwd-20261128-cand-b-v1/logs/forward-testing/fwd-20261128-cand_b_v1/analysis/windows_paired.json`
**Script:** `scripts/forward_delta_attribution.py`

## 1. Question

Does the campaign delta survive removal of its two largest windows?

## 2. Method

The script reads `windows_paired.json` and keeps only rows where `base_complete` and `cand_complete` are both true.

**Observed.** The file holds `279` rows. `278` rows pass both completeness flags.

The delta of a window is `paired_realized_diff_micro`. **Observed.** It equals `cand_net_pnl_micro - base_net_pnl_micro` on all `278` usable rows, with no mismatch. The two fields agree, so the figures below match the method in `PROJECT_STATE.md`.

**Observed.** The file was last written `2026-12-01T00:03:27Z`. SHA-256 prefix `9F55055CED4F4E31`.

**Observed.** The dataset spans three UTC dates: `11-28` with `120` windows, `11-29` with `69`, and `11-30` with `89`. Nineteen captures supply these windows.

Windows are ranked by absolute delta. "Largest" means the window with the largest absolute delta. Share is the window delta divided by the total delta.

**Observed.** `278` usable windows is the same count the verdict runner reports as `windows_used` on this dataset.

## 3. Observed

### 3.1 Whole campaign

| Figure | Value |
|---|---|
| Usable windows | `278` |
| Total delta | `+$7.5572` |
| Delta per window | `+$0.027184` |
| Exact ties | `245` |
| Positive | `18` |
| Negative | `15` |
| Mean return per window on `$7.9524` notional | `+0.3418%` |

**Derived.** `245` of `278` windows are exact ties, or `88.1%`. Only `33` windows carry a non-zero delta.

### 3.2 Top five windows by absolute delta

| Market | Date | Delta | Share of total |
|---|---|---|---|
| `btc-updown-5m-1795882200` | `11-28` | `+$7.8000` | `103.21%` |
| `btc-updown-5m-1796007600` | `11-30` | `+$7.6483` | `101.21%` |
| `btc-updown-5m-1795995300` | `11-29` | `-$5.2464` | `-69.42%` |
| `btc-updown-5m-1795978200` | `11-29` | `-$3.6985` | `-48.94%` |
| `btc-updown-5m-1795974300` | `11-29` | `+$2.3068` | `30.52%` |

**Derived.** The two largest windows sum to `+$15.4483`, which is `204.42%` of the total delta.

### 3.3 Removal test

| Set | Windows | Total delta | Delta per window | Mean return |
|---|---|---|---|---|
| All | `278` | `+$7.5572` | `+$0.027184` | `+0.3418%` |
| Largest removed | `277` | `-$0.2428` | `-$0.000877` | `-0.0110%` |
| Top two removed | `276` | `-$7.8911` | `-$0.028591` | `-0.3595%` |

**Derived.** The remaining `276` windows net `-$7.8911`.

### 3.4 By UTC date

| Date | Windows | Total delta | Delta per window | Ties | Pos | Neg | Top two removed |
|---|---|---|---|---|---|---|---|
| `11-28` | `120` | `+$8.8456` | `+$0.073713` | `114` | `4` | `2` | `+$0.0533` (`+$0.000452`) |
| `11-29` | `69` | `-$10.5793` | `-$0.153323` | `57` | `4` | `8` | `-$1.6344` (`-$0.024394`) |
| `11-30` | `89` | `+$9.2909` | `+$0.104392` | `74` | `10` | `5` | `-$0.2674` (`-$0.003074`) |

**Derived.** The three date totals sum to `+$7.5572`. The busiest date holds `15` non-tie windows out of `89`.

## 4. Interpretation

**Interpretation.** The answer to the question is no. The campaign delta does not survive removal of its two largest windows. It flips from `+$7.5572` to `-$7.8911`.

**Interpretation.** The positive total is two windows, not a repeatable per-window effect. The other `276` windows net a loss of `-$7.8911` between them.

**Interpretation.** The sign already flips when only the largest window is removed. The result is not sensitive to which of the two windows is called first.

**Interpretation.** The per-date split shows the same shape. Each date's total rests on one or two windows, and the top-two-removed mean is near zero on `11-28` and negative on the other two dates.

**Interpretation.** The `88.1%` tie rate is consistent with a candidate that rarely changes the outcome. On most windows the two runs place the same orders and realize the same PnL.

## 5. What it does not say

This document computes no `GO`, `CONDITIONAL`, or `NO-GO` verdict. It applies no threshold, no bootstrap, and no guardrail. The pre-registered rule lives in `docs/forward-testing-400-window-decision-rule.md`.

A delta that fails the removal test does not by itself decide the collection question. It removes one argument for more recording. The rule still governs the verdict, and this document does not change it.

The `278`-window dataset is not the final dataset. A capture may still be running in the campaign worktree. Any later rebuild of `windows_paired.json` changes these figures, and the date and hash above identify the snapshot used here.

This document does not explain why the two largest windows differ. It records the size of the difference and where the delta sits. Cause needs a per-window execution trace, which is a separate investigation.

## 6. Disagreement with `PROJECT_STATE.md`

`PROJECT_STATE.md` records a `263`-window snapshot dated `2026-11-30T22:14Z`. This document recomputes on `278` windows at `2026-12-01T00:03Z`. The dataset grew by `15` windows and one capture.

| Figure | `PROJECT_STATE.md` (263) | Recomputed (278) |
|---|---|---|
| Usable windows | `263` | `278` |
| Rows in file | `264` | `279` |
| Captures | `18` | `19` |
| Total delta | `+$8.3549` | `+$7.5572` |
| Delta per window | `+$0.031768` | `+$0.027184` |
| Ties / positive / negative | `232 / 17 / 14` | `245 / 18 / 15` |
| Largest window share | `93.4%` | `103.21%` |
| Second window share | `91.5%` | `101.21%` |
| Mean with largest removed | `+$0.002118` | `-$0.000877` |
| Remaining windows net | `-$7.0934` (`261` windows) | `-$7.8911` (`276` windows) |

**Observed.** The two largest windows are unchanged: `btc-updown-5m-1795882200` at `+$7.8000` and `btc-updown-5m-1796007600` at `+$7.6483`. The total moved down, so their shares rose above `100%`.

**Observed.** The mean with the largest window removed changes sign, from `+$0.002118` to `-$0.000877`. The `PROJECT_STATE.md` figure was already near zero and the new windows pushed it below zero.

**Observed.** `PROJECT_STATE.md` attributes the one excluded window to `28-11_18-30-52Z` with `integrity_ok_false`. In this snapshot the one incomplete row is `29-11_14-20-42Z_1h19m19s_13w`.

**Interpretation.** The qualitative claim in `PROJECT_STATE.md` holds and is now stronger. The quantitative figures need a refresh at the owner's decision. This document does not edit `PROJECT_STATE.md`.
