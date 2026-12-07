# Sweep parameter reference

Every knob that `scripts/sweep-params.ps1` exposes, its options or range, its default, and which layer enforces the bound. Read this before you design a grid.

Source of truth: the param block and validation block in [../scripts/sweep-params.ps1](../scripts/sweep-params.ps1), the shipped values in [../DEFAULTS.json](../DEFAULTS.json), and the engine overrides in [../crates/cli/src/main.rs](../crates/cli/src/main.rs). This page restates them. If the two disagree, the code governs.

## 1. Grid dimensions

Each list multiplies. Supply several values per list to sweep that dimension. Supply one value to hold it fixed.

| Parameter | Options or range | Default | Effect |
| :--- | :--- | ---: | :--- |
| `-Gammas` | `(0, 100]`, finite | `0.12` | CARA risk aversion. Higher values quote wider and carry less inventory risk. |
| `-VarianceSpreads` | `true`, `false` | `true` | Adds the `gamma x V_rem` variance spread to the quote. |
| `-MinSpreadTicks` | integer `>= 1` | `1` | Spread floor in ticks. `2` restores the legacy two-tick floor. |
| `-MaxCrossTickLossMicros` | `off`, or micro-USDC `>= 0` | `80000` | Cap on pair loss when a cross-tick leg is added. `0` demands `cost_old + bid_new <= MaxPair`. `off` disables the check. |
| `-MaxEntryProbs` | `off`, or `(0.5, 1.0)` | `0.80` | Blocks fresh entries above this probability. |
| `-MaxEntryPrices` | `off`, or `(0.0, 1.0)` | `0.65` | Upper price cap on the favourite leg. The main boundary knob. |
| `-LeadLagThresholds` | `(0.0, 1.0)` | `0.015` | Binance `abs(delta_p_star)` size that triggers a lead-lag cancel. |
| `-LeadLagWindows` | `0`, or `50..=6000` ms | `1000` | Lookback window for that delta. `0` disables the detector. |
| `-LeadLagCooldowns` | `0..=10000` ms | `1000` | Minimum gap between lead-lag cancels, per side. |
| `-LeadLagDirectionals` | `true`, `false` | `true` | `true` cancels only the endangered leg. `false` cancels both. |
| `-HedgeSkewMults` | `[0.0, 1.0]` | `1.0` | Size multiplier on the reducing hedge leg. `1.0` is symmetric. |
| `-CapTier1Hedges` | `true`, `false` | `true` | Caps Tier-1 hedge size to `abs(Delta_q)` when that is at least `1` share. |
| `-Tier1HedgeTriggers` | `off`, `none`, or `(0.0, 1.0)` | `off` | Opposing-ask price that unlocks the passive deficit cross-tick override. A value here requires `CapTier1Hedges=true`. |
| `-EntryOpenDelays` | `0..=240` s | `15` | Quiet period after epoch open. Must be strictly below every cutoff. |
| `-EntryCutoffs` | `off`, `none`, or `1..=300` s | `120` | Elapsed time after open when fresh leg-1 entries stop. |
| `-Bankrolls` | `off`, `small` (`$100`), `medium` (`$500`), `large` (`$1000`), or `1..=1000000` | `off` | Opts into Kelly-calibrated dynamic sizing and sets starting bankroll $W_0$. |
| `-KellyFractions` | `(0.0, 0.50]` | `0.25` (when `-Bankrolls` active) | Fractional Kelly multiplier $c$. Requires at least one non-`off` `-Bankrolls` entry. |

## 2. High-level knobs

These take one value, so they are not gridded. They still change every config in the run.

| Parameter | Options or range | Default | Effect |
| :--- | :--- | ---: | :--- |
| `-VMax` | uint64 USDC, no upper bound | `50` | Per-leg notional cap, allocated capital, and the ROI denominator. |
| `-BaseSize` | uint64 shares, no upper bound | `20` | Base order size for each quote. |
| `-KellyHardCap` | uint64 USDC `>= 5` | `300` | Absolute per-leg notional ceiling $V_{\text{hard\_cap}}$ when `-Bankrolls` is active. |
| `-KellySliceAlpha` | `(0.0, 1.0]` | `0.20` | Per-quote risk budget fraction $\alpha_{\text{slice}}$ of $V_{\max, t}$ when `-Bankrolls` is active. |
| `-MaxCombinedBidMicro` | `1..=990000` | `980000` | Cap on UP+DOWN pair cost, `$0.98`. |
| `-QueueDecay` | `conservative`, `optimistic` | `conservative` | Fill model. Promotion requires `conservative`. |

`-VMax` and `-BaseSize` default from `DEFAULTS.json` (`max_notional_per_leg_micro / 1e6` and `base_order_size_shares / 1e6`). They accept whole units only.

## 3. Run controls

These select captures and shape the run. They do not change strategy behaviour.

| Parameter | Options | Default | Effect |
| :--- | :--- | :--- | :--- |
| `-InputPath` | one or more `.jsonl` files | `@()` | Explicit captures. |
| `-Latest` | switch | off | Newest pristine capture. |
| `-AllCaptures` | switch | off | Every pristine capture above `-MinWindows`. |
| `-Quick` | switch | off | First `10` captures, full grid. A capture shortcut, not a parameter preset. |
| `-IncludeForwardCampaign` | switch | off | Admits frozen forward-campaign windows. |
| `-MinWindows` | integer `>= 1` | `1` | Capture filter on the `_<N>w` suffix. |
| `-Workers` | integer `>= 1` | `1` | Parallel config workers. |
| `-OutputDir` | path | timestamped | Fixed output root. |
| `-ResumeDir` | path | empty | Resume a run. Cannot combine with `-OutputDir`. |
| `-SkipBuild` | switch | off | Reuse the existing release binary. |
| `-BinPath` | path | resolved | Explicit binary path. |

## 4. How the grid is built

- Grid size is the product of all list lengths.
- Example: `-Gammas 0.02,0.08,0.15 -MaxEntryPrices 0.60,0.65,0.70 -EntryCutoffs 90,105,120` gives `3 x 3 x 3 = 27` configs.
- The boundary grid sweeps `MaxEntryPrices` by `EntryCutoffs` only, so it gives `9` configs.
- Config stems name only the dimensions that differ from the default. A default run produces `g0p12_var-true_t1_b980000_conservative`.
- Duplicate stems abort the run, so two identical cells cannot be scored twice by accident.

## 5. Where the bounds are enforced

Two layers check input. Read both before you design an unusual grid.

| Layer | Checks |
| :--- | :--- |
| Script (`sweep-params.ps1`) | `Workers >= 1`, `MaxEntryProbs` in `(0.5, 1.0)`, `MaxEntryPrices` in `(0.0, 1.0)`, `LeadLagWindows` in `0` or `50..=6000`, `LeadLagCooldowns <= 10000`, `HedgeSkewMults` in `[0.0, 1.0]`, `EntryOpenDelays <= 240`, `EntryCutoffs` in `1..=300`, delay below cutoff, non-`off` Tier-1 trigger requires `CapTier1Hedges=true`, `Bankrolls` in `off`/`small`/`medium`/`large`/`1..=1000000`, `KellyFractions` in `(0.0, 0.50]` (requires non-`off` `Bankrolls`), `KellyHardCap >= 5`, `KellySliceAlpha` in `(0.0, 1.0]`. |
| Engine (`crates/cli`, `crates/core-types`) | `gamma` finite, above `0` and at most `100`, `min_spread_ticks >= 1`, `max_combined_bid_micro` in `1..=990000`, `entry_cutoff_secs` in `1..=300` or `off`, Kelly `--bankroll` in `small`/`medium`/`large`/`1..=1000000`, `--kelly-fraction` in `(0.0, 0.50]`, `--kelly-hard-cap >= 5`, `--kelly-slice-alpha` in `(0.0, 1.0]`. |

`-MaxCrossTickLossMicros` has no upper bound in the script. Treat the effective cap as the pair cap (`-MaxCombinedBidMicro`).

## 6. What this table does not cover

Engine settings exist that the sweep script never passes, so a grid cannot vary them:

- `fee_spread_floor`
- `min_combined_spread_micro`
- `hysteresis_tick_buffer`
- `kappa_mode`, `sg_mode`, `variance_mode`
- `clock_drift_max_ms`
- the maker rebate floors
- the `--exp-*` experiment family

Change those through `DEFAULTS.json` or a direct `poly-as lifecycle` call, not through this script.

## 7. Keeping this page current

Update this table in the same PR that adds or renames a sweep parameter. The script's param block is the checklist. A parameter that appears in `sweep-params.ps1` and not here is a documentation defect.

## See also

- [boundary-sweep-rerun-runbook.md](boundary-sweep-rerun-runbook.md) — scoring and comparison steps for a finished run.
- [boundary-sweep-selection-report.md](boundary-sweep-selection-report.md) — the ranked `9`-config result and the promotion decision.
- [poly-as-cheatsheet.md](poly-as-cheatsheet.md) — every `poly-as` subcommand and flag.
