# Sweep Parameter Reference & Coverage Ledger

Every knob that `scripts/sweep-params.ps1` exposes, its options or code bounds, its default, unbiased fresh-slate anchors, and how runs are logged to the JSON coverage ledger.

Source of truth: the `param(...)` and validation blocks in [../scripts/sweep-params.ps1](../../scripts/sweep-params.ps1), the shipped values in [../DEFAULTS.json](../../DEFAULTS.json), and the engine overrides in [../crates/cli/src/main.rs](../../crates/cli/src/main.rs). If this page and the code disagree, the code governs.

---

## 1. Core Engine & Strategy Grid Dimensions (17 Axes)

Each list multiplies (except coupled/collapsed `off` sub-options). Supply several values to sweep a dimension, or omit/pass one value to hold it fixed.

| Parameter | `DEFAULTS.json` Key (`engine.*`) | Code Bounds | Default | Unbiased Fresh-Slate Anchors | Effect |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `-Gammas` | `gamma` | `(0, 100]`, finite | `0.12` | `0.04, 0.08, 0.12, 0.18, 0.25` | CARA risk aversion. Higher values widen quotes and reduce inventory risk. |
| `-VarianceSpreads` | `include_variance_spread` | `true`, `false` | `true` | `false, true` | Adds the `gamma * V_rem` variance spread to the quote. |
| `-MinSpreadTicks` | `min_spread_ticks` | integer `>= 1` | `1` | `1, 2` | Spread floor in ticks (`2` restores the legacy two-tick floor). |
| `-FeeSpreadFloors` | `enforce_fee_floor` | `true`, `false` | `false` | `false, true` | Enforces taker-fee spread floor in Station 4. |
| `-HysteresisTickBuffers` | `hysteresis_tick_buffer` | `[0.0, 10.0]` | `0.25` | `0.10, 0.25, 0.50, 1.0` | Continuous hysteresis deadband buffer in ticks (`0.25` -> `1.25 * tick`). |
| `-MaxCrossTickLossMicros` | `max_cross_tick_loss_micro` | `off`, or micro-USDC `>= 0` | `80000` | `off, 0, 40000, 80000, 120000` | Cap on pair loss when a cross-tick leg is added. `0` enforces `cost_old + bid_new <= MaxPair`. |
| `-MaxEntryProbs` | `max_entry_prob` | `off`, or `(0.5, 1.0)` | `0.80` | `off, 0.70, 0.80, 0.90` | Blocks fresh entries above this probability. |
| `-MaxEntryPrices` | `max_entry_price` | `off`, or `(0.0, 1.0)` | `0.65` | `0.40, 0.45, 0.55, 0.65, 0.75, off` | Upper price cap on the favorite leg. `off` disables the upper cap. |
| `-LeadLagThresholds` | `lead_lag_cancel_threshold` | `(0.0, 1.0)` | `0.015` | `0.008, 0.012, 0.015, 0.025` | Binance `abs(delta_p_star)` threshold triggering defensive cancel. |
| `-LeadLagWindows` | `lead_lag_window_ms` | `0`, or `50..=6000` ms | `1000` | `0, 500, 1000, 2000` | Lookback window for lead-lag delta. `0` = legacy tick-to-tick. |
| `-LeadLagCooldowns` | `lead_lag_cooldown_ms` | `0..=10000` ms | `1000` | `0, 500, 1000, 2000` | Per-side suppression cooldown after a lead-lag cancel. |
| `-LeadLagDirectionals` | `lead_lag_directional` | `true`, `false` | `true` | `false, true` | `true` cancels only the endangered leg; `false` cancels both. |
| `-HedgeSkewMults` | `hedge_skew_mult` | `[0.0, 1.0]` | `1.0` | `0.0, 0.25, 0.50, 0.75, 1.0` | Asymmetric reducing-leg skew multiplier (`0.0` = passive mid quote on reducing leg). |
| `-CapTier1Hedges` | `cap_tier1_reducing_to_delta` | `true`, `false` | `true` | `false, true` | Caps Tier-1 reducing-leg size to `abs(Delta_q)` when `>= 1` share. |
| `-Tier1HedgeTriggers` | `tier1_hedge_trigger_price` | `off`, `none`, or `(0.0, 1.0)` | `off` | `off, 0.55, 0.65, 0.75` | Opposing-ask trigger unlocking passive 1:1 deficit override. Requires `CapTier1Hedges=true`. |
| `-EntryOpenDelays` | `entry_open_delay_secs` | `0..=240` s | `15` | `0, 15, 30, 45` | Quiet period after epoch open. Must be strictly `< EntryCutoffs`. |
| `-EntryCutoffs` | `entry_cutoff_secs` | `off`, `none`, or `1..=300` s | `120` | `60, 120, 180, 210, off` | Elapsed seconds when fresh Leg-1 entries stop. `PreExpiryLockout` already freezes entries at `240s` (`tau = 60s`). |

---

## 2. Optional Behavior Grid Dimensions (9 Axes — Disabled by Default)

All optional behaviors are acknowledged in `DEFAULTS.json` under `"behaviors"` and default to disabled (`null` / `false` / `0`). Sweeping `off` + active values automatically collapses and deduplicates redundant `off` sub-combinations.

| Parameter | `DEFAULTS.json` Key (`behaviors.*`) | Code Bounds | Default | Unbiased Fresh-Slate Anchors | Effect & Coupling |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `-ToxicEntrySpreads` | `toxic_entry_spread_micro` | `off`, or micro-USDC `> 0` | `off` | `off, 20000, 30000, 40000` | Flat-inventory toxic entry spread gate (`30000` = `$0.03`). |
| `-ToxicEntryUsdFlows` | `toxic_entry_usd_flow_micro` | `off`, or micro-USDC `> 0` | `off` | `off, 50000000, 100000000, 150000000` | Trailing USD adverse-flow threshold (`100000000` = `$100`). |
| `-ToxicEntryFlowWindows` | `toxic_entry_flow_window_ms` | integer `> 0` ms | `5000` | `2000, 5000, 10000` | Trailing trade-flow lookback window when a toxic entry gate is active. |
| `-AdmitCancelOrders` | `admit_cancel_orders` | `false`, `true` | `false` | `false, true` | `true` cancels resting first-leg quotes when toxic entry gate fires (`admit-cancel`); `false` blocks new quotes only (`admit`). Requires active toxic spread or USD flow. |
| `-ToxicEntryFlatTols` | `toxic_entry_flat_tol_micro` | micro-shares `>= 0` | `0` | `0, 1000000` | Near-flat dust tolerance (`1000000` = `< 1sh`). Requires active toxic gate. |
| `-Leg1MaxNotionals` | `leg1_max_notional_micro` | `off`, or micro-USDC `> 0` | `off` | `off, 8000000, 10000000, 12000000` | Maximum dollar notional for fresh Leg-1 entries (`8000000` = `$8`). |
| `-Leg2ProfitCrossEdges` | `leg2_profit_cross_min_edge_micro` | `off`, or `1..999999` | `off` | `off, 10000, 20000, 40000` | Fee-aware profitable-cross Leg-2 hedge minimum net edge (`20000` = `$0.02`). |
| `-Leg2ProfitCrossModes` | `leg2_profit_cross_mode` | `on-crosses-book`, `always` | `on-crosses-book` | `on-crosses-book, always` | Profitable-cross trigger mode. Requires active `Leg2ProfitCrossEdges`. |
| `-Leg2ProfitCrossMaxTaus` | `leg2_profit_cross_max_tau_secs` | `off`, or `1..=300` s | `off` | `off, 60, 90, 120` | Maximum `tau` (seconds remaining) when profitable-cross may fire. Requires active `Leg2ProfitCrossEdges`. |

---

## 2b. Kelly Criterion Dynamic Sizing Dimensions (2 Opt-In Axes)

Kelly bankroll sizing is **disabled by default (`off`)** to protect `DEFAULTS.json` baseline hashes. Supply `-Bankrolls` to opt in.

| Parameter | Options or Bounds | Default | Effect |
| :--- | :--- | ---: | :--- |
| `-Bankrolls` | `off`, `small` (`$100`), `medium` (`$500`), `large` (`$1000`), or `1..=1000000` | `off` | Opts into Kelly-calibrated dynamic sizing and sets starting bankroll $W_0$ with cross-capture compounding. |
| `-KellyFractions` | `(0.0, 0.50]` | `0.25` (when `-Bankrolls` active), `off` otherwise | Fractional Kelly multiplier $c$. Requires at least one non-`off` `-Bankrolls` entry. |

---

## 3. High-Level Session Knobs (6 Non-Gridded Knobs)

These take one value per run and apply to every config in the sweep.

| Parameter | Options or Range | Default | Effect |
| :--- | :--- | ---: | :--- |
| `-VMax` | uint64 USDC (`> 0`) | `50` | Per-leg notional cap, allocated working capital, and MaxDD denominator (`-Bankrolls` overrides the per-leg cap and MaxDD denominator to bankroll, while ROI continues dividing profit by deployed volume). |
| `-BaseSize` | uint64 shares (`> 0`) | `20` | Base order size for each quote (overridden when `-Bankrolls` is active). |
| `-KellyHardCap` | uint64 USDC `>= 5` | `300` | Absolute per-leg notional ceiling $V_{\text{hard\_cap}}$ when `-Bankrolls` is active. |
| `-KellySliceAlpha` | `(0.0, 1.0]` | `0.20` | Per-quote risk budget fraction $\alpha_{\text{slice}}$ of $V_{\max, t}$ when `-Bankrolls` is active. |
| `-MaxCombinedBidMicro` | `1..=990000` | `980000` | Cap on UP+DOWN combined pair cost (`$0.98`). Must satisfy `MaxCombinedBidMicro + MinSpreadTicks * 10000 <= 1000000`. |
| `-QueueDecay` | `conservative`, `optimistic` | `conservative` | FIFO queue fill model. Promotion requires `conservative`. |

---

## 4. Disjoint Sampling, Ledger & Run Controls

| Parameter | Options | Default | Effect |
| :--- | :--- | :--- | :--- |
| `-InputPath` | one or more `.jsonl` files | `@()` | Explicit captures. |
| `-InputList` | path to list file | empty | Reads `<YYYY-MM-DD> <slug> [<origin>]` or capture paths from a manifest list (e.g. [stage1-unseen-553w.txt](../../tournament/stage-2/inputs/stage1-unseen-553w.txt)), sorts entries by filename (`YYYY-MM-DD_` prefix required for chronological ordering), and tags `stage_hint = "stage2-holdback"`. |
| `-Latest` | switch | off | Newest pristine capture. |
| `-AllCaptures` | switch | off | Every pristine capture above `-MinWindows`. |
| `-Quick` | switch | off | First `10` captures, full grid. |
| `-MinWindows` | integer `>= 1` | `1` | Capture filter on the `_<N>w` suffix. |
| `-SampleWindows` | integer `>= 0` (`0` = full set) | `0` | Disjoint tournament subsample size (e.g. `300` for Split A). Automatically defers order-dependent gates `G1–G4`. Cannot combine with `-Quick` or `-Latest`. |
| `-SampleSeed` | integer | `42` | Deterministic seed shared between `primary` and `holdback` splits. |
| `-SampleMode` | `stratified`, `uniform` | `stratified` | `stratified` allocates proportionally across `YYYY-MM-DD_` UTC dates; `uniform` shuffles across all files. Selected captures are always re-sorted chronologically. |
| `-SampleSplit` | `primary` | `primary` | `primary` selects `N` windows (Stage 1). `holdback` was removed after PR #200 (fails closed) because `-AllCaptures` overlaps Stage 1; use `-InputList` with [stage1-unseen-553w.txt](../../tournament/stage-2/inputs/stage1-unseen-553w.txt) for Stage 2 (see [plan.md](../../tournament/stage-2/plan.md)). |
| `-DeferOrderGates` | switch | auto on `-SampleWindows > 0` | Marks `G1–G4` (`IS/OOS/Retention/MaxDD`) as `DEFERRED` and keeps `G5`/`G6` active. |
| `-LedgerPath` | path | `logs/sweeps/sweep-ledger.json` | Shared JSON ledger tracking all runs and tested vs untested parameters. |
| `-NoLedger` | switch | off | Skip updating the shared ledger (`<sweepDir>/sweep-run-record.json` is still written). |
| `-Workers` | integer `>= 1` | `1` | Parallel config workers (`8` recommended on 16-thread host). |
| `-OutputDir` | path | timestamped | Fixed output root. |
| `-ResumeDir` | path | empty | Resume a stopped sweep (validates `sweep-manifest.json` parity). |
| `-SkipBuild` | switch | off | Reuse the existing release binary. |
| `-BinPath` | path | resolved | Explicit `poly-as` binary path. |

---

## 5. Automatic Sweep Coverage Ledger (`logs/sweeps/sweep-ledger.json`)

Every completed sweep automatically writes:
1. **`<sweepDir>/sweep-run-record.json`** — exact snapshot of that run (`run_id`, `completed_utc`, `stage_hint`, `windows`, `configs_run`, `sample`, `session`, `swept_axes`, `fixed_axes`, and `top_result`).
2. **`logs/sweeps/sweep-ledger.json`** — persistent cumulative ledger (gitignored) updated atomically after every run.

**Tested vs. Untested rule:** An axis is marked **`tested`** only if at least one recorded run actively varied it (`>= 2` values) **or** explicitly ran it at a non-default value. Holding an axis at its `DEFAULTS.json` value keeps it **`untested`** in `coverage.untested_axes`.

```powershell
# Inspect which of the 28 parameters are tested vs untested
python scripts/sweep_ledger.py

# Backfill existing sweep folders under logs/sweeps/ into the ledger
python scripts/sweep_ledger.py --backfill logs/sweeps

# Export a Markdown coverage report
python scripts/sweep_ledger.py --markdown docs/sweep-coverage-report.md
```

---

## 6. Settings Outside `sweep-params.ps1`

Only structural engine modes and static safety constants remain outside `sweep-params.ps1` (configured via `DEFAULTS.json` or direct `poly-as lifecycle`):

- `min_combined_spread_micro` (derived from `min_spread_ticks * 10000`)
- `kappa_mode`, `sg_mode`, `variance_mode`
- `clock_drift_max_ms`
- `maker_rebate_floor_e6`, `maker_rebate_tier1_e6`
- Lifecycle phase horizons (`pre_expiry_lockout_secs`, `mandatory_flatten_secs`, `terminal_lockout_secs`)

## See Also

- [explanations/sweep-to-live-workflow.html](../explanations/sweep-to-live-workflow.html) — interactive 9-stage workflow from Split A/B tournament through `canary-live`.
- [boundary-sweep-rerun-runbook.md](boundary-sweep-rerun-runbook.md) — scoring and comparison steps for a finished run.
- [poly-as-cheatsheet.md](poly-as-cheatsheet.md) — every `poly-as` subcommand and flag.
