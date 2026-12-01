# Project State

- **Last verified repository state:** `2026-12-01T01:04Z`. The facts below were checked on `main` at `6696f32`, the merge commit of PR #114, synced with `origin/main`. PR #108–#114 closed the Filter 4 window-gate and date-target work: `a13b353`, `83f9973`, `d5b4bdc`, `dcdc9fa`, `334b4ca`, `1b62329`, `6696f32`.
- **Operational audit snapshot:** `2026-11-30T19:28Z` for campaign counters. A read-only campaign check found no active `poly-as.exe` and no replay process.
- **Status volatility:** Repository facts are checked at the stated commit. Process and campaign counts are point-in-time observations and can change.
- **Scope of these facts:** Repository facts below were checked on `main` after the merge of PR #114. Later documentation-only merges advance `main` without changing them.

> **Epistemic labels:** **[Verified Fact]** checked against repository state; **[Audit Snapshot]** point-in-time operational observation; **[Hypothesis]** candidate claim under test; **[Recommendation]** prioritized next action.

## 1. Mission and Research Principles

**[Verified Fact]** This project builds and validates a pure-Rust, terminal-first Avellaneda-Stoikov dual-bid market maker (`poly-as`) for Polymarket cryptocurrency markets, starting with 5-minute BTC UP/DOWN epochs.

The goal is sustainable net profitability under realistic queue priority, latency, fees, adverse selection, and settlement exposure. Profitability remains unproven.

- Keep Development, Candidate Selection, Holdout, Forward Testing, and Live Trading datasets separate.
- Preserve frozen experiments and evaluation thresholds. Filter 4 requires at least 400 complete windows under conservative queue decay.
- Protect active capture processes, files, and build profiles.
- Mainnet `canary-live` remains hard-gated off in [exec_cmd.rs](crates/cli/src/exec_cmd.rs).

See [AGENTS.md](AGENTS.md), [CONSTRAINTS.md](CONSTRAINTS.md), and [strategy-verification-spec.md](docs/strategy-verification-spec.md).

## 2. Main Repository State

### Current main

- **[Verified Fact] HEAD:** `main` is synced with `origin/main`, and the primary checkout is clean. Each merge advances HEAD, so this file records a verification commit and does not pin a live HEAD. For the current commit, read `git log -1 --format=%h`. The facts here were checked at `6696f32`, the merge of PR #114. Two untracked explainer files sit under `docs/explanations/`, plus `scripts/.tmp-verify.ps1`.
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
  - **#93–#96:** Recorded campaign concentration, stated the scope of recorded facts, indexed the forward-testing documents, and updated the audit to Session 10.
  - **#97–#98:** Pre-registered the 400-window decision rule and added its verdict runner.
  - **#99:** Enforced the section 2 acceptance table inside the verdict runner.
  - **#100:** Admitted a capture that drops a broken window alone.
  - **#101:** Rebuilt the paired dataset from the paired reports.
  - **#102:** Recorded 161 forward windows from 11 captures.
  - **#103:** Added the sample-size table and the delta concentration to the decision rule.
  - **#104:** Recorded the completed replay set and the 234-window verdict.
  - **#105:** Recorded the 248-window verdict after the 30-11 capture.
  - **#107:** Recorded the 263-window verdict after the 30-11 evening capture.
  - **#108:** Made Filter 4 count complete windows instead of fills, with the measured `1.456` fills/window rate and the `t`-value table.
  - **#109:** Gated the sample-size verdict on windows in `scripts/sweep-params.ps1` through `MinValidationWindows` and `-TotalWindows`.
  - **#110:** Synced the spec's Filter 4 enforcement paragraph to the window gate and named the window-count source.
  - **#111:** Restated the collection targets, the validation bar, and the survival threshold in windows.
  - **#112:** Raised both boundary-report collection targets to `400` complete windows.
  - **#113:** Dropped the remaining fill-bar claims from the sweep documents and re-pointed every one at the `400`-window bar.
  - **#114:** Aligned the collection date target in `forward_test_pipeline.py` to the pre-registered `10` UTC dates.
- **[Verified Fact]** Core phases 0–5, historical data tooling, and the NEX Amoy sandbox are implemented. See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) and [docs/README.md](docs/README.md).

### Current operational worktrees

| Checkout | Branch | Verified commit | Snapshot |
| :--- | :--- | :--- | :--- |
| Primary checkout | `main` | `6696f32` (merge of PR #114) | Snapshot `2026-12-01T01:04Z`: clean tracked tree, synced with `origin/main` |
| Forward-testing checkout | `forward-campaign/fwd-20261128-cand-b-v1` | `64da9da` | Campaign files audited read-only |

## 3. Strategy and Evaluation

### Provisional baseline and frozen candidate

**[Verified Fact]** [DEFAULTS.json](DEFAULTS.json) defines Config #6 as the provisional research baseline, not a production-validated strategy. On the development corpus it showed pair-merge gains offset by directional settlement losses and remains below the 400-window survival threshold. See [sweep-results-investigation.md](docs/sweep-results-investigation.md) and [merge-edge-retention-feasibility.md](docs/merge-edge-retention-feasibility.md).

**[Verified Fact]** The frozen candidate `cand_b_admit_cancel` adds a replay-only flat first-leg gate: spread at least `30,000` micro-USDC, trailing 5-second signed Polymarket Sell-minus-Buy flow above zero, and flat inventory. When active, it blocks new first-leg quotes and cancels resting first-leg quotes. Defaults and calibration are unchanged.

**[Verified Fact]** Paired evaluation runs Baseline Config #6 twice for deterministic comparison and the candidate once on the same raw capture. It verifies manifests, accounting, and replay repeatability.

### Stage boundaries

| Stage | Current status |
| :--- | :--- |
| Development | 21 captures and 241 windows are burned for OOS selection. |
| Candidate Selection | `cand_b_admit_cancel` is frozen for forward evaluation. |
| Holdout | #22 and #24–#26 remain sealed. The tracked unlock manifest and inspection ledger are still absent from `main`. Do not inspect or replay these files. |
| Forward Testing | **[Audit Snapshot — 2026-11-30]** Current campaign is `fwd-20261128-cand_b_v1`; see §4. |
| Live Trading | Unavailable; mainnet `canary-live` is hard-gated off in [exec_cmd.rs](crates/cli/src/exec_cmd.rs). |

**[Verified Fact] Profitability status:** No forward-testing profitability conclusion has been established.

## 4. Forward-Testing Campaign Audit

**[Audit Snapshot — 2026-12-01T00:03Z]** The current campaign is `fwd-20261128-cand_b_v1`, in the separate worktree `forward-campaign/fwd-20261128-cand-b-v1` on branch `forward-campaign/fwd-20261128-cand-b-v1`. The campaign identity records engine commit `7059363ae2a93f64cda376ee3a1dbbafd736e68a`, clean at capture, and frozen candidate settings.

- **Processes:** A read-only check at `2026-12-01T01:56Z` found one live capture process (`PID 23664`, campaign worktree debug target) and no replay process.
- **Recordings:** `19` accepted recordings hold `279` paired windows, of which `278` are usable. The recording `28-11_18-30-52Z` stays quarantined, has no paired verification, and contributes `0` windows.
- **Valid windows:** `278` usable windows of `279` paired. `2026-11-28` holds `8` accepted captures, `2026-11-29` holds `5`, and `2026-11-30` holds `6`.
- **Verified pairs:** `19` captures and `278` usable windows pass paired replay with `all_passed == true`. `analysis/windows_paired.json` holds `279` rows and was last rebuilt `2026-12-01T00:03Z`. No replay backlog.
- **Replay throughput:** Measured on `2026-11-30` on capture `29-11_22-44-20Z` (`1h15m41s` tape): `baseline_run1` took `864.8s`, or `5.2` times real time. `candidate_run1` took `387.1s` on the same tape, because the gate suppresses quotes. Three runs cost about `35 min` per capture, assuming the repeat baseline matches the first. Verification runs faster than recording here. A second measurement on `30-11_17-11-52Z` (`1h18m9s` tape) took `279.3s`, `228.2s`, and `266.5s`, about `13 min` for three runs. A third measurement on `30-11_19-26-48Z` (`1h18m13s` tape) took `994.9s`, `970.3s`, and `1032.9s`, about `50 min` for three runs, because the candidate run did not shorten.
- **Progress counters:** 5 truncated captures dropped 6 windows. The campaign holds 0 duplicate captures, 0 overlapping slugs, 61 feed-health interruptions, and 1 data-quality failure (Session 8).
- **Verdict status:** `UNDETERMINED`. A fresh run of `scripts/forward_window_verdict.py` covers `278` usable windows and excludes `1` incomplete window from `29-11_14-20-42Z`. It reports `3` distinct UTC dates, `+$7.5572` total delta (`+$0.027184` per window), delta sd `$0.817356`, `$7.7231` notional per window, `+0.352%` return per window, return sd `10.5832%`, window CI `[-0.8%, +1.6879%]`, day CI `[-1.9852%, +1.3517%]`, and `430` windows for `+/-1%`. All six guardrails pass. The reason string is `only 278 usable windows, 400 required`, so the window gate fires first and the block names windows, not dates. The `3`-date floor is a recorded exception to section 5.2 (Amendment 5), so this verdict inherits that caveat and the floor is not pre-registered. The three date atoms hold about `43%`, `25%`, and `32%` of the sample, which is a validity limit of the day-clustered interval, not a passing guardrail.
- **Remaining work:** `122` windows to reach `400`. The date gate is satisfied at `3` dates under Amendment 5.

**[Verified Fact] Pre-registered verdict rule:** [forward-testing-400-window-decision-rule.md](docs/forward-testing-400-window-decision-rule.md) fixes the primary metric, the risk guardrails, the sample size, and the four verdict classes. [forward_window_verdict.py](scripts/forward_window_verdict.py) executes that rule and enforces the section 2 acceptance table from the `metadata/` and `reports/` directories. It rejects a capture whose integrity fails. It admits a partial capture, because the capture filter drops a broken window alone without reading fills or PnL (Amendment 4). [build_paired_dataset.py](scripts/build_paired_dataset.py) rebuilds `windows_paired.json` and `fills.json` from the paired reports.

**[Observation — 2026-12-01]** The per-window delta is concentrated in two windows, and the campaign total does not survive their removal. [forward-delta-attribution.md](docs/forward-delta-attribution.md) records the recomputation on `278` usable windows: total `+$7.5572`, and `-$7.8911` with the two largest windows removed.

The campaign report and paired verification manifests remain in the forward worktree under `logs/forward-testing/fwd-20261128-cand_b_v1/`. These are local operational artifacts and are not committed.

**[Decision — 2026-12-01]** The owner lowered the UTC-date floor for the verdict from `10` to `3`. `MIN_WINDOWS = 400` and every verdict threshold stay unchanged. PR #116 records this as Amendment 5 in [forward-testing-400-window-decision-rule.md](docs/forward-testing-400-window-decision-rule.md). Amendment 5 follows the `UNDETERMINED` reading at `278` windows. It is a disclosed exception to section 5.2, not a pre-registered rule. The campaign now satisfies the date gate at 3 dates. The window gate still blocks, at 278 usable windows on the last live read.

**[Refresh procedure]** Every forward-audit refresh follows these four steps.
1. Run `scripts/forward_window_verdict.py` fresh. Do not copy a figure from this file.
2. Read the six progress counters from `reports/collection_progress.json`. Do not count manifests.
3. Stamp the snapshot from the `windows_paired.json` modification time, not from the clock.
4. Grep the whole file for every figure being replaced before committing. Sections 4 and 8 both quote the mean and variability figures.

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
4. Ring overflows: the quarantined capture `28-11_18-30-52Z` hit 13 ring overflows. Its tape is kept as the only evidence. This is a watch item, not a blocker, and is deferred until it recurs in another capture.

PR #85 merged forward-testing telemetry and manifests into `main`. That telemetry now supports the campaign's paired-replay verification.

## 8. Recommended Next Actions

**[Recommendation]**

1. Collect to 400 windows. Amendment 5 lowers the date floor to 3, so the date gate no longer binds. Only the window gate remains. Keep Session 8 excluded.
2. Keep the window floor. Do not lower `MIN_WINDOWS`. At the measured `+0.352%` mean and `10.5832%` sd, the 400-window verdict is `UNDETERMINED` by arithmetic, so more windows cannot promote the candidate.
3. Keep parameters frozen. Do not treat the paired delta as a result. Reassess at the pre-registered breadth and fill gates.
4. Plan the three remaining telemetry and scoring fixes as separate engineering changes. Preserve sealed Holdout data until the unlock manifest and inspection ledger are committed.
