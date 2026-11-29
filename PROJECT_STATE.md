# Project State

- **Last verified repository state:** `2026-11-29T12:00Z` (`2026-11-29 14:00+02:00`), commit `2ca9f32f6a7d3b77b941ef8dd009dc0dd2d82967` (PR #92) on `main`.
- **Operational audit snapshot:** `2026-11-29T11:34Z`. Campaign counts and feed findings below were read from metadata, manifests, and logs in the current forward-testing worktree.
- **Status volatility:** Repository facts are checked at the stated commit. Process and campaign counts are point-in-time observations and can change.
- **Scope of these facts:** Repository facts below were checked on `main` at `2ca9f32` (PR #92). Later documentation-only merges advance `main` without changing them.

> **Epistemic labels:** **[Verified Fact]** checked against repository state; **[Audit Snapshot]** point-in-time operational observation; **[Hypothesis]** candidate claim under test; **[Recommendation]** prioritized next action.

## 1. Mission and Research Principles

**[Verified Fact]** This project builds and validates a pure-Rust, terminal-first Avellaneda-Stoikov dual-bid market maker (`poly-as`) for Polymarket cryptocurrency markets, starting with 5-minute BTC UP/DOWN epochs.

The goal is sustainable net profitability under realistic queue priority, latency, fees, adverse selection, and settlement exposure. Profitability remains unproven.

- Keep Development, Candidate Selection, Holdout, Forward Testing, and Live Trading datasets separate.
- Preserve frozen experiments and evaluation thresholds. Filter 4 requires at least 400 fills under conservative queue decay.
- Protect active capture processes, files, and build profiles.
- Mainnet `canary-live` remains hard-gated off in [exec_cmd.rs](crates/cli/src/exec_cmd.rs).

See [AGENTS.md](AGENTS.md), [CONSTRAINTS.md](CONSTRAINTS.md), and [strategy-verification-spec.md](docs/strategy-verification-spec.md).

## 2. Main Repository State

### Current main

- **[Verified Fact] HEAD:** `2ca9f32f6a7d3b77b941ef8dd009dc0dd2d82967` (merge of PR #92), synced with `origin/main`, with the primary checkout on `main` and a clean tree.
- **[Verified Fact] PRs merged after #82:**
  - **#83:** Added this project-state entry point, separating verified repository facts from dated operations.
  - **#84:** Set live terminal output as the default for lengthy replays and tests.
  - **#85:** Added replay-only `cand_b_admit_cancel`, feed and simulator hardening, immutable run manifests, lifecycle telemetry, and the forward capture/paired-replay pipeline.
  - **#86:** Redesigned lifecycle output and added baseline-versus-candidate evaluation to forward-test reports.
  - **#87:** Skipped entry-gate telemetry evaluation after epoch settlement.
  - **#88:** Promoted the #87 telemetry fix to `main`.
  - **#89:** Added a visual presentation for PR #85.
  - **#90:** Retained clean complete windows from partially damaged captures while quarantining damaged windows.
  - **#92:** Synchronized this project-state file with `main` after PR #90.
- **[Verified Fact]** Core phases 0–5, historical data tooling, and the NEX Amoy sandbox are implemented. See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) and [docs/README.md](docs/README.md).

### Current operational worktrees

| Checkout | Branch | Commit | Snapshot |
| :--- | :--- | :--- | :--- |
| Primary checkout | `main` | `2ca9f32` | Clean tree, synced with `origin/main` |
| Forward-testing checkout | `forward-campaign/fwd-20261128-cand-b-v1` | `64da9da` | Campaign files audited read-only |

## 3. Strategy and Evaluation

### Provisional baseline and frozen candidate

**[Verified Fact]** [DEFAULTS.json](DEFAULTS.json) defines Config #6 as the provisional research baseline, not a production-validated strategy. On the development corpus it showed pair-merge gains offset by directional settlement losses and remains below the 400-fill survival threshold. See [sweep-results-investigation.md](docs/sweep-results-investigation.md) and [merge-edge-retention-feasibility.md](docs/merge-edge-retention-feasibility.md).

**[Verified Fact]** The frozen candidate `cand_b_admit_cancel` adds a replay-only flat first-leg gate: spread at least `30,000` micro-USDC, trailing 5-second signed Polymarket Sell-minus-Buy flow above zero, and flat inventory. When active, it blocks new first-leg quotes and cancels resting first-leg quotes. Defaults and calibration are unchanged.

**[Verified Fact]** Paired evaluation runs Baseline Config #6 twice for deterministic comparison and the candidate once on the same raw capture. It verifies manifests, accounting, and replay repeatability.

### Stage boundaries

| Stage | Current status |
| :--- | :--- |
| Development | 21 captures and 241 windows are burned for OOS selection. |
| Candidate Selection | `cand_b_admit_cancel` is frozen for forward evaluation. |
| Holdout | #22 and #24–#26 remain sealed. The tracked unlock manifest and inspection ledger are still absent from `main`. Do not inspect or replay these files. |
| Forward Testing | **[Audit Snapshot — 2026-11-29]** Current campaign is `fwd-20261128-cand_b_v1`; see §4. |
| Live Trading | Unavailable; mainnet `canary-live` is hard-gated off in [exec_cmd.rs](crates/cli/src/exec_cmd.rs). |

**[Verified Fact] Profitability status:** No forward-testing profitability conclusion has been established.

## 4. Forward-Testing Campaign Audit

**[Audit Snapshot — 2026-11-29T14:23Z]** The current campaign is `fwd-20261128-cand_b_v1`, in the separate worktree `forward-campaign/fwd-20261128-cand-b-v1` on branch `forward-campaign/fwd-20261128-cand-b-v1`. The campaign identity records engine commit `7059363ae2a93f64cda376ee3a1dbbafd736e68a`, clean at capture, and frozen candidate settings.

- **Processes:** No `poly-as.exe` capture or paired-replay process was found during the audit. No matching pipeline/replay process was found.
- **Complete windows:** 135 valid complete 5-minute windows from 9 accepted captures across 10 recordings. The recordings hold 150 complete windows in total; Session 8 contributed zero valid windows and remains quarantined. The progress report lists zero incomplete windows among accepted captures.
- **Paired replays:** 9 paired-replay sets passed, one for each accepted capture. Each set contains two baseline runs and one candidate run. Repeat differences and accounting reconciliation were zero.
- **Feed health by session:**
  - Sessions 1 and 3: one CLOB disconnect/reconnect each; Session 3 also had one CLOB stale timeout. Both passed validation.
  - Sessions 2, 4, and 7: clean capture health; all passed.
  - Session 5: capture health clean; replay reported one feed-stale trip and no disconnect trip. Passed.
  - Session 6: one CLOB disconnect/reconnect and one CLOB stale timeout. Passed.
  - Session 8: quarantined; 45 disconnects (24 CLOB, 21 Binance), 11 Binance stale timeouts, and 13 ring overflows, including 656 dropped Binance frames. Its 15 raw complete windows received no campaign credit and were not replayed.
  - Session 9: capture health clean; replay reported one feed-stale trip and no disconnect trip. Passed.
  - Session 10: capture and replay health clean (0 disconnects, 0 stale trips, 0 ring overflows, 14 parse warnings). Passed.
- **Performance observation:** The paired verification reports record a candidate-minus-baseline realized delta of **+$8.7227** across the 9 accepted captures, with a worst capture delta of **−$0.5742**. This covers 135 windows across two UTC dates (`2026-11-28`, `2026-11-29`), below the 400–500-window planning target and 7–10 UTC dates. It is not evidence of established profitability.
- **Delta concentration [Audit Snapshot — 2026-11-29T14:23Z]:** The paired delta rests on one capture. At capture level, 4 of 9 captures are exact ties, 3 are positive, and 2 are negative. Capture `28-11_15-25-43Z` contributed `$7.80`, or **89.42%** of the total delta. Dropping that capture leaves `+$0.9227`. Fills were 205 for the baseline and 176 for the candidate, both below the 400-fill gate. `analysis/windows_paired.json` now holds 135 windows across 9 sessions, and `scripts/forward_window_verdict.py` reproduces the intervals from it.
- **Pre-registered verdict rule [Verified Fact — 2026-11-29T16:40Z]:** [forward-testing-400-window-decision-rule.md](docs/forward-testing-400-window-decision-rule.md) fixes the primary metric, the risk guardrails, the sample size, and the four verdict classes for the 400-window decision. [forward_window_verdict.py](scripts/forward_window_verdict.py) executes that rule on `windows_paired.json` and `fills.json`, and enforces the section 2 acceptance table from the campaign `metadata/` and `reports/` directories. On the 135 accepted windows from 9 captures it reports a mean return of `+1.229%` per window, a window-level `95%` CI of `[-0.122%, +3.705%]`, a day-clustered CI of `[-0.156%, +1.402%]`, and the verdict `UNDETERMINED` on two failed preconditions: `2` UTC dates against the `10` required, and `135` windows against the `400` required. It rejects the quarantined capture for `integrity_ok_false`. A partial capture is admissible, because the out-come-blind capture filter drops a broken window alone (decision-rule Amendment 4). The 13-window capture stays out until its paired replay reports `all_passed`. [build_paired_dataset.py](scripts/build_paired_dataset.py) rebuilds `windows_paired.json` and `fills.json` from the paired reports, and reproduces the 135-row dataset byte for byte. These figures supersede the unverified intervals noted above.

- **Progress [Observation — 2026-11-29T18:55Z]:** Two paired replays passed and added 27 windows. The campaign holds **161 usable windows from 11 accepted captures** across 2 UTC dates. These figures supersede the 135-window figures above. Capture `29-11_16-53-25Z_..._14w` kept 14 of 15 windows, because the filter dropped one with 5 CLOB disconnects. Capture `29-11_14-20-42Z_..._13w` passed replay, and one of its windows is incomplete, so 12 are usable. [forward_window_verdict.py](scripts/forward_window_verdict.py) reports `+0.922%` mean return, sd `10.998%`, window CI `[-0.353%, +2.911%]`, day CI `[+0.041%, +1.223%]`, and `UNDETERMINED` on `161` windows against `400`. All six guardrails pass. The point estimate fell from `+1.278%` at 149 windows to `+0.922%` at 161, so 12 windows moved it by 28%. The day-clustered interval rests on 2 UTC dates and is not interpretable yet.

The campaign report and paired verification manifests remain in the forward worktree under `logs/forward-testing/fwd-20261128-cand_b_v1/`. These are local operational artifacts and are not committed.

## 5. Data Governance

| Capture group | Classification | Permitted use |
| :--- | :--- | :--- |
| #1–#21 | Development / In-Sample, burned for OOS | Exploratory analysis and regression only |
| #22 | Sealed Holdout seed | None until formal unlock |
| #23 | Excluded incomplete capture | Excluded from Holdout and clean OOS gates |
| #24–#26 | Sealed Holdout candidates | None until formal unlock |
| `fwd-20261128-cand_b_v1` | Prospective Forward Testing | Frozen paired replay only |

**[Audit Snapshot]** No sealed Holdout files were opened, hashed, or replayed for this update. Formal Holdout manifest and inspection-ledger artifacts remain a prerequisite to any unlock.

## 6. NEX Sandbox (`Amoy 80002`)

**[Verified Fact]** Public/read-only connectivity has been exercised. Authenticated trading, funding, user-feed reconciliation, and end-to-end order placement remain unconfigured and unverified. NEX is an execution-plumbing testbed, not a calibration venue. See [nex-sandbox-runbook.md](docs/nex-sandbox-runbook.md).

## 7. Outstanding Engineering Work

**[Verified Fact on current `main`]** These follow-ups remain after PR #85–#90:

1. `LifecycleMergeEvent` lacks maker-versus-flatten provenance and flatten fee attribution.
2. `WindowEndEvent` lacks per-window positive and negative merge-gain breakdowns.
3. `Get-SurvivalInputs` in [sweep-params.ps1](scripts/sweep-params.ps1) still collects `complete=false` window events into `WindowNets`; incomplete windows can affect realized gate metrics.

PR #85 merged forward-testing telemetry and manifests into `main`. That telemetry now supports the campaign's paired-replay verification.

## 8. Recommended Next Actions

**[Recommendation]**

1. Continue prospective collection on additional UTC dates under the frozen experiment identity. Keep Session 8 excluded.
2. Do not change strategy parameters or treat the current positive paired delta as a result. Reassess after the pre-registered collection breadth and fill gates are met.
3. Plan the three remaining telemetry and scoring fixes as separate engineering changes. Preserve sealed Holdout data until the unlock manifest and inspection ledger are committed.
