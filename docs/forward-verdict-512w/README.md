# Forward verdict — `fwd-20261128-cand_b_v1` (512 windows)

**Status:** evidence record. One verdict run against the gate-cleaned dataset.
**Verdict:** `UNDETERMINED`. Stated reason: `day-clustered interval is binding`.
**Verdict date:** `2026-12-02`.
**Rule:** [../forward-testing-400-window-decision-rule.md](../forward-testing-400-window-decision-rule.md).
**Runner:** [../../scripts/forward_window_verdict.py](../../scripts/forward_window_verdict.py).
**Gate:** [../../scripts/replay_clean_gate.py](../../scripts/replay_clean_gate.py) at commit `4d23cea`.

## 1. What changed since the 404-window record

The [404-window bundle](../forward-verdict-404w/README.md) used every window that
carried a paired verification. It had no window health filter.

`replay_clean_gate.py` now judges each window against feed health and timing
edges. Four windows fail that check. This run measures the remaining set.

The verdict text did not change. The sample behind it grew from `404` to `512`
windows.

## 2. Sample

| Figure | Value |
| :--- | :--- |
| Window rows in the clean table | `513` |
| Windows used | `512` |
| Windows excluded by the runner | `1` (`incomplete_window`) |
| Captures used | `40` |
| Captures rejected | `2` (both `.incomplete`, zero windows) |
| Distinct UTC dates | `5` |

Windows per date: `11-28` `117`, `11-29` `69`, `11-30` `101`, `12-01` `137`, `12-02` `88`.

The gate dropped these four windows before this run. Each capture keeps its
other windows.

| Capture | Window | Reason |
| :--- | :--- | :--- |
| `02-12_06-00-58Z_1h25m18s_9w` | 9 | `early_stop_58511ms` |
| `28-11_04-22-10Z_1h17m51s_15w` | 10 | `health:Disconnected` |
| `28-11_07-23-00Z_1h17m1s_15w` | 6 | `health:Disconnected,StaleTimeout` |
| `28-11_15-25-43Z_1h19m18s_15w` | 3 | `health:Disconnected,StaleTimeout` |

## 3. Inputs

These files live in the untracked campaign directory. The hashes pin them.

```text
d509aa7f5f2c069f2b2a8a4aa2c222638da6fb635b042db423e52fa8f3515e99  analysis/windows_paired_clean.json
595e89aec294be8516c449295feccab4d9d1edc439f482b83ed35f7d1f8eafd2  analysis/fills.json
8746a7c4f9e21489f3bcca8ab7eeca56927b99da8ecf4e2924a6d28077bb9c23  analysis/replay_exclusions.json
bf78acfd8d4e7cd15db64d6c6809d5985740439bd752e3036a338207cb968925  analysis/windows_paired.json
```

`verdict.json` in this directory is the runner output, unedited.

## 4. Reproduction

Run from the repository root, in PowerShell.

```powershell
$REPO = "C:\Users\Tiger\Agents\Projects\AI Trading\polymarket-as-rust"
$CAMP = "C:\Users\Tiger\.gemini\antigravity\worktrees\polymarket-as-rust\forward-campaign-fwd-20261128-cand-b-v1\logs\forward-testing\fwd-20261128-cand_b_v1"
Set-Location $REPO

rtk python -B scripts/build_paired_dataset.py --campaign-dir $CAMP

rtk python -B scripts/replay_clean_gate.py --filter-windows (Join-Path $CAMP "analysis\windows_paired.json") --exclusions (Join-Path $CAMP "analysis\replay_exclusions.json") --filtered-out (Join-Path $CAMP "analysis\windows_paired_clean.json")

rtk python -B scripts/forward_window_verdict.py --windows (Join-Path $CAMP "analysis\windows_paired_clean.json") --campaign-dir $CAMP --fills (Join-Path $CAMP "analysis\fills.json") --json (Join-Path $REPO "docs\forward-verdict-512w\verdict.json")
```

The first command rebuilds `windows_paired.json` from the paired reports. The
second drops the four gate exclusions. The third writes `verdict.json`.

## 5. Result

**Observed.** Runner output, quoted.

| Figure | Value |
| :--- | :--- |
| Delta total | `+$23.1574` |
| Delta per window | `+$0.045229` |
| Delta SD | `$1.051386` |
| Baseline notional total | `$3,964.2508` |
| Notional per window | `$7.7427` |
| Return per window | `+0.5842 %` |
| Return SD | `13.5791 %` |
| Window CI95 | `-0.5354 %` to `+1.8062 %` |
| Day CI95 | `-0.4763 %` to `+1.1482 %` |
| Capture-clustered CI95 | `-0.5855 %` to `+1.8471 %` |
| Windows for a `±1 %` interval | `708` |

All three intervals contain zero. The day-clustered interval is the binding one.

**Observed.** Guardrails.

| Check | Base | Cand | Limit | Result |
| :--- | :--- | :--- | :--- | :--- |
| Worst window tail | `-12.3938` | `-12.3938` | cand >= base | PASS |
| Failed flattens | — | `0` | `0` | PASS |
| Stranded shares | `266.33` | `207.81` | cand <= base | PASS |
| Dust ticks | `16,950` | `14,250` | cand <= base | PASS |
| Fees paid | `0` | `0` | `0` | PASS |

**Derived.** Shape of the effect, from `scripts/forward_deep_dive.py`.

| Figure | Value |
| :--- | :--- |
| Exact ties | `444` of `512` (`86.72 %`) |
| Windows that differ | `68` (`40` up, `28` down) |
| Sign test, two-sided | `p = 0.1818` |
| Profit factor | `1.607` |
| Gross gain | `+$61.3187` |
| Gross loss | `-$38.1613` |
| Max drawdown | `-$13.4914` |
| Windows for `80 %` of absolute delta | `17` |
| Gini of absolute delta | `0.9628` |

**Derived.** Concentration. The five largest absolute deltas carry `45.0 %` of
the total. Remove them and the total is `-$1.7201`, or `-0.04 %` per window.
Leave-one-date-out keeps the sign positive on all five dates, from `+0.35 %` to
`+0.98 %` per window.

**Interpretation.** The candidate rarely changes an outcome. When it does, the
result is not separable from noise at this sample size. The positive total rests
on a small number of windows. The guardrails show the candidate is not worse on
risk, inventory, or fees.

## 6. Deviations from the pre-registered targets

The rule targets `400` to `500` windows across at least `7` UTC dates.

| Target | Required | This run | Status |
| :--- | :--- | :--- | :--- |
| Window count | `400` to `500` | `512` | Above the band |
| UTC dates | at least `7` | `5` | Below the minimum |

The window count exceeds the band by `12`. Cutting back to `500` would remove
windows chosen after the result is known. That is selection on the outcome. The
record therefore reports all `512` and discloses the overshoot.

The date shortfall is the real limit. Five days cannot support a day-clustered
claim. That shortfall is why the day interval decides the verdict.

## 7. Limits

- This directory holds `verdict.json` and this record. It does not yet carry the
  byte-level `build_bundle.py` and `verify_bundle.py` pair that the
  [404-window bundle](../forward-verdict-404w/README.md) uses. Recomputing the
  figures from a clone is not yet possible here.
- No fill markout at 1 s or 5 s. That needs a tape parser and a separate pass.
- No queue position, spread, or trailing-flow distribution at gate activation.
- No annualized Sharpe, Sortino, or return. Five UTC dates and `86.72 %` ties
  cannot support one.
- The report is descriptive. It does not recommend more collection.
