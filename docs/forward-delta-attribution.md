# Forward delta attribution

**Date:** 2026-12-02
**Source:** `.../forward-campaign-fwd-20261128-cand-b-v1/logs/forward-testing/fwd-20261128-cand_b_v1/analysis/windows_paired_clean.json`
**Gate:** `scripts/replay_clean_gate.py` at commit `4d23cea`
**Script:** `scripts/forward_delta_attribution.py --notional-per-window 7.7427`

## 1. Question

Does the campaign delta survive removal of its largest windows?

## 2. Method

The script reads the gate-cleaned table and keeps rows where `base_complete` and `cand_complete` are both true.

**Observed.** `windows_paired.json` holds `517` rows. The gate excluded `4` of them. The clean table holds `513` rows. `512` rows pass both completeness flags.

**Observed.** The delta of a window is `paired_realized_diff_micro`. It equals `cand_net_pnl_micro - base_net_pnl_micro` on all `512` usable rows, with no mismatch.

**Observed.** The clean table SHA-256 is `d509aa7f5f2c069f2b2a8a4aa2c222638da6fb635b042db423e52fa8f3515e99`.

**Observed.** The dataset spans five UTC dates: `11-28` with `117` windows, `11-29` with `69`, `11-30` with `101`, `12-01` with `137`, and `12-02` with `88`. Forty captures supply these windows.

Windows are ranked by absolute delta. "Largest" means the window with the largest absolute delta. Share is the window delta divided by the total delta.

**Observed.** `512` usable windows is the `windows_used` figure in the [512-window verdict record](forward-verdict-512w/README.md).

## 3. Observed

### 3.1 Whole campaign

| Figure | Value |
|---|---|
| Usable windows | `512` |
| Total delta | `+$23.1574` |
| Delta per window | `+$0.045229` |
| Exact ties | `444` |
| Positive | `40` |
| Negative | `28` |
| Mean return per window on `$7.7427` notional | `+0.5842%` |

**Derived.** `444` of `512` windows are exact ties, or `86.7%`. Only `68` windows carry a non-zero delta.

### 3.2 Top five windows by absolute delta

| Market | Date | Delta | Share of total |
|---|---|---|---|
| `btc-updown-5m-1796169300` | `12-01` | `+$13.0450` | `56.33%` |
| `btc-updown-5m-1796102400` | `12-01` | `-$9.9541` | `-42.98%` |
| `btc-updown-5m-1795882200` | `11-28` | `+$7.8000` | `33.68%` |
| `btc-updown-5m-1796007600` | `11-30` | `+$7.6483` | `33.03%` |
| `btc-updown-5m-1796190000` | `12-02` | `+$6.3383` | `27.37%` |

**Derived.** The two largest windows sum to `+$3.0909`, which is `13.35%` of the total delta. The five largest absolute deltas carry `45.0%` of the total absolute delta.

### 3.3 Removal test

| Set | Windows | Total delta | Delta per window | Mean return |
|---|---|---|---|---|
| All | `512` | `+$23.1574` | `+$0.045229` | `+0.5842%` |
| Largest removed | `511` | `+$10.1124` | `+$0.019789` | `+0.2556%` |
| Top two removed | `510` | `+$20.0665` | `+$0.039346` | `+0.5082%` |
| Top five removed | `507` | `-$1.7201` | `-$0.003393` | `-0.0438%` |

**Derived.** The total stays positive when the two largest windows are removed. It turns negative when the five largest are removed.

### 3.4 By UTC date

| Date | Windows | Total delta | Delta per window | Ties | Pos | Neg | Top two removed |
|---|---|---|---|---|---|---|---|
| `11-28` | `117` | `+$8.8456` | `+$0.075603` | `111` | `4` | `2` | `+$0.0533` (`+$0.000463`) |
| `11-29` | `69` | `-$10.5793` | `-$0.153323` | `57` | `4` | `8` | `-$1.6344` (`-$0.024394`) |
| `11-30` | `101` | `+$9.0843` | `+$0.089944` | `83` | `12` | `6` | `-$0.4740` (`-$0.004788`) |
| `12-01` | `137` | `+$12.8532` | `+$0.093819` | `118` | `12` | `7` | `+$9.7623` (`+$0.072313`) |
| `12-02` | `88` | `+$2.9536` | `+$0.033564` | `75` | `8` | `5` | `+$0.4726` (`+$0.005495`) |

**Derived.** The five date totals sum to `+$23.1574`. `12-01` is the busiest date, with `19` non-tie windows of `137`. It also carries `55.5%` of the total delta.

## 4. Interpretation

**Interpretation.** The answer to the question is yes for two windows. The total survives removal of the two largest windows, from `+$23.1574` to `+$20.0665`.

**Interpretation.** The total does not survive removal of five windows. It falls to `-$1.7201`. The positive result therefore rests on a handful of windows, not on a broad per-window effect.

**Interpretation.** The concentration is higher than the two-window count suggests. The five largest absolute deltas carry `45.0%` of the total absolute delta, and the largest single window carries `56.33%` of the net total.

**Interpretation.** The `86.7%` tie rate is consistent with a candidate that rarely changes the outcome. On most windows the two runs place the same orders and realize the same PnL.

**Interpretation.** The per-date split shows the same shape. `12-01` holds the two largest windows and stays positive without them. `11-29` is negative on its own and needs no removal to turn negative.

## 5. What it does not say

This document computes no `GO`, `CONDITIONAL`, or `NO-GO` verdict. It applies no threshold, no bootstrap, and no guardrail. The pre-registered rule lives in `docs/forward-testing-400-window-decision-rule.md`.

A delta that fails the removal test does not by itself decide the collection question. It removes one argument for more recording. The rule still governs the verdict, and this document does not change it.

The campaign is complete at `40` captures and `517` windows. A later rebuild of `windows_paired.json` would change these figures. The hash above identifies the snapshot used here.

This document does not explain why the largest windows differ. It records the size of the difference and where the delta sits. Cause needs a per-window execution trace, which is a separate investigation.

## 6. Relation to earlier records

The [404-window verdict bundle](forward-verdict-404w/README.md) records an unfiltered `404`-window run. This document uses the gate-cleaned `512`-window set, which the [512-window verdict record](forward-verdict-512w/README.md) governs. `PROJECT_STATE.md` still cites an older snapshot. This document does not edit it.

**Observed.** The two largest windows are `btc-updown-5m-1796169300` at `+$13.0450` and `btc-updown-5m-1796102400` at `-$9.9541`. The second is a loss.

**Interpretation.** The removal test passes at two windows and fails at five. The larger sample adds two windows that reset the total. It does not change the method.
