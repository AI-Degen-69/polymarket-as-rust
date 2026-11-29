# Project State

- **Last verified:** `2026-11-29` against `origin/main` at commit `ff2221b` (PR #90).
- **Status volatility notice:** Commit and file facts below were checked directly against `main`. Worktree, process, and campaign-artifact observations are a point-in-time snapshot and change while jobs run. Sealed Holdout files were not opened, hashed, or inspected.

> **Labels:** **[Verified Fact]** checked against tracked repository state. **[Snapshot]** point-in-time operational observation. **[Hypothesis]** unverified claim under test. **[Decision]** operator decision. **[Recommendation]** prioritized next action.

---

## 1. Mission and Research Principles

**[Verified Fact]** This project builds and validates a pure-Rust, terminal-first Avellaneda-Stoikov dual-bid market maker (`poly-as`) for Polymarket cryptocurrency prediction markets, starting with 5-minute BTC UP/DOWN binary epochs.

The goal is sustainable, repeatable net profitability that survives realistic queue priority, wire latency, fees, adverse selection, and terminal settlement exposure. Profitability is an objective to prove, never an assumption.

Operating rules are governed in full by [AGENTS.md](AGENTS.md), [CONSTRAINTS.md](CONSTRAINTS.md), and [docs/strategy-verification-spec.md](docs/strategy-verification-spec.md):

- **Strict dataset separation:** Development (In-Sample), Candidate Selection, Holdout, Forward Testing, and Live Trading stay separate. Inspected data never becomes an Out-of-Sample gate.
- **Frozen experiments:** Freeze engine code, defaults, and candidate flags before forward or Holdout evaluation. Never edit a frozen experiment mid-run. `Filter 4` requires `>= 400` fills under conservative queue decay.
- **Capture protection:** Never terminate an active `poly-as.exe`, modify its logs or manifests, or run `cargo build`/`cargo clean` in a worktree and profile whose binary is active.
- **Live capital boundary:** Mainnet `canary-live` is hard-gated off in this build. User authorization does not bypass that code gate.

---

## 2. Repository State

### Verified on `main`

- **`main` / `origin/main` [Verified Fact]:** `ff2221b` (`Merge pull request #90`), 8-crate workspace.
- **Merged PRs `#85`–`#90` [Verified Fact]:**
  - **#85:** Entry-toxicity gate and forward-testing pipeline.
  - **#86:** Lifecycle output and strategy-evaluation redesign.
  - **#87 / #88:** Skip entry-gate telemetry evaluation after epoch settlement.
  - **#89:** Visual presentation of the entry gate (docs only).
  - **#90 (Retention):** Retain valid windows from partially damaged captures. **Merged**; this closes the previously open Retention branch.
- **Architecture [Verified Fact]:** `core-types`, `feeds`, `historical-data`, `math-engine`, `paper-sim`, `risk-lifecycle`, `execution`, `cli` (see [Cargo.toml](Cargo.toml), [README.md](README.md), [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)).

### Worktrees and Branches

**[Snapshot — 2026-11-29]** Re-check with `git worktree list` before acting. Every row is point-in-time; the non-primary worktrees are transient and may already be gone.

| Location | Branch / Ref | Commit | State | Rule |
| :--- | :--- | :--- | :--- | :--- |
| Primary workspace | `main` (local) | `76e25d4` | Behind `origin/main` by 10 commits | Fast-forward when no active work depends on it |
| `…/.gemini/…/fix-post-expiry-entry-gate-telemetry` | `fix/post-expiry-entry-gate-telemetry` | `7059363` | Holds the campaign binary (`binary_sha256 a027c322…`, hash re-checked) | Do not rebuild `target/debug` in this worktree |
| `…/.gemini/…/forward-campaign-fwd-20261128-cand-b-v1` | `forward-campaign/fwd-20261128-cand-b-v1` | `64da9da` | Unmerged, superseded branch; holds campaign artifacts | Do not merge; artifacts live under `logs/` (gitignored) |
| `…/.freebuff/worktrees/b3ccfc09/…` | detached | `ff2221b` | Inactive | Leave undisturbed |
| `…/.freebuff/worktrees/c737b7f6/…` | `freebuff/campaign-replay-phase-1-preparation` | `9f7766b` | Fully merged into `main`; stale | Delete when safe |

---

## 3. Strategy and Evaluation

### Provisional Baseline: Config #6

**[Verified Fact]** [DEFAULTS.json](DEFAULTS.json) defines `Config #6/9` as the provisional research baseline, selected in [docs/boundary-sweep-selection-report.md](docs/boundary-sweep-selection-report.md). It is not a production-validated strategy.

- **Mode and safety:** `execution_mode = "Paper"`, `dry_run = true`, `queue_decay = "conservative"`, `40ms` simulated FIFO wire latency.
- **Sizing and spread:** `gamma = 0.12`, `V_max = $50/leg`, `base_order_size_shares = 20sh`, `min_spread_ticks = 1`, `max_combined_bid_micro = 980_000`, `include_variance_spread = true`, `hysteresis_tick_buffer = 0.25`.
- **Entry and timing:** `max_entry_price = $0.65`, `max_entry_prob = 0.80`, `max_cross_tick_loss_micro = 80_000`, `entry_open_delay_secs = 15`, `entry_cutoff_secs = 120`.
- **Risk and lead-lag:** `cap_tier1_reducing_to_delta = true`, `tier1_hedge_trigger_price = null`, `hedge_skew_mult = 1.0`, `lead_lag_cancel_threshold = 0.015` (`1000ms` window and cooldown, directional).
- **Diagnostic status:** On the 21-capture (`241`-window, `351`-fill) development corpus the baseline shows repeatable maker pair-merge edge (`+$65.24`) offset by settlement losses (`-$33.56`, `85%` loss rate across `40` exposed windows, `0` executed flattens). At `351 < 400` fills the survival gate reads **`UNDERPOWERED`** ([docs/sweep-results-investigation.md](docs/sweep-results-investigation.md), [docs/merge-edge-retention-feasibility.md](docs/merge-edge-retention-feasibility.md)).

### Frozen Candidate: `cand_b_admit_cancel`

**[Verified Fact]** `cand_b_admit_cancel` is the frozen candidate under forward-testing evaluation. It tests the **[Hypothesis]** that suppressing flat first-leg quotes when its predicate fires reduces single-leg adverse selection without destroying pair-merge edge.

- **Frozen predicate:** spread `>= 30_000` micro-USDC (`$0.03`), `5_000ms` rolling window, signed `Sell - Buy` shares `> 0`, and flat inventory (`q_up == 0 && q_dn == 0`).
- **Frozen action (`admit-cancel`):** block new first-leg quotes and cancel resting first-leg quotes while the predicate holds.
- **Exact CLI delta vs. Config #6:** `--exp-entry-toxic-spread-micro 30000`, `--exp-entry-toxic-flow-window-ms 5000`, `--exp-entry-toxic-mode admit-cancel`.
- **Isolation [Verified Fact]:** The flags exist in neither `DEFAULTS.json` nor `EngineConfig`, and the CLI rejects them unless `--source replay` is active.
- **Order-submission isolation [Verified Fact — static import trace]:** The import block of [crates/cli/src/lifecycle_cmd.rs](crates/cli/src/lifecycle_cmd.rs) (lines 1–62) contains no `execution` item. Its cli-crate closure (`experiment_manifest`, `feeds_cmd`, `feeds_report`, `lifecycle_report`, `theme`, `width`, `window_gate`, `log_paths` in [crates/cli/src/](crates/cli/src/)) contains no `execution::` reference. `execution::` appears only in `exec_cmd.rs`, `sandbox_cmd.rs`, and `sandbox_report.rs`. Every `ExecutionCommand` variant is applied to `FifoPaperBroker` or `pending_flatten` (paper simulation), never to a CLOB or relayer client. No lower workspace crate depends on `execution`. This is an import-graph argument, not a runtime proof.
- **Decision [Decision]:** The candidate stays replay-only and disabled by default. **No strategy parameter changes are authorized.**

### Paired-Replay Evaluation

Captures record raw live feeds with zero strategy logic. Offline evaluation runs `paired-replay --repeat-baseline` per finalized capture:

1. Baseline Config #6 twice (`baseline_run1`, `baseline_run2`) to prove bit-exact replay determinism.
2. Candidate once over the identical raw events under the same conservative FIFO queue model.
3. Verify run and finalization manifests, zero secret leakage, and `reconciliation_diff_micro == 0`.

### Stage Boundaries

| Stage | Role | Current Status |
| :--- | :--- | :--- |
| **Development (IS)** | Exploratory diagnostics, bug fixes, feature design | `21` captures (`241w`), burned for OOS |
| **Candidate Selection** | Rank grids or candidate rules before freezing | `cand_b_admit_cancel` frozen; no further selection run |
| **Holdout** | Single-shot confirmatory OOS gate | Sealed: seed `#22`, candidates `#24`–`#26`; manifest still missing |
| **Forward Testing** | Prospective capture + frozen paired replay | `180` complete windows over `2` UTC dates; collection **stopped and deferred** |
| **Live Trading** | Real-capital CLOB execution and Relayer settlement | Unavailable; `canary-live` hard-gated off in [crates/cli/src/exec_cmd.rs](crates/cli/src/exec_cmd.rs) |

> **Profitability status [Verified Fact]:** No forward-testing profitability conclusion is established for the baseline or the candidate. Replay PnL is simulator output, not realized profit.

---

## 4. Forward Testing

### Campaign History

| Campaign | Complete Windows | UTC Dates | Paired Verification | Paired Net PnL Delta | Status |
| :--- | ---: | ---: | :--- | ---: | :--- |
| `fwd-20261127-cand_b_v1` | `60` | `1` (`2026-11-27`) | `3/4` initially; `4/4` after re-verification | `+$6.8104` (descriptive, all 4 sessions) | **Superseded** |
| `fwd-20261127-cand_b_v1-reverify` | `60` | `1` | `4/4` (`reconciliation_diff_micro = 0`, bit-exact parity) | unchanged | **Superseded** |
| `fwd-20261128-cand_b_v1` | `120` | `1` (`2026-11-28`) | `8/8` | `+$8.8456` | **Stopped** |

**Relationship [Verified Fact]:** Campaign `20261127` was recorded on the pre-fix binary and failed one session's verification on a `+28` post-expiry `entry_gate_evals` counter mismatch with zero financial impact. PR #87/#88 fixed that guard, and the same four untouched raw captures were re-verified under `…-reverify` with `4/4` passing. Campaign `20261128` was then collected on the fixed binary (`7059363`, `binary_sha256 a027c322…`, simulator `fifo-v2-full-depth-conservative-unknown`). It is a fresh sample, not an extension of `20261127`.

### `fwd-20261128-cand_b_v1` Results and Limitations

- **Sample [Verified Fact]:** `120` complete windows from `8` verified captures on one UTC date. One capture (`28-11_18-30-52Z`) failed integrity and is quarantined; it enters no total.
- **Delta [Verified Fact]:** `+$8.8456` paired realized PnL difference. Baseline `-$5.8029`, candidate `+$3.0427`.
- **Concentration [Verified Fact]:** `114 / 120` windows are identical in both arms. `6` differ. One window (`btc-updown-5m-1795882200`, capture `15:25`) supplies `+$7.8000`, or **`88.2%`** of the total. Excluding that capture the remaining `105` windows total `+$1.0456`.
- **Statistics [Verified Fact]:** Per-capture mean `+$1.1057`, clustered SE `$0.9701`, `t = 1.14` over `8` clusters. Cluster bootstrap 95% interval `-$0.5742` to `+$24.9152`, which includes zero. The sample is far below the `400`-fill gate and the `400–500` window / `7–10` UTC-day target.
- **Mechanism [Verified Fact]:** The gain is avoided losing merge cost, not added winning merge cost. The gate withheld an UP quote; the baseline placed a different UP quote 100 ms later, filled it at `$0.41`, then bought DOWN at `$0.98` and merged `20` pairs at a `$1.39` pair cost (`-$7.80`). The candidate never acquired the first leg.
- **Costs observed [Verified Fact]:** The gate removed winners in `2` windows (`-$0.7043` combined). Submissions and cancels rose by roughly `37%`.
- **Excluded effects [Verified Fact]:** Fees are zero, rebates excluded, `flatten_attempts = 0`, and stranded shares are identical in both arms (`24.60sh`).
- **Interpretation [Hypothesis]:** The mechanism is real and traceable but not demonstrated to repeat. The data cannot separate "the gate is good" from "the gate was lucky once".

**Campaign 1 summary [Verified Fact]:** `57 / 60` windows identical; `3` diverged; one window (`S3 W06`, `+$8.8000`) supplied `129%` of the total delta. Same concentration pattern as campaign 2. Full report: `logs/forward-testing/fwd-20261127-cand_b_v1/reports/campaign-consolidated-review.md`.

### Collection Decision

**[Decision — 2026-11-29]** The operator decided to **defer further Forward Testing collection**. Both campaigns are stopped. Do not start another campaign or collection session, and do not rebuild the campaign binary. Both campaign directories remain read-only evidence.

---

## 5. Engineering Limitations

**[Verified Fact]** These limits bound how far the replay evidence can be trusted:

- **Mainnet live execution:** hard-gated off. `exec --mode canary-live` returns an error in [crates/cli/src/exec_cmd.rs](crates/cli/src/exec_cmd.rs).
- **Relayer merge submission:** [crates/execution/src/settlement.rs](crates/execution/src/settlement.rs) posts a `"calldataPreview"` payload, not an ABI-encoded signed relayer transaction.
- **Mandatory flatten:** `0` executions in both campaigns (`flatten_attempts = 0`, `flattens_executed = 0`). The flatten path remains unexercised in forward testing.
- **Simulator fees:** zero (`fees_paid_micro = 0`). No taker fee, no cancel fee, no relayer cost.
- **Cancel model:** [crates/paper-sim/src/fifo_book.rs](crates/paper-sim/src/fifo_book.rs) models cancel latency only. Cancels always succeed; rejection and partial acknowledgement are not modeled.
- **Queue model:** conservative FIFO with unknown-queue placement. Real queue priority remains an assumption.
- **No pricer/Tier trace:** the current replay record cannot answer why a given quote was priced or tiered.

---

## 6. Outstanding Engineering Work

**[Verified Fact]** These gaps are open on `main` at `ff2221b`:

1. **Merge provenance and flatten fee in `LifecycleMergeEvent`** ([crates/cli/src/lifecycle_report.rs](crates/cli/src/lifecycle_report.rs)): emits `merged_pairs_micro`, costs, `pair_cost_micro`, `realized_gain_micro`, `total_merged_micro`. It has no maker-vs-flatten `source` / `is_maker` provenance and no `flatten_fee_micro`.
2. **Per-window merge gain breakdown in `WindowEndEvent`** ([crates/cli/src/lifecycle_report.rs](crates/cli/src/lifecycle_report.rs)): records `merges_count` and `total_pairs_merged_micro` but omits `merge_gain_micro`, `positive_merge_gain_micro`, and `negative_merge_loss_micro`, forcing external rescan of raw `"event":"merge"` rows.
3. **Incomplete-window exclusion in `Get-SurvivalInputs`** ([scripts/sweep-params.ps1](scripts/sweep-params.ps1)): builds the window PnL series from `window_end` / `epoch_rollover` events without checking `complete=false`. Trailing unsettled mark-to-market can enter realized IS/OOS gate metrics. The current guard only checks series length against `TotalWindows`.
4. **Churn and cancel-failure pricing:** campaign 2 raised submissions and cancels about `37%`. No cancel-failure probability or per-cancel fee is modeled, so this cost is unpriced.

---

## 7. Data Governance and Holdout

> **Safety confirmation:** No sealed Holdout file was opened, hashed, or inspected to produce this section.

| Capture Group | Classification | Permitted Use | State |
| :--- | :--- | :--- | :--- |
| Captures `#1`–`#21` (`241` windows) | Development / In-Sample (burned for OOS) | Diagnostics, replay regression tests, root-cause studies | Burned after `180`-run sweeps |
| Capture `#22` | Sealed Holdout seed | None until formal unlock | Sealed |
| Capture `#23` | Excluded (incomplete) | None | Incomplete `.inprogress.jsonl` |
| Captures `#24`–`#26` | Sealed Holdout candidates | None until formal unlock | Sealed, uninspected |
| `fwd-20261127-cand_b_v1` (+ reverify) | Forward-testing corpus | Frozen paired replay only | Stopped, read-only |
| `fwd-20261128-cand_b_v1` | Forward-testing corpus | Frozen paired replay only | Stopped, read-only |

**[Verified Fact]** A tracked Holdout manifest (`holdout-manifest.sha256`) and inspection ledger (`docs/holdout-inspection-ledger.md`) still do not exist on `main`. Do not unlock, replay, or inspect `#22` or `#24`–`#26` before that manifest and the single-shot unlock protocol are committed.

---

## 8. NEX Sandbox (`Amoy 80002`)

**[Verified Fact / Snapshot]** `poly-as sandbox` is integrated ([crates/execution/src/nex.rs](crates/execution/src/nex.rs), [docs/nex-sandbox-runbook.md](docs/nex-sandbox-runbook.md)).

- **Exercised:** public read-only connectivity (`sandbox health`, pinned ingress DNS, market discovery fallback, book reads, public market WebSocket reconnect and snapshot rebuild).
- **Not configured or verified:** authenticated L2 trading, Amoy POL gas and test `pUSD` funding/approvals, authenticated user WebSocket reconciliation, and end-to-end order place/read-back/cancel.
- **Restriction:** sampled NEX books lack organic microstructure. NEX is an execution-plumbing testbed, not a calibration venue.

---

## 9. Current Phase and Next Actions

**[Verified Fact] Current phase:** Forward-testing Phase 1 complete with statistically insufficient evidence. Two campaigns, `180` complete windows, `2` UTC dates, both stopped. The candidate remains frozen and replay-only. No promotion decision is supported.

**[Decision]** Collection is deferred. The next work is engineering and design, not more data.

**[Recommendation]** Priority order:

1. **Close the three telemetry and scoring gaps** in §6 as separate small PRs cut from `main`: merge provenance and flatten fee, per-window merge gain breakdown, and `complete=false` filtering in `Get-SurvivalInputs`. Item 3 protects future gate verdicts from unsettled windows and is the highest-value fix.
2. **Price the churn and cancel-failure risk** before any further candidate evaluation. Add a cancel-failure model and a per-cancel cost, then re-read the `+$1.0456` residual gain excluding the top capture.
3. **Formalize Holdout governance** before any unlock: commit the manifest and inspection ledger.
4. **Design the next candidate hypothesis as a separately versioned rule** (for example `cand_b_v2` conditioned on Binance spot drift or a wider spread threshold). Never edit frozen `cand_b_admit_cancel`. Freeze it before any new capture.
5. **Resume collection only on explicit operator authorization.**
   - The `400–500` window / `7–10` UTC-date range is an operational planning target for regime breadth. It is not a statistical acceptance threshold.
   - No statistical acceptance criteria are approved.
   - The campaign analysis proposed three criteria that the operator has not approved. Treat them as proposals awaiting approval, not as an existing pre-registered protocol:
     - Positive paired improvement after removing the largest capture.
     - At least `7` distinct UTC dates.
     - Clustered `t > 2.0`.
