# Strategy Verification Specification: Testing & Validation Framework

> **Reference Material:**  
> This specification adapts the 5-stage trading verification methodology presented in [Claude Tested 10,000 Trading Strategies (Only These Won)](http://www.youtube.com/watch?v=hKstXh-zT7c) for high-frequency binary market-making on Polymarket in `polymarket-as-rust`.
>
> **Status Tags:** Items marked `[Implemented]` reflect live capabilities in this repository. Items marked `[Planned]` denote verification gates or sweep extensions scheduled for implementation.
>
> **Reading the ordinals:** Six ordinal ladders are in use, and each one has a name. A `verification stage 1–5` is one step of this document's testing sequence. A `verification filter 1–6` is one legacy name for a promotion check. A survival gate is one measured pass/fail rule, named by a canonical unit-explicit ID (`IS_NET_0_USD`); historical logs carry `G1–G6` instead, and [Appendix A](#appendix-a--canonical-gate-ids) maps the two. A `risk tier 1–4` is an inventory limit in `station7_risk.rs`. A `live-readiness tier 1–3` is replay, then live paper, then canary. A `protocol stage 1–2` belongs to a pre-registration: explore and select, then one shot on untouched data. Write the qualified form at first use, then the short form is safe. [GLOSSARY.md](../GLOSSARY.md) defines every term.

---

## 1. Executive Context & Scope

The `polymarket-as-rust` codebase is engineered as a zero-allocation, high-frequency binary market maker for Polymarket's 5-minute (`300s`) Bitcoin Up/Down series. Unlike traditional spot swing trading, market-making edge stems from:

1. **Pair-Merge Spread Capture & Maker Rebates** minus **Adverse Selection** and **Unhedged Expiry Settlement Drag**.
2. **Dynamic Fair-Value Skewing & Risk Aversion Tuning** ($\gamma$, dynamic $\kappa$).
3. **Queue Priority & Microsecond-Level Latency Control**.
4. **Binary Expiry Settlement Risk Management** ($0$ or $1$ payout bounds at window close, enforced via 4-phase lifecycle cutoffs).

Any AI agent modifying or extending trading strategies, pricing math, risk filters, or execution loops in this repository **must validate changes** using the 5-stage framework below.

---

## 2. Verification stage 1: Pre-Test Code Verification & Simulation Sanity

Before running backtests or parameter sweeps, agents must enforce baseline invariants to prevent lookahead bias, silent `NaN` propagation, and simulation drift.

### 1.1 Invariant Rules & Peeking Checks
* **Discrete Monotonic Clock & Replay Determinism `[Implemented]`:** All timing (`MonotonicClock` in `crates/core-types/src/clock.rs`), math engines (`crates/math-engine`), and simulation logic (`crates/paper-sim`) must process ticks strictly in chronological order. Replay code must never inspect future event frames or post-resolution settlement outcomes.
* **Calibration Sync Surface `[Implemented]`:** Strategy defaults and thresholds in `crates/core-types/src/config.rs` (`EngineConfig`) must stay synchronized across all calibration consumers (`DEFAULTS.json`, `crates/core-types/src/config.rs`, `crates/core-types/src/lib.rs`, `crates/cli/src/main.rs`, `scripts/sweep-params.ps1`, and `.env.example`, with the live dependency surface checked per `AGENTS.md` §10). `DEFAULTS.json` is not optional: `config.rs` embeds it at compile time via `include_str!("../../../DEFAULTS.json")`, so it *is* the default source rather than a copy of it. Post-hoc threshold shifting based on sweep outputs is prohibited.

### 1.2 Synthetic & Adversarial Determinism `[Implemented]`
* Execute deterministic replay and edge-case tests via `crates/paper-sim/tests/adversarial.rs` and `crates/paper-sim/tests/vectors.rs`.
* Verify zero-allocation math invariants under extreme input ticks via `crates/math-engine/tests/zero_alloc.rs`.
* Confirm `SavitzkyGolayFilter` (`crates/math-engine/src/station1_sg.rs`) uses the fixed 5-point stack-allocated `[f64; 5]` denoiser (`CAUSAL_WEIGHTS = [3, -5, -3, 9, 31] / 35`) to produce denoised mid-price `s_i` without leaking future ticks (`s_i` only; Station 1 does not compute velocity or acceleration).

### 1.3 Realistic Microstructure Friction
Simulation runs in `crates/paper-sim` must model real-world Polymarket execution mechanics:
* **Zero Gas on Relayer Merges `[Implemented]`:** Polymarket Relayer v2 merges are gasless (`gasless_relayer_enabled: true` in `EngineConfig`); do not add synthetic merge gas fees.
* **Fee & Rebate Schedule `[Implemented]`:** Apply the dynamic taker fee schedule (`feeRate = 0.05` post-Nov 20, 2026) on aggressive flatten orders and a `0.00%` maker fee on passive fills. `net_pnl_micro` uses the strict `0%` maker rebate floor (`MAKER_REBATE_FLOOR_SHARE_E6 = 0` in `crates/paper-sim/src/accounting.rs`). The `3%` Tier-1 estimate (`estimated_rebate_micro`) is a memo field and stays outside every gate.
* **Pessimistic FIFO Queue & Wire Latency `[Implemented]`:** `FifoPaperBroker` (`crates/paper-sim/src/fifo_book.rs`) models `40ms` default order/cancel wire latency and keeps `PendingCancel` orders fillable while in flight. `--latency-ms` overrides that delay for both placement and cancel on `--source replay` and `--source live`, and rejects `sim-epoch`. The `769`-window stress sets a hard operational ceiling of `100 ms` round-trip to the CLOB: at `250 ms` both tested configs fall to about `-$20.6` net PnL and `-25 bps` `MO1s` (run `20261206_lat-stress-769w`). Promotion runs **must** use `QueueDecayPolicy::Conservative`. `scripts/sweep-params.ps1` takes its queue-decay default from `DEFAULTS.json` (`simulation.queue_decay = "conservative"`), so an unqualified invocation is already conservative; `-QueueDecay conservative` stays on promotion commands as the explicit form, and `-QueueDecay optimistic` is opt-in for fast exploratory runs (the summary flags any non-conservative run as exploratory).
* **Latency Stress Testing `[Implemented — fixed delay]`:** `--latency-ms` replays identical windows at a constant wire delay. The `2026-12-06` run held positive net PnL at `40 ms` and `100 ms` and failed at `250 ms` across `769` pristine windows (`20261206_lat-stress-769w`).
* **Seeded Latency Jitter `[Planned]`:** Add seeded, per-message jitter (`40ms–250ms` / `50ms–300ms` WS/REST delay) in `fifo_book.rs`. A constant delay bounds the worst case but does not model reordering or spikes.

---

## 3. Verification stage 2: Multi-Variable & Out-of-Sample Testing (300s Windows)

Standard multi-year daily backtesting is replaced with 300s window-chunked, multi-regime dataset splitting across distinct UTC sessions (Asia, London, US).

```text
+-------------------------------------------------------------------------+
|                  HISTORICAL L2 & BINANCE REPLAY DATA                    |
+------------------------------------+------------------------------------+
|   70% IN-SAMPLE (Training / Tuning)  | 30% OUT-OF-SAMPLE (Hidden Holdout) |
|   - Parameter Tuning via Sweep     | - Frozen Parameter Evaluation      |
|   - Avellaneda-Stoikov Calibration | - Performance & Risk Gate Check    |
+------------------------------------+------------------------------------+
```

### 2.1 Multi-Dimension Parameter Sweep Matrix
Agents use `scripts/sweep-params.ps1` (driving `poly-as lifecycle --source replay`) across real `EngineConfig` parameters:

| Axis | Parameters & Units | Target Module / Status |
| :--- | :--- | :--- |
| **Risk Aversion ($\gamma$)** | `[0.02, 0.05, 0.08, 0.12, 0.15, 0.25]` (`USD^-1`) | `crates/math-engine/src/station4_6_pricer.rs` (`-Gammas`) `[Implemented]` |
| **Spread & Pair-Cost Bounds** | `include_variance_spread` (`false`/`true`) and `min_spread_ticks` (`1`, `2`) sweep as lists. `max_combined_bid_micro` (default `980000`) and `-VMax` / `-BaseSize` are single per-run values, not swept lists | `crates/math-engine/src/station4_6_pricer.rs` `[Implemented]` |
| **Entry Guards** | `max_entry_price` (`0.65` promoted; `off` disables), `max_entry_prob` (`0.80`, `off`), `max_cross_tick_loss_micro` (`80000`) | `crates/math-engine/src/station4_6_pricer.rs` `[Implemented]` |
| **Entry-Price Cap Boundary** | `max_entry_price` ∈ `{0.60, 0.65, 0.70}` — the promotion `3×3` grid | `crates/math-engine/src/station4_6_pricer.rs`, env `MAX_ENTRY_PRICE` `[Implemented]` |
| **Entry-Cutoff Boundary** | `entry_cutoff_secs` ∈ `{90, 105, 120}` — the promotion `3×3` grid | `crates/risk-lifecycle/src/lifecycle.rs`, env `ENTRY_CUTOFF_SECS` `[Implemented]` |
| **Entry Timing Window** | `entry_open_delay_secs` (`15`; `0` disables the opening skip), `entry_cutoff_secs` (`120`; `off` disables the cutoff) | `crates/risk-lifecycle/src/lifecycle.rs` (`LifecycleConfig`), wired from `EngineConfig` by `crates/cli/src/lifecycle_cmd.rs` `[Implemented]` |
| **Binance Lead-Lag Cancel** | `lead_lag_cancel_threshold` (`0.015`), `lead_lag_window_ms` (`1000`), `lead_lag_cooldown_ms` (`1000`), `lead_lag_directional` (`true`) | `crates/math-engine/src/station2_twap.rs` `[Implemented]` |
| **Hedge Skew & Tier-1 Cap** (risk tier 1) | `hedge_skew_mult` (`0.0..1.0`), `cap_tier1_reducing_to_delta` (`false`/`true`) | `crates/risk-lifecycle/src/station7_risk.rs`, sweep `-HedgeSkewMults` / `-CapTier1Hedges` `[Implemented]` |
| **Risk Tier-1 Hedge Trigger** | `tier1_hedge_trigger_price` (`off`, or `(0.0, 1.0)` opposing-ask trigger; requires `cap_tier1_reducing_to_delta = true`) | `crates/risk-lifecycle/src/station7_risk.rs`, sweep `-Tier1HedgeTriggers` `[Implemented]` |
| **Hysteresis Deadband** | `hysteresis_tick_buffer` in **ticks** (e.g. `[0.10, 0.25, 0.50]` ticks; `$0.01` = `100` bps) | `crates/risk-lifecycle/src/station8_hysteresis.rs` `[Planned for sweep CLI]` |
| **Expiry Lifecycle Cutoffs** | `pre_expiry_lockout_secs` (`60s`), `mandatory_flatten_secs` (`30s`), `terminal_lockout_secs` (`15s`) | `crates/risk-lifecycle/src/lifecycle.rs` (`LifecycleConfig`) `[Planned for sweep CLI]` |

> **Promotion grid (boundary sweep):** promotion is decided on a full `3×3` grid — `MaxEntryPrice ∈ {0.60, 0.65, 0.70}` × `EntryCutoff ∈ {90s, 105s, 120s}` at `Tier1HedgeTrigger = off` — run over the same `20` live captures (`226` windows, `158` IS / `68` OOS), i.e. `9` configurations × `20` captures = `180` replays. This grid, not a single-axis sweep, produced the promoted `#6/9` (`$0.65 / 120s`); the ranking, scoring and `G1–G6` gate output are in [boundary-sweep-selection-report.md](boundary-sweep-selection-report.md). **None of those `180` replays clears Filter 4:** the winning sample is `226` windows against the `400`-window bar, and the `21`-capture revalidation is `241` windows (`351` fills, a diagnostic only). The runner shows `UNDERPOWERED` for both, derived from the window count (§5.1 item 4).

> **Design Exclusions & Module Note:**
> * **No static $\kappa$ sweep (`0.5..10.0`):** `crates/math-engine/src/station3_kappa.rs` estimates $\kappa$ dynamically from live L2 depth and clamps it to `[15.0, 200.0]` (fallback `50.0`); values in `0.5..10.0` blow up quoted spreads beyond `[0, 1]`.
> * **No variable SG window $N$:** `station1_sg.rs` uses a fixed 5-point buffer (`[f64; 5]`) for zero-allocation hot-path determinism.
> * **`window_gate.rs` scope:** `crates/cli/src/window_gate.rs` only aligns CLI session startup to fresh 300s UTC boundaries; intra-window expiry cutoffs live in `crates/risk-lifecycle/src/lifecycle.rs`.

### 2.2 Rolling Walk-Forward Splitting `[Partial — G3 scoreboard only]`
* **Multi-Regime Partitioning:** Collect chunked captures across multiple UTC regimes (Asia/London/US sessions; low-vol chop, trend breakouts, news spikes).
* **70 / 30 Window Split (`[Implemented — seeded random, 2026-12-10]`):** Draw the 70/30 split from a fixed-seed shuffle of the window order, repeat the shuffle 200 times, and report the median out-of-sample result. `scripts/sweep-params.ps1` uses seed `20261210` (`$script:OosSplitSeed`). Both split inputs are saved per configuration and per rebate tier: `summary.txt` prints an `SPLIT DIAGNOSTICS` block (`OOS p10`, `ChronOOS`, `ChronIS`, window counts and the split method actually used), and `sweep-run-record.json` stores the same values under `split_diagnostics`. The method reads `random-median`, `chronological` when only capture totals existed and the code fell back to the capture order, so such a row is not read as a median of shuffles, or `none` when the series was too short to split. They are diagnostics only. The gates read the two values named below, not one shared median.
  * **First reason.** A single sequential tail split gives the whole sample one regime mix. Stage 2's tail held `37` Dec 01 + `89` Dec 02 + `16` Dec 07 + `24` Dec 08 windows and no calm day, so every config inherited the same stress days.
  * **Second reason.** Repeated random splits report a distribution, not one path. The gate reads the median. The lower decile is stored as `OOSP10Num` and is reported, not gated.
  * **Which gate reads which split.** `G2` reads the random median: it asks whether the edge is stable under resampling. `G3` reads the chronological tail (last `30%` of the window order) and normalizes it per window: it asks whether the edge decays over time. A shuffle cannot show decay, and one tail cannot show stability. Both values print in `summary.txt` as `G3 C/R`; summaries written before `2026-12-12` carry the old label `Retain C/R`. One exception: when the capture-level fallback runs, no shuffle exists, so `G2` reads the chronological figures too. The `Method` column states when that happened.
  * **Limit.** Random splitting is not a clean holdout for serially dependent data ([López de Prado](https://www.ml4trading.io/docs/diagnostic/user-guide/cross-validation)). Five-minute windows here do not overlap and the strategy carries no cross-window position, so a shuffled split measures typical performance. It does not create new evidence. Only Stage 6 fresh captures do that.
  * **Drawdown stays chronological.** Shuffling the equity path would erase the drawdown, so `MaxDD` always uses the real window order. It is not capped: losses that exceed allocated capital drive equity below zero and read above `100%`.

---

## 4. Verification stage 3: The "Random Twin" Luck Benchmark

To prove PnL is structural spread-capture edge rather than favorable drift or binary settlement luck, strategies must beat two benchmark twins inside `crates/paper-sim`.

### 3.1 Twin 1: The Symmetric / Naive Quoting Twin `[Removed]`
* **Purpose:** Isolates whether Stations 1–6 (SG denoising, $\kappa$, A-S spread/skew, lead-lag cancel) generate alpha over passive quoting.
* **Mechanism:** The `NaiveBaselineEngine` that quoted `mid - 1 tick` passively on both legs without inventory skew or lead-lag defensive cancels has been **removed**. It duplicated broker, ledger and rollover handling inside both the `paper` and `lifecycle` loops (the standalone `paper` command has since been removed; `lifecycle` is the only replay entrypoint), and neither summary nor JSONL emits `baseline_pnl` or `AlphaEdge` any more. The `AlphaEdge` clauses in §5.1 Filter 1 and the Section 6 checklist are therefore not evaluable until Twin 1 is reinstated; they stay in the document as the target, not as a current gate.
* **Requirement (when reinstated):** The candidate strategy's `Net PnL` (at the `0%` rebate floor) and `AlphaEdge` (`Strategy Net - Baseline Net`) must outperform Twin 1 with paired bootstrap / one-sided `p < 0.05` (`t >= 1.65`) across multi-session windows.

### 3.2 Twin 2: The Jittered-Timing Twin `[Implemented at fixed delay; seeded jitter Planned]`
* **Purpose:** Tests whether edge survives WebSocket jitter and REST roundtrip spikes.
* **Mechanism:** Uses identical pricing math at the wire delay set by `--latency-ms`. The `2026-12-06` run compared `40 / 100 / 250 ms` on `769` windows across `9` UTC dates (`20261206_lat-stress-769w`). Seeded randomized order/cancel jitter remains `[Planned]`.
* **Requirement:** The candidate must keep net PnL positive at `<= 100 ms` wire latency, and the day-clustered `95%` lower bound on its `Net` must stay above zero at `40 ms` and `100 ms`. The retention against `40 ms` is reported as context and is not gated (`2026-12-13`). Treat `250 ms` as an outage case, not a deployment target.

---

## 5. Verification stage 4: The Five Filtering Checks (Market-Making Edition)

Candidate configurations generated from `scripts/sweep-params.ps1` must pass every active verification gate before promotion. Gate names are canonical and unit-explicit (`IS_NET_0_USD`, `MAX_DD_PCT`); [Appendix A](#appendix-a--canonical-gate-ids) holds the registry, the legacy `Filter 1–5` and `G1–G7` mapping, and the retired gates. Not all five legacy filters are enforced yet: **Filter 3 (OOS retention) is `[Implemented — chronological tail, 2026-12-10]`** as `CHRON_RET_PCT`, but that tail is not a locked, untouched holdout, so it measures decay on data that Stage 2 already owns; Filter 5's plateau test is only the `NBR_PCT` neighbour-profitability proxy (no `±1` collapse test). Filter 4 is `[Implemented]` as `MIN_WIN_N`, which drives the `UNDERPOWERED` verdict. Markout `MO1s`/`MO5s` is telemetry, not a filter: it rejects nothing (see the diagnostics block below).

```text
       [ Candidate Strategy Sweep Matrix ]
                       │
                       ▼
┌──────────────────────────────────────────────────────────┐
│  Filter 1: Zero-Edge & Conservative Queue                │  --> Fails if Net PnL <= 0 at the 0% rebate floor (AlphaEdge deferred, see 3.1)
└──────────────────────┬───────────────────────────────────┘
                       │ Pass
                       ▼
┌──────────────────────────────────────────────────────────┐
│  Filter 2: Expiry Drag, WinCap & Drawdown Cap            │  --> Fails if MaxDD > 25% or Drag > 30% or TailDrag > 50%
└──────────────────────┬───────────────────────────────────┘
                       │ Pass
                       ▼
┌──────────────────────────────────────────────────────────┐
│  Filter 3: Out-of-Sample Consistency (>= 50%)            │  --> Fails if per-window OOS Net < 50% of per-window IS Net (chronological tail)
└──────────────────────┬───────────────────────────────────┘
                       │ Pass
                       ▼
┌──────────────────────────────────────────────────────────┐
│  Filter 4: Minimum Sample Size (400 Windows)             │  --> Fails if underpowered (<400 pristine windows)
└──────────────────────┬───────────────────────────────────┘
                       │ Pass
                       ▼
┌──────────────────────────────────────────────────────────┐
│  Filter 5: Parameter Stability Plateau                   │  --> Fails if +/-1 neighbor cells collapse
└──────────────────────┬───────────────────────────────────┘
                       │ Pass
                       ▼
       [ Promoted Candidate Strategy ]
```

> **Status of the five filters `[Observed]`:** the runner enforces Filters 1–4 (`G1–G4`, `G5`, and the `UNDERPOWERED` sample check, which counts pristine windows). **Filter 3 (`G3`) is enforced on the chronological tail, normalized per window**; it is not a locked holdout, because Stage 2 already spent that data. `G5` can be switched to report-only (`-G5ReportOnly`) when its caps are known to be unreachable on a sample; the Stage 2 amendment of `2026-12-10` did that without changing a cap. Filter 5 is not gated: `G6` is a neighbor-profitability proxy with no `±1` collapse test. Markout carries no filter number and rejects nothing (see the diagnostics block below). A sweep therefore cannot currently produce a fully qualified promotion; the strongest available verdict on an adequate sample is "`G1–G6` pass with a locked OOS holdout still to be run".

### 5.1 Detailed Filter Criteria

1. **Zero-Edge & Conservative Queue Baseline:**
   * Under `-QueueDecay conservative`, `Net PnL` at the `0%` maker rebate floor must strictly exceed `$0`. The `3%` Tier-1 rebate estimate is a memo reading, so it cannot turn a negative result positive. The `AlphaEdge` half of this filter is unmeasurable until Twin 1 is reinstated (§3.1).
2. **Binary Expiry Drag, `V_max` & Drawdown Cap:**
   * **G4 depends on G1.** `G1` runs first. When `G1` is not `PASS`, `G4` reads `GATED` instead of a pass or fail, so a configuration that earns nothing cannot pass on a near-zero drawdown. No configuration can pass on `G4` alone.
   * **G4 — maximum drawdown `<= 25%` of peak equity.** Build account equity from the opening balance (bankroll when Kelly is on, else the `$250` default opening balance) plus realized window PnL, in chronological order. Drawdown at each window is `(peak equity − equity) / peak equity × 100`. `MaxDD` is the largest value. A fall from `$1,500` to `$1,000` reads as `33%`. The old code divided the peak-to-trough dollar dip by one window's capital, so a `$30` dip after `$250` of gains read as `60%` and the gate was unreachable (median `71%`, max `159%`). Fixed 2026-12-10; see [survival-gate-audit.md](survival-gate-audit.md).
   * Unhedged notional and final-minute risk must stay strictly within `V_max` (`max_notional_per_leg_micro`) and `LifecycleConfig` bounds enforced by `crates/risk-lifecycle/src/station7_risk.rs`, `lifecycle.rs`, and `breakers.rs`.
   * **G5a — unhedged expiry drag `<= 30%`:** net unhedged settlement losses must erase at most **30%** of gross positive pair-merge gains (`Drag = unhedged settlement loss / positive merge gains`). This is the rule the boundary sweep actually applied: Config `#1/9` is ineligible at `33.1%` and `#2/9` at `36.0%` ([boundary-sweep-selection-report.md](boundary-sweep-selection-report.md) §3.4).
   * **G5b — tail drag `<= 50%` (separate rule):** once negative merge losses are added to the settlement loss (`TailDrag`), at most **50%** of gross positive pair-merge gains may be erased. This is what disqualifies `#4/9` (`50.04%`) and `#5/9` (`51.0%`). `TailDrag` must be measured: an unknown value reports `G5 = N/A` and can never read as `PASS`.
3. **Out-of-Sample Consistency ($\ge 50\%$ Retention) `[Implemented — chronological tail, 2026-12-10]`:**
   * The 30% out-of-sample window set must keep at least **50%** of the **per-window** `Net PnL` earned during the 70% in-sample run: `Retention = (OOS Net / OOS windows) / (IS Net / IS windows)`.
   * **Why per window.** The split is `166` OOS / `387` IS, so `OOS / IS = 42.9%`. A raw dollar ratio of `50%` would demand about `16.6%` more Net per OOS window than per IS window. Normalizing removes that gap, so `50%` means the same edge per window on both sides.
   * **Which split.** `G3` uses the chronological tail (last `30%` of the window order), because it asks whether the edge decays over time. `G2` uses the seeded random `70/30` median, because it asks whether the edge is stable under resampling. The two gates read different splits on purpose; `summary.txt` prints both retentions as `G3 C/R`.
   * **Still not a locked holdout.** Stage 2 already spent this data, so a `G3` pass measures decay on owned windows, not a clean out-of-sample result. The promoted `#6/9` reported `162%` on the original `20` captures, `99.88%` on the same `20` captures replayed on the corrected `5cf74b9` binary, and `11.66%` (`FAIL`) once `Cap #21` is added — a range that shows a single reading is not stable. Only Stage 6 fresh captures settle it.
4. **Minimum Sample Size `[Implemented]` — pristine windows only:**
   * **Decision unit.** The sample bar counts **pristine 300s windows**: gate-verified windows registered in `data/pristine/manifest.json`. The default sweep input is that pool, so the count is pristine windows. A sweep pointed at another directory counts the windows in that directory instead. Fill count is not a decision unit. Do not gate a verdict on fills. Fills per window move with every new capture and every new window, so a fill bar changes meaning without a code change.
   * **Measured rate `[Observed]`.** The `21`-capture revalidation measures `351` fills over `241` windows, i.e. **`1.456` fills/window** ([merge-edge-retention-feasibility.md](merge-edge-retention-feasibility.md)). The earlier `~2.5` fills/window figure is withdrawn.
   * **The old derivation is void.** `160 windows × 2.5 = 400 fills` no longer holds. At the measured rate `400` fills is **`274.6` windows**. A fixed fill bar would therefore have tightened by about `72%` since it was written, with no review and no decision.
   * **The `t >= 1.65` claim does not hold at `150–200` windows.** The measured per-window statistics are `mu = 1.229%` and `sigma = 12.895%` ([forward-testing-400-window-decision-rule.md](forward-testing-400-window-decision-rule.md) §4.1). Expected `t = mu * sqrt(n) / sigma` is: `150` windows → `1.17`, `200` → `1.35`, `274.6` → `1.58`, `400` → `1.91`. Only the `400`-window target reaches `1.65`, and `300` windows is the minimum that does. Even at `400` windows the rule reports about `48%` power, because the realised mean varies around `mu` (§4.3).
   * **Target.** Collect towards **`400` pristine windows** across multiple UTC regimes, with both `Up` and `Down` outcomes. Section 4 of the decision rule sizes that target and its shortfall.
   * **Enforcement.** `Evaluate-SurvivalGateRow` reads `WindowsNum` and shows **`UNDERPOWERED`** below `400` pristine windows, held in `$script:MinValidationWindows` in `scripts/sweep-params.ps1`. The verdict path never reads a fill count. Gate cells keep their measured state, so the sample's shape stays visible.
   * **Window source.** `WindowsNum` sums each capture's own total: payload `windows_count` or `total_windows`, else the `_Nw` suffix in the file name. `FillsNum` stays in the ranked row as a diagnostic only.
   * **Informative windows (`win rate` only).** A window must fill at least `0.5` shares to count in the `Win` column and in the scorer's active-window metrics (`score_sweep.py`, `ACTIVE_MIN_SHARES`). Below `0.5` shares the P&L is cents, so the win/loss flag and the ROI are noise. In a `553`-window check these sub-half-share windows held `0.009%` of deployed dollars but `35%` of the window count, and they moved the reported win rate from `53.5%` to `38.5%`. They stay in the equity series, so `MaxDD` and the `G1`-`G6` dollar gates still use every complete window. This rule does not change the sample-size bar, and it is not the `<5sh` dust definition.
   * **Neither promoted sample clears the bar:** `226` windows on the `20`-capture boundary grid, `241` windows on the `21`-capture revalidation ([sweep-results-investigation.md](sweep-results-investigation.md) Part III).
   * **A cleared count is not a verdict:** the forward campaign reached `512` usable windows across `5` UTC dates and still reads `UNDETERMINED`, because the day-clustered interval contains zero ([forward-verdict-512w/README.md](forward-verdict-512w/README.md)). Treat Filter 4 as a floor on power, not as an approval.
5. **Parameter Stability (Plateau Neighborhood):**
   * Performance must not depend on isolated spikes. Immediate neighbor cells in `scripts/sweep-params.ps1` ($\pm 1$ step in $\gamma$, entry price/prob caps, or lead-lag thresholds) must remain profitable.

> **Promotion status of the current baseline `[Observed]`:** `DEFAULTS.json` carries `Config #6/9` (`max_entry_price = 0.65`, `entry_cutoff_secs = 120`, `tier1_hedge_trigger_price = null`, `entry_open_delay_secs = 15`, `cap_tier1_reducing_to_delta = true`, `execution_mode = Paper`, `dry_run = true`) as a **provisional research baseline**. It has **not** earned a survival pass: its selection sample is `226` windows against the `400`-window bar, its `21`-capture revalidation at `241` windows fails `G3`/`G5` (Filter 3 was a scoreboard reading at that time). Both segments read `UNDERPOWERED` because the sample holds fewer than `400` pristine windows. No config value changed as a result of either finding, and no threshold was relaxed. Next step is more captures, not a re-promotion — see [sweep-results-investigation.md](sweep-results-investigation.md) Part III.

> **Research track 1 candidate status `[Closed / Superseded]`:** the prior pre-Stage-1 Track 1 survivor was `arm0_control` — `cand_b_admit_cancel` at the default `$0.65` `max_entry_price` — after `mep_045` (Leg-1 cap `$0.45`) closed **`NO_GO`**. `mep_045` trailed `arm0_control` by `-$55.35` across `733` non-discovery windows in `3` of `3` periods, because the cap starved the `$0.46–$0.60` pair-merge engine while still taking stranded losses. `arm0_control` earned `+$86.38` across `769` pristine windows at `40 ms` (`20261206_lat-stress-769w`). The pre-Stage-1 `Dec 07+` OOS pre-registration was purged as void and superseded by the Stage 1 -> Stage 2 tournament on `tournament/stage-2/inputs/stage1-unseen-553w.txt`. Source: [mep045-track1-oos-prereg.md](experiments/mep045-track1-oos-prereg.md) §5.

> **`[Observed]` Why `Dec 07+` gates promotion:** the `769w` pool holds `9` day-clusters, and the UTC day is the independent unit. The `100 ms` day `95%` CI is `[-$0.0078, +$0.2052]`, which contains zero. Extra windows inside those `9` days narrow neither bound. New UTC dates do.

> **`[Amendment — 2026-12-11, operator directive]` Worst-window bound is report-only:** the former pre-registered tail gate (worst single window `>= -$12.50`) is superseded at every stage. A single bad window never disqualifies a configuration. `WorstWin` is reported beside Net and flags a Stage 4 mechanism review. Provenance retained: on `769w` the worst window was `-$12.39`, a `$0.11` margin under the former bound.

> **`[Amendment — 2026-12-13, Stage 5 pre-registration]` Two ratios are retired and the bound becomes a gate.** The report-only reading above holds through Stage 4. From Stage 5 a setting freezes only when all hold: the `0%` verdict is `APPROVED`; the worst window sits inside the `stage3-tailcheck.py` bound (`G7`); window integrity passes; the day-clustered `95%` lower bound on `Net` is above zero at `40 ms` and `100 ms`; and drag is `<= 30%` with tail `<= 50%` (`G5`, back to a gate with its existing caps). The `>= 50%` parent-relative retention bar and the `>= 50%` latency-retention bar are no longer read: the first sits inside its own noise band, and both reward a smaller stake. `G3` keeps its own chronological `50%` bar, which is a different measure. Stage 4 and earlier verdicts stand as published. Source: [stage-5/PLAN.md](../tournament/stage-5/PLAN.md) §3.

> **`[Amendment — 2026-12-14, operator decision]` `G5` leaves the blocking gates.** The `G5` clause of the 2026-12-13 amendment is superseded. From Stage 5 onward `Drag` and `TailDrag` are measured statistics only: they print in every summary and never block a verdict or a freeze. Rationale: the settlement mechanism that could repair stranded residuals is permanently `NO_GO`, and drawdown risk is already bounded by `G4` on the opening-balance equity curve. The 2026-12-13 caps (`30%`/`50%`) remain readable as diagnostics. Stages 1–4 verdicts stand as published.

> **`[Amendment — 2026-12-14, operator decision]` `G7` leaves the blocking gates.** The `G7` clause of the 2026-12-13 amendment, and Stage 5 PLAN §3.2/F2 for any future freeze, are superseded. The 2026-12-11 reading is restored: `WorstWin` is a reported statistic beside Net and never disqualifies a configuration. Rationale: one window among hundreds cannot override a profitable run that passes every other gate; cumulative risk is already bounded by `G4`. A single window also cannot lose more than its per-window exposure cap (`V_max` / leg cap), so no hidden unbounded tail exists. The Stage 5 read stands as published (the bound removed `0` of its `7` settings).

#### Diagnostics — reported, never a filter

The markout telemetry does not sit on the ladder. It reports, and it rejects nothing. `scripts/sweep-params.ps1` ranks and prints `MO1s`/`MO5s` but holds no markout verdict path, so no markout value can block a promotion.

* **Mechanism:** `FillMarkoutProbe` (`crates/paper-sim/src/telemetry.rs`) records the signed `1s` and `5s` mid move after each fill, in basis points (`markout_1s_bps`, `markout_5s_bps`). Negative `MO1s` means the mid fell after a buy.
* **Decision — 2026-12-06, Amendment 1:** `MO1s > 0` is not a valid reject rule. Remove it. Report `MO1s` and `MO5s` as telemetry `[Implemented as reporting, not gating]`. The ladder keeps five filters, not six.
* **Evidence — the sign does not predict PnL.** `arm0_control` read `-6.2 bps` of markout across `769` windows and earned `+$86.38` (`1.96%` ROI). `mep_045` read `+8.0 bps` and lost `-$9.73` on `115` windows. Inside one OOS set `arm0_control` swings from `-78.6 bps` on `11w` to `+55.4 bps` on `104w` ([mep045-track1-oos-prereg.md](experiments/mep045-track1-oos-prereg.md) §4, `20261206_lat-stress-769w`). A zero threshold on that series rejects winners and admits losers.
* **What binds instead.** Pair-merge spread capture after markout, measured as `Net PnL` at the `0%` rebate floor (Filter 1), plus the drawdown cap (Filter 2). A passive `0%`-fee maker absorbs roughly `6 bps` of 1-second drift and still clears the bar.
* **Do not reintroduce a threshold without power.** No recorded sample shows a markout level that predicts net loss. A hard boundary needs a pre-registered study, not a fitted cut.

---

## 6. Verification stage 5: Plateau Selection & Promotion Pipeline

### 5.1 Parameter-Plateau Selection & Regime Discipline
* **Plateau Center Selection (No Multi-Order Laddering):** Rather than picking an extreme outlier row from `scripts/sweep-params.ps1`, select the **centroid configuration** of a contiguous 3–5 cell profitable plateau. Do **not** ladder multiple simultaneous parameter configs per leg inside `pipeline.rs`: `crates/risk-lifecycle/src/station8_hysteresis.rs` maintains a single resting order slot per leg (`Up` / `Down`) to protect CLOB rate limits and prevent self-crossing under `$50/leg` sizing.
* **Regime & Lifecycle Gating:**
  * *Microstructure Toxicity / Spot Jumps:* `station2_twap.rs` triggers fast-path directional defensive cancels (`lead_lag_cancel_threshold`) to pull endangered resting bids before informed takers sweep them.
  * *Expiry Convergence:* `crates/risk-lifecycle/src/lifecycle.rs` transitions through `ActiveQuoting` (`>60s`), `PreExpiryLockout` (`30–60s`), `MandatoryFlatten` (`15–30s`), and `TerminalLockout` (`<=15s`) to cap unhedged settlement exposure.

### 5.2 Live-Readiness Tier Ladder — 3-Tier Promotion Workflow `[Tiers 1–2 Implemented; Tier 3 Gated]`

```text
┌────────────────────────────────────────────────────────────────────────┐
│ TIER 1: Offline Replay & Parameter Sweep [Implemented]                 │
│ - Run `poly-as lifecycle --source replay` via `scripts/sweep-params.ps1`│
│ - Require `-QueueDecay conservative` and Five Filtering Checks         │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────┐
│ TIER 2: Live Paper & Dry-Run Execution Verification [Implemented]      │
│ - Run `poly-as lifecycle --source live` & `poly-as exec --mode dry-run`│
│ - Verify EIP-712 signing, L2 HMAC, heartbeat timers, and order FSM     │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────┐
│ TIER 3: Live Canary Deployment [Gated / Not Wired]                     │
│ - `poly-as exec --mode canary-live` is hard-gated off in               │
│   `crates/cli/src/exec_cmd.rs`; not yet wired for live capital         │
│ - Target checks: real MO1s / MO5s and expiry drag vs paper-sim         │
└────────────────────────────────────────────────────────────────────────┘
```

> **Live-readiness tier 2 contract `[Implemented]`:** `poly-as lifecycle --source live` runs live paper against real feeds with no order submission. `poly-as exec --mode dry-run` signs synthetically with ephemeral keys and synthetic books, and never connects to live CLOB order endpoints. Wire and cancel latency must measure `<= 100 ms` to the CLOB, per the `769`-window stress ceiling. PR #157 removed the NEX Amoy sandbox, so live-readiness tier 2 is now the only pre-live verification path. `canary-live` stays hard-gated in `crates/cli/src/exec_cmd.rs` until all five gates of the pre-registered promotion contract pass and the operator signs off.

---

## 7. Mandatory AI Agent Checklist

Before opening a Pull Request that alters trading math, risk filters, or execution logic:

- [ ] Code preserves lookahead-free replay determinism and updates `DEFAULTS.json` plus all calibration consumers if defaults change (`AGENTS.md` §10: `DEFAULTS.json`, `config.rs`, `crates/core-types/src/lib.rs`, `crates/cli/src/main.rs`, `scripts/sweep-params.ps1`, `.env.example`).
- [ ] Workspace gates pass cleanly:
  * `cargo fmt --all -- --check`
  * `cargo clippy --workspace --all-targets -- -D warnings`
  * `cargo test --workspace` (including `crates/paper-sim/tests/adversarial.rs`, `vectors.rs`, and `crates/math-engine/tests/zero_alloc.rs`).
- [ ] Offline sweep verified with `scripts/sweep-params.ps1 -QueueDecay conservative` (and 70/30 OOS split once enabled).
- [ ] Candidate strategy outperforms Twin 1 once reinstated (`AlphaEdge > 0`; see §3.1) and passes the **Five Filtering Checks** (Zero-Edge + Conservative Queue, Drawdown/WinCap/Expiry Drag, OOS Retention, Sample Size, Plateau Stability). Report `MO1s` as a diagnostic, never a reject (Amendment 1). Report Filter 3 honestly as a chronological-tail reading, not a locked holdout, and do not describe a sample under `400` pristine windows as `APPROVED`. Filter 4 counts windows, never fills. Offline sweeps prove nothing about live wiring: live-readiness tier 2 requires live paper plus `exec --mode dry-run` at `<= 100 ms` wire latency before any `canary-live` request.
- [ ] For execution or lifecycle changes, validated order signing and dry-run execution:
  * `cargo run -p cli --bin poly-as -- exec --mode dry-run`

---

## Appendix A — Canonical gate IDs

A gate name states its unit. Suffix meanings: `_N` a count, `_USD` dollars, `_USD_W` dollars per window, `_PCT` percent of a named base, `_PP` percentage points. Use the canonical ID in prose and in new reports. Historical logs keep the legacy label; read them through the mapping in A.1.

`scripts/sweep-params.ps1` still prints `G1–G6` column headers and the `summary.txt` legend prints `Filter 4`. Those headers are aliases, not a second naming.

### A.1 Active gates

| Canonical ID | Stage | Rule | Legacy label |
| :--- | :--- | :--- | :--- |
| `DELTA_NET_0_USD_W` | 1 | Candidate average PnL per window minus base average PnL per window `>= +$0.03/w`, at the `0%` rebate floor. | `Δ` (stage-1 screen) |
| `TAIL_DELTA_PP` | 1 | Candidate tail percent minus base tail percent `<= +5pp`. | `Tail Δ` (stage-1 screen) |
| `MIN_WIN_N` | 2–4 | Complete windows `>= 400`. | `Filter 4` |
| `IS_NET_0_USD` | 2–4 | Median of `200` seeded random `70/30` splits: `70%` in-sample Net at the `0%` rebate floor `> $0`. | `G1`, `In Sample` |
| `OOS_NET_0_USD` | 2–4 | Median of the same `200` splits: `30%` out-of-sample Net at the `0%` rebate floor `> $0`. | `G2`, `Out Sample` |
| `CHRON_RET_PCT` | 2–4 | `(Avg PnL/w last 30% / Avg PnL/w first 70%) × 100% >= 50%`, chronological window order, read only when `Avg PnL/w first 70% > $0`. | `G3`, `G3 C/R`, `Retain C/R` |
| `MAX_DD_PCT` | 2–4 | `max over time ((Peak Equity − Current Equity) / Peak Equity) × 100% <= 25%`, read only when `IS_NET_0_USD` passes. Equity opens at the bankroll, else `$250`. | `G4`, `Max Drawdown` |
| `NBR_PCT` | 2–4 | `(Passing adjacent configs one step away on one parameter / Total adjacent configs in the block) × 100% >= 60%`, read only when total adjacent configs `>= 1`. | `G6`, `Neighbors` |
| `LOG_SYNC_N` | 3–4 | Complete windows equal the registered pool count (`903` on the Stage 3–4 pool), and `abs(Sum of window logs − NET_0_USD) <= $0.005`. | window integrity, `0 diffs` |
| `NET_0_USD` | 4 | Sum of PnL across the `903` windows `> $0`. | `Net` |
| `PARENT_RET_PCT` | 4 | `(Variant NET_0_USD / Parent NET_0_USD) × 100% >= 50%`, read only when parent `NET_0_USD > $0`. | parent retention |
| `DAY_CI95_LO_USD_W` | 5, `[Planned]` | Lower `95%` bound across `10,000` UTC-day resamples `> $0/w`, at `40 ms` and at `100 ms` wire latency. | `DayCI95_Lo` |

The `903` in `LOG_SYNC_N` and `NET_0_USD` is the registered window count of the Stage 3–4 pool. On another pool, read the same rule against that pool's registered count.

### A.2 Legacy filter ladder

The five legacy filters split into the gates above. This is the reading the runner applies.

| Legacy filter | Canonical ID |
| :--- | :--- |
| Filter 1 — Zero-edge & conservative queue | `IS_NET_0_USD` + `OOS_NET_0_USD` |
| Filter 2 — Expiry drag, `V_max` & drawdown cap | `MAX_DD_PCT` (drag and tail are retired, see A.3) |
| Filter 3 — Out-of-sample consistency | `CHRON_RET_PCT` |
| Filter 4 — Minimum sample size | `MIN_WIN_N` |
| Filter 5 — Parameter stability plateau | `NBR_PCT` |

### A.3 Retired gates

A retired gate blocks nothing and passes nothing. Its measure stays a reported statistic.

| Retired ID | Former rule | Status now | Source |
| :--- | :--- | :--- | :--- |
| `G5` (`Drag`, `TailDrag`) | Unhedged expiry drag `<= 30%` and tail drag `<= 50%` blocked a verdict or a freeze. | Reported statistic in every summary. The `30%` and `50%` caps stay readable as diagnostics. | Amendment `2026-12-14` (§5) |
| `G7` (`WorstWin`) | The worst single window had to sit inside the `stage3-tailcheck.py` bound before a Stage 5 freeze. | Reported beside Net. Never disqualifies a configuration. | Amendment `2026-12-14` (§5) |
| `TAIL-REVIEW` and flag clearance | A Stage 3 flag marked a row past the old worst-window bound, and a mechanism review cleared it before a freeze. | Retired marker. No clearance step exists. Stage 3–4 records keep the flag as written. | Amendment `2026-12-11` (§5), Stage 4 `PLAN.md` §3 |

### A.4 Reading historical records

Do not rewrite a past record. A run record written before `2026-12-14` carries `G1–G7` cells and `Filter 1–5` names; read them through A.1–A.3. A recorded verdict is not re-derived under the new names, and a retired gate is not applied back to a past verdict.

