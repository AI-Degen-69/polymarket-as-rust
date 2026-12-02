# Project State

- **Last verified repository state:** `2026-12-01T20:22Z`. The facts below were checked on `main` at `0a542bc`, the merge commit of PR #126, synced with `origin/main`.
- **Operational audit snapshot:** `2026-12-01T20:22Z` (from `windows_paired.json` modification time) for campaign counters. No active `poly-as.exe` or replay process was running.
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

- **[Verified Fact] HEAD:** `main` is synced with `origin/main`, and the primary checkout is clean. Each merge advances HEAD, so this file records a verification commit and does not pin a live HEAD. For the current commit, read `git log -1 --format=%h`. The facts here were checked at `0a542bc`, the merge commit of PR #126. Two untracked explainer files sit under `docs/explanations/`, plus `scripts/__pycache__/`.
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
  - **#116:** Recorded Amendment 5 (lowered UTC-date floor from `10` to `3`, keeping `MIN_WINDOWS = 400`).
  - **#122–#125:** Published paper-fill print test results, split fill run labels in datasets/verdict scripts, and cleared ruff findings.
  - **#126:** Recorded truncation provenance (`truncation`, `excluded_window_reasons`, `source_feed_health`) inside capture metadata and `feeds_summary`.
- **[Verified Fact]** Core phases 0–5 and the NEX Amoy sandbox are implemented. See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) and [docs/README.md](docs/README.md).
- **[Decision — 2026-12-02]** The PMData historical pipeline was removed from `main`. Deleted: the `historical-data` crate, `poly-as pmdata`, the `--source-filter` and `--min-book-quality` replay flags, the canonical (`CanonicalEvent`) replay branch, the `PMDATA_*` config keys, and `docs/pmdata/`. No strategy or calibration default changed. Git history keeps the removed code and research reports. The `data/pmdata` and `data/canonical` folders were already absent from disk.

### Current operational worktrees

| Checkout | Branch | Verified commit | Snapshot |
| :--- | :--- | :--- | :--- |
| Primary checkout | `main` | `0a542bc` (merge of PR #126) | Snapshot `2026-12-01T20:22Z`: clean tracked tree, synced with `origin/main` |
| Forward-testing checkout | `forward-campaign/fwd-20261128-cand-b-v1` | `d8fb14b` | Campaign files audited read-only |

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

**[Audit Snapshot — 2026-12-01T20:22Z]** The current campaign is `fwd-20261128-cand_b_v1`, in the separate worktree `forward-campaign/fwd-20261128-cand-b-v1` on branch `forward-campaign/fwd-20261128-cand-b-v1` (`d8fb14b`). The campaign identity records engine commit `7059363ae2a93f64cda376ee3a1dbbafd736e68a`, clean at capture, and frozen candidate settings.

- **Processes:** No active `poly-as.exe` or replay process.
- **Recordings:** `30` paired recordings hold `405` paired windows, of which `404` are usable. Two incomplete recordings (`28-11_18-30-52Z_1h19m28s_15w.incomplete` and `01-12_15-33-06Z_3m47s_1w.incomplete`) stay quarantined, have no paired verification, and contribute `0` windows.
- **Valid windows:** `404` usable windows of `405` paired across `4` UTC dates (`2026-11-28`, `2026-11-29`, `2026-11-30`, `2026-12-01`).
- **Verified pairs:** `30` captures and `404` usable windows pass paired replay with `all_passed == true`. `analysis/windows_paired.json` holds `405` rows and was last rebuilt `2026-12-01T20:22Z`. No replay backlog.
- **Progress counters:** `6` truncated captures dropped `8` windows. The campaign holds `0` duplicate captures, `0` overlapping slugs, `61` feed-health interruptions, and `2` data-quality failures.
- **Verdict status:** `UNDETERMINED` (`day-clustered interval is binding`). A fresh run of `scripts/forward_window_verdict.py` covers `404` usable windows and excludes `1` incomplete window from `29-11_14-20-42Z`. It reports `4` distinct UTC dates, `+$7.1592` total delta (`+$0.017721` per window), delta sd `$0.913938`, `$7.5058` notional per window, `+0.2361%` return per window, return sd `12.1764%`, window CI `[-0.9522%, +1.4163%]`, day CI `[-0.9799%, +1.0809%]`, and `570` windows for `+/-1%`. All six guardrails pass (`cand_tail_le_base` `[-12.3938, -12.3938]`, `failed_flattens` `0`, `flatten_attempts` `0`, `cand_stranded_le_base` `[164.09, 134.13]`, `cand_dust_ticks_le_base` `[12000, 10050]`, `fees_micro` `0`). The `400`-window Filter 4 floor and the `3`-date Amendment 5 floor are both satisfied; the day-clustered interval still contains zero.
- **Remaining work:** `0` windows remaining for the `400`-window Filter 4 floor (`404 / 400`). Both the window gate and the Amendment 5 date gate are satisfied.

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
5. Replay gap coverage: the canonical replay path removal also removed the only test that drove a gap over `600s` through `lifecycle --source replay` and asserted mandatory flatten before settlement. Simulator-level `MandatoryFlatten` coverage remains ([lifecycle_cmd.rs](crates/cli/src/lifecycle_cmd.rs)). A replacement test on the raw capture replay path is missing.

PR #85 merged forward-testing telemetry and manifests into `main`. That telemetry now supports the campaign's paired-replay verification.

## 8. Recommended Next Actions

**[Recommendation]**

1. **Honor the `400`-window `UNDETERMINED` decision rule:** Per [forward-testing-400-window-decision-rule.md](docs/forward-testing-400-window-decision-rule.md), do not promote and do not retire `cand_b_admit_cancel` on `404` windows (`+0.2361%` mean, `12.1764%` sd, day CI95 `[-0.9799%, +1.0809%]`, `n = 570` for `+/-1%`). Do not recommend more forward collection as a default.
2. **Keep parameters frozen and Holdout sealed:** Do not tune parameters on forward data or unlock Holdout `#22` and `#24–#26` without a formal unlock manifest and inspection ledger.
3. **Decide next research / engineering step:** Either investigate why the gate delta is near zero across sessions (on Development data / diagnostic analysis) or complete the remaining telemetry/scoring fixes in §7 before designing a new candidate.
