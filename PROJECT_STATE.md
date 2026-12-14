# Project State

- **Last verified repository state:** `2026-12-06T23:46Z`. The repository facts below were checked against `origin/main` at `af85564`, the merge commit of PR #186.
- **Operational audit snapshot:** `2026-12-02T14:55Z` (from `windows_paired.json` modification time) for campaign counters. No active `poly-as.exe` or replay process was running.
- **Status volatility:** Repository facts are checked at the stated commit. Process and campaign counts are point-in-time observations and can change.
- **Scope of these facts:** Repository facts below were checked on `main` after the merge of PR #186. Later documentation-only merges advance `main` without changing them.

> **Epistemic labels:** **[Verified Fact]** checked against repository state; **[Audit Snapshot]** point-in-time operational observation; **[Hypothesis]** candidate claim under test; **[Recommendation]** prioritized next action.

## 1. Mission and Research Principles

**[Verified Fact]** This project builds and validates a pure-Rust, terminal-first Avellaneda-Stoikov dual-bid market maker (`poly-as`) for Polymarket cryptocurrency markets, starting with 5-minute BTC UP/DOWN epochs.

The goal is sustainable net profitability under realistic queue priority, latency, fees, adverse selection, and settlement exposure. Profitability remains unproven.

- Keep Development, Candidate Selection, Holdout, Forward Testing, and Live Trading datasets separate.
- Preserve frozen experiments and evaluation thresholds. Filter 4 requires at least 400 pristine windows under conservative queue decay.
- Protect active capture processes, files, and build profiles.
- Mainnet `canary-live` remains hard-gated off in [exec_cmd.rs](crates/cli/src/exec_cmd.rs).

See [AGENTS.md](AGENTS.md), [CONSTRAINTS.md](CONSTRAINTS.md), and [strategy-verification-spec.md](docs/strategy-verification-spec.md).

## 2. Main Repository State

### Current main

- **[Verified Fact] HEAD:** `origin/main` moves with every merge, so this line pins no commit hash. For the current commit, read `git log -1 --format=%h` or `gh pr list --state merged --limit 1`. On 2026-12-08 the primary checkout matched `origin/main`, with a clean tree, no untracked files, and no unmerged local branches. The 2026-12-04 closeout committed the Nov forensic audit explainer and the paper-fill preview captures, and excluded the local `temp/` scratch directory and the `topology-snapshot.*` diagnostics.
- **[Verified Fact] Merges after PR #160 touch documentation and replay tooling only.** No engine behaviour changed:
  - **#168:** Counted pristine windows and dropped markout from the filter ladder.
  - **#169:** Defined research track 1 in [GLOSSARY.md](GLOSSARY.md).
  - **#172:** Treated the `769w` pool as regime evidence.
  - **#174:** Added [scripts/score_sweep.py](scripts/score_sweep.py).
  - **#175:** Fixed `-IncludeForwardCampaign` in [scripts/sweep-params.ps1](scripts/sweep-params.ps1).
  - **#176:** Added [docs/arm-lineage.md](docs/arm-lineage.md).
  - **#186:** Made [scripts/score_sweep.py](scripts/score_sweep.py) tie sub-metrics whose spread is noise, and recorded the corrected `769`-window table.
- **[Verified Fact] Merges #187–#192 after the `af85564` verification point.** Titles read from GitHub. The engine-side changes in #189–#191 were not re-audited here.
  - **#187:** Moved this verification point to `af85564`.
  - **#188:** Indexed the sweep parameter surface.
  - **#189:** Auto-cleaned raw captures after a verified pristine export.
  - **#190:** Added the disjoint Split A/B tournament, deferred order gates, and fresh-slate behavior axes.
  - **#191:** Added opt-in Kelly Criterion bankroll sizing with sweep integration.
  - **#192:** Added the [Stage 1 Split A dashboard](tournament/stage-1/dashboard/stage-1-dashboard.html) with per-config max drawdown and ROMAD, and indexed it in [docs/README.md](docs/README.md). The page rebuilds from [drawdown.py](tournament/stage-1/dashboard/drawdown.py) and [build_data.py](tournament/stage-1/dashboard/build_data.py). Its `data.json` and `drawdown.json` are derived and git-ignored, so the embedded `index.html` is the permanent record.
- **[Verified Fact] Merges #193–#195 after the `ff94895` verification point.** Titles read from GitHub. Documentation only, so no engine behaviour changed:
  - **#193:** Moved this verification point to `ff94895` and recorded merges #187–#192.
  - **#194:** Linked the Stage 1 Split A dashboard from [docs/sweep-results-investigation.md](docs/sweep-results-investigation.md), and named the `Δ/w`, `ROI−Base` and `Tail pp` columns as the baseline comparison.
  - **#195:** Added [tournament/stage-1/dashboard/README.md](tournament/stage-1/dashboard/README.md) with the rebuild commands, the `41`-sweep and `412`-row counts, and the reason `data.json` and `drawdown.json` stay git-ignored.
- **[Verified Fact] PR #207 (`24c97c3`, merged `2026-12-08`) & PR #208 (`71117b5`, merged `2026-12-09`):** PR #207 added `S1-42-kelly-ep07-toxic-grid` and rebuilt the [Stage 1 Split A dashboard](tournament/stage-1/dashboard/stage-1-dashboard.html) (`42` sweeps). PR #208 removed `-SampleSplit holdback` in favor of `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt` (`553w` exact complement, `0` Stage 1 overlap) and documented [stage2-plan.md](tournament/stage-2/plan.md). Subsequently `S1-43-kelly-ep07-hardcap-100` ran on Set 7 (`300w`), bringing the Stage 1 Split A dashboard to `43` sweeps (`S1-01..S1-43`) and `425` configuration rows (`0` unmatched). Earlier PR #200 removed the forward-campaign origin filter from `data/pristine/`, exposing all `903` pristine windows to `-AllCaptures`.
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
  - **#127:** Recorded the `404`-window forward verdict.
  - **#128–#129:** Added the auditable `404`-window verdict bundle and its generator.
  - **#130–#132:** Gated replay input per 300 s window, aligned the gate output, and showed live gate progress.
  - **#135:** Built the `data/raw -> verified -> clean -> approved -> pristine` pipeline, fail-closed `data_guard.py`, `data_inventory.py`, `data_record_raw.py`, `data_verify_raw.py`, `data_export_pristine.py`, and migrated default replay/sweep consumers to `data/pristine/`.
  - **#136:** Added `scripts/data_theme.py` and themed 4-stage / in-stage streaming progress with `--color auto|always|never` and explicit exclusion reporting across the Python data pipeline.
  - **#137:** Documented the permanent raw-to-pristine collection commands.
  - **#138:** Added merge provenance, per-window merge and markout splits, and complete-only sweep gating.
  - **#139:** Added replay-only dust flat tolerance and leg-1 notional cap flags, the dust and leg-1 cap ablation runner, and its Stage 1 `NO_GO` report.
  - **#140:** Pre-registered the constant-notional leg-1 sizing experiment.
  - **#141:** Wired the `stage1-notional-cap` arms into the ablation runner.
  - **#142:** Closed out the leg-1 cap ablation pipeline residue and excluded local scratch paths.
  - **#156:** Enforced best and worst table highlights and zero-aligned axes in the forward deep-dive report.
  - **#157:** Removed the NEX Amoy sandbox code, docs, and references. Tier 2 live paper plus `exec --mode dry-run` is now the only pre-live verification path.
  - **#158:** Pre-registered the Track 1 frozen `mep_045` OOS run, recorded the `115w` `INTERIM_WATCH` checkpoint, then closed `mep_045` as `NO_GO` and aligned the Tier 2 gate with #157.
  - **#159:** Recorded the `769w` latency stress and pre-registered the `Dec 07+` untouched OOS validation.
  - **#160:** Synced the strategy verification spec with `main` and made markout a diagnostic instead of an `MO1s > 0` reject.
- **[Verified Fact]** Core phases 0–5 and historical data tooling are implemented. See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) and [docs/README.md](docs/README.md).

### Current operational worktrees

| Checkout | Branch | Verified commit | Snapshot |
| :--- | :--- | :--- | :--- |
| Primary checkout | `main` | `5b75912` | Snapshot `2026-12-06T22:03Z`: clean, no untracked files, `2` documentation commits behind `origin/main` |
| Forward-testing checkout | `forward-campaign/fwd-20261128-cand-b-v1` | `d8fb14b` | Campaign files audited read-only |

## 3. Strategy and Evaluation

### Provisional baseline and frozen candidate

Arm parentage and every alias are in [docs/arm-lineage.md](docs/arm-lineage.md).

**[Verified Fact]** [DEFAULTS.json](DEFAULTS.json) defines Config #6 as the provisional research baseline, not a production-validated strategy. On the development corpus it showed pair-merge gains offset by directional settlement losses and remains below the 400-window survival threshold. See [sweep-results-investigation.md](docs/sweep-results-investigation.md) and [merge-edge-retention-feasibility.md](docs/merge-edge-retention-feasibility.md). To rescore a finished `9`-config sweep against this baseline, follow [boundary-sweep-rerun-runbook.md](docs/boundary-sweep-rerun-runbook.md).
**[Observation — scored `2026-12-06`] Boundary sweep rerun on the `769`-window pool.** Run directory `logs/sweeps/06-12_21-49-46Z_9runs_769caps-769w`, scored with [scripts/score_sweep.py](scripts/score_sweep.py) into `score.json` beside it. The grid matches the published run. The pool shares `0` windows with the `226`-window baseline. Scores normalise inside the run, so read rank and gaps, not absolute values.

| Config | Rk | A | B | C | D | Weighted | Net0 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.60/105` | 1 | 100.0 | 26.0 | 97.4 | 63.3 | 69.8 | `+$93.70` |
| `0.65/105` | 2 | 81.6 | 71.4 | 35.9 | 71.0 | 65.0 | `+$91.99` |
| `0.70/105` | 3 | 49.9 | 81.7 | 25.9 | 54.4 | 54.3 | `+$84.23` |
| `0.70/120` | 4 | 33.4 | 93.1 | 11.1 | 70.7 | 53.2 | `+$83.26` |
| `0.65/120` | 5 | 48.0 | 76.9 | 18.9 | 60.3 | 51.9 | `+$86.63` |
| `0.65/90` | 6 | 32.6 | 74.5 | 37.0 | 39.2 | 47.6 | `+$69.98` |
| `0.60/120` | 7 | 53.4 | 26.8 | 60.4 | 47.2 | 45.9 | `+$84.92` |
| `0.60/90` | 8 | 22.3 | 46.7 | 78.0 | 20.5 | 43.2 | `+$63.31` |
| `0.70/90` | 9 | 6.6 | 84.2 | 24.2 | 25.6 | 38.1 | `+$64.69` |

Readings in runbook order:

1. **Rank order moved.** The `105` cutoff takes the top three. The published top three were all `120`.
2. **Winner changed.** `0.65/120` fell to `Rk 5` at `51.9`. It does not win the wider sample.
3. **Weighted margin.** `0.65/120` minus `0.60/120` is `+5.95`. Both sit below `Rk 4`, so this margin compares two mid-table configs.
4. **Dimension B keeps its direction.** `0.65/120` `76.9` beats `0.65/105` `71.4`, and `0.60/120` drops to `26.8`. Out-of-sample net favours the wider cutoff.
5. **Dimension D and A favour `105`.** `0.65/105` leads `0.65/120` by `10.7` on D and `33.6` on A. It earns `+$5.36` more with `$811` less deployed capital.
6. **Dimension A within `120`.** `0.60/120` still leads `0.65/120` on A, `53.4` against `48.0`, as in the published run.
7. **Sample power.** `769` windows, `0` configs `UNDERPOWERED`. Fills are `1,931` at `0.65/105`, `2,217` at `0.65/120`, and `2,004` at `0.60/120`, all above the `400` bar.

**[Correction — `2026-12-06`] Scorer tie band.** The first pass ranked `0.60/105` second at `63.8`. Its dimension B read `6.0` because min-max split a retention range of `149` to `150`: the `150` cap pinned eight configs to the maximum and left this one a point below. A spread that small carries no signal, so [scripts/score_sweep.py](scripts/score_sweep.py) now ties every config inside a `2`% band (`TIE_BAND_PCT`). Only `retain_capped` falls inside it. `0.60/105` moves to `Rk 1` at `69.8` and `0.65/105` to `Rk 2` at `65.0`. Every other row is unchanged. The top two swap on a corrected reading, not on new data.

**[Decision — escalate, no default change]** The entry-cutoff preference inverted at every price, so this is a strategy decision, not scorer noise. [DEFAULTS.json](DEFAULTS.json) is unchanged. `0` of `9` configs pass the survival gates, and every one still fails G4 max drawdown. The owner decides the cutoff question before any promotion. Two limits bound the reading. The pool spans `9` UTC day-clusters, so it is regime evidence, not a `Dec 07+` out-of-sample test. A focused `3`-config run at cutoff `105` (`logs/sweeps/06-12_22-48-16Z_3runs_769caps-769w`) ranks `0.60/105` above `0.55/105` and `0.50/105`. It answers a different grid question and stays outside this score.


**[Verified Fact]** The frozen candidate `cand_b_admit_cancel` adds a replay-only flat first-leg gate: spread at least `30,000` micro-USDC, trailing 5-second signed Polymarket Sell-minus-Buy flow above zero, and flat inventory. When active, it blocks new first-leg quotes and cancels resting first-leg quotes. Defaults and calibration are unchanged.

**[Verified Fact]** Paired evaluation runs Baseline Config #6 twice for deterministic comparison and the candidate once on the same raw capture. It verifies manifests, accounting, and replay repeatability.

### Stage boundaries

| Stage | Current status |
| :--- | :--- |
| Development | 21 captures and 241 windows are burned for OOS selection. |
| Candidate Selection | `cand_b_admit_cancel` is frozen for forward evaluation. |
| Holdout | #22 and #24–#26 remain sealed. The tracked unlock manifest and inspection ledger are still absent from `main`. Do not inspect or replay these files. |
| Forward Testing | **[Closed — 2026-12-08]** Campaign `fwd-20261128-cand_b_v1` is closed and will not be extended (§5 decision). Its `512`-window verdict stays `UNDETERMINED`; see §4. |
| Live Trading | Unavailable; mainnet `canary-live` is hard-gated off in [exec_cmd.rs](crates/cli/src/exec_cmd.rs). |

**[Verified Fact] Profitability status:** No forward-testing profitability conclusion has been established.

### Replay Experiment Closeout: Profitable-Cross Leg-2 Hedge (Issue #148 — `NO_GO`)

**[Verified Fact — 2026-12-05]** Evaluated `--exp-leg2-profit-cross-min-edge-micro` in both modes (`on-crosses-book` and `always`, `2c` and `4c`), plus `on-crosses-book` `2c` time-gated via `--exp-leg2-profit-cross-max-tau-secs` at `60s`, `90s`, `120s`, across all `654 / 654` complete pristine windows (`data/pristine/`, settled via `REPLAY_EOF_SETTLE_TOLERANCE_MS = 2_250`, default `40 ms` wire + `50 ms` taker delay, zero Holdout usage, `DEFAULTS.json` unchanged). `mep045` base flags: `--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel --max-entry-price 0.45`. `ctrl` arms run Config #6 without those flags. The pristine pool includes forward-campaign windows, so these results are in-sample diagnostics, not forward evidence.

| Arm | Net PnL | Delta vs Base | `t-stat` | Max DD | PF | Fees | `px` Fill/Att | Stranded (`sh`) | Outcome vs Base |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `mep045_base` (off) | **`+$91.33`** | — | **`3.08`** | **`$20.33`** | **`2.19`** | `$0.00` | `0 / 0` | `132.98` | Baseline |
| `mep045_cb2_tau60` (`<= 60s`) | `+$90.04` | `-$1.28` | `3.05` | `$20.33` | `2.17` | `$0.19` | `1 / 1` | `132.98` | `1` maker win degraded, `0` losses improved |
| `mep045_cb2_tau90` (`<= 90s`) | `+$86.98` | `-$4.35` | `2.97` | `$20.33` | `2.13` | `$0.37` | `3 / 3` | `132.98` | `2` maker wins degraded, `0` losses improved |
| `mep045_cb2_tau120` (`<= 120s`) | `+$76.29` | `-$15.03` | `2.74` | `$21.89` | `2.00` | `$1.44` | `13 / 14` | `132.98` | `6` maker wins degraded (`-$16.94`), `1` loss improved (`+$0.19`) |
| Ungated `mep045_cb_2c` | `+$15.94` | `-$75.39` | `1.03` | `$19.87` | `1.29` | `$16.03` | `122 / 133` | `88.86` | `53` maker wins degraded (`-$119.90`) |
| Ungated `mep045_cb_4c` | `+$29.02` | `-$62.31` | `1.64` | `$16.69` | `1.47` | `$13.10` | `102 / 110` | `104.46` | `44` maker wins degraded |
| Ungated `mep045_all_2c` | `+$15.94` | `-$75.39` | `1.03` | `$19.87` | `1.29` | `$16.03` | `122 / 133` | `88.86` | `53` maker wins degraded (identical to `cb_2c`) |
| Ungated `mep045_all_4c` | `+$29.02` | `-$62.31` | `1.64` | `$16.69` | `1.47` | `$13.10` | `102 / 110` | `104.46` | `44` maker wins degraded (identical to `cb_4c`) |
| `ctrl_base` (off) | `+$80.70` | — | `2.11` | `$27.03` | `1.55` | `$0.00` | `0 / 0` | `203.22` | Control baseline |
| Ungated `ctrl_cb_2c` | `+$12.24` | `-$68.46` vs ctrl | `0.48` | `$32.52` | `1.11` | `$28.13` | `199 / 221` | `153.63` | `85` maker wins degraded |
| Ungated `ctrl_all_2c` | `+$10.06` | `-$70.64` vs ctrl | `0.39` | `$33.94` | `1.09` | `$28.14` | `200 / 221` | `153.63` | `85` maker wins degraded |

**[Decision — 2026-12-05]:** Closed as **`NO_GO`** for default promotion. Every tested arm (both modes, both edge floors, both bases, and every `tau` gate) degrades net PnL versus its own baseline. Profitable-cross interrupts mean-reverting passive `0%`-fee maker merges, while `6` of `7` stranded losses (`-$21.80`) enter immediately underwater (`0` ticks `<= $1.00` after Leg-1 fill). Replay-only `--exp-leg2-profit-cross-*` flags and the permanent `2,250 ms` EOF replay settlement fix remain available (PR #150); `DEFAULTS.json` is untouched.

### Replay Experiment Closeout: Pre-Fill USD Adverse Flow Entry Gate (`NO_GO`)

**[Verified Fact — 2026-12-05]** Evaluated `--exp-entry-toxic-usd-flow-micro` at `100_000_000` (`$100`) and `150_000_000` (`$150`) layered atop `mep045_base` (`--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel --max-entry-price 0.45`, default `40 ms` wire delay, conservative queue decay, zero Holdout usage, `DEFAULTS.json` unchanged) across `Dev-21` (`241` total / `239` complete windows) and `data/pristine/` (`654 / 654` complete windows split by UTC date cohort).

| Cohort (`Windows`) | Arm | Net PnL | Delta vs Base | `t-stat` | Max DD | Maker Merge Gain | Merge Retention | `STR >= 5sh` Losses | Gate Activations |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Dev-21` (`241w`) | `mep045_base` | `+$31.06` | — | `2.36` | `$5.61` | `$38.07` | Baseline | `1` (`-$5.21`) | `36,874` |
| `Dev-21` (`241w`) | `mep045_usd100` | `+$24.45` | `-$6.61` | `1.94` | `$5.61` | `$30.32` | `79.6%` | `1` (`-$5.21`) | `300,628` |
| `Dev-21` (`241w`) | `mep045_usd150` | `+$28.63` | `-$2.43` | `2.18` | `$5.61` | `$34.77` | `91.3%` | `1` (`-$5.21`) | `236,651` |
| `Nov 28–30` (`277w`) | `mep045_base` | `+$49.81` | — | `3.10` | `$7.58` | `$54.44` | Baseline | `2` (`-$4.55`) | — |
| `Nov 28–30` (`277w`) | `mep045_usd100` | `+$47.10` | `-$2.70` | `3.05` | `$6.20` | `$46.74` | `85.9%` | `1` (`-$3.15`) | — |
| `Nov 28–30` (`277w`) | `mep045_usd150` | `+$48.35` | `-$1.45` | `3.11` | `$5.76` | `$48.00` | `88.2%` | `1` (`-$3.15`) | — |
| `Dec 01–02` (`236w`) | `mep045_base` | `+$5.59` | — | `0.26` | `$20.33` | `$41.68` | Baseline | `8` (`-$34.18`) | — |
| `Dec 01–02` (`236w`) | `mep045_usd100` | `+$18.68` | `+$13.09` | `0.97` | `$13.25` | `$39.03` | `93.6%` | `5` (`-$21.42`) | — |
| `Dec 01–02` (`236w`) | `mep045_usd150` | `+$17.41` | `+$11.82` | `0.88` | `$15.26` | `$39.57` | `94.9%` | `5` (`-$21.42`) | — |
| `Dec 03–05` (`141w`) | `mep045_base` | `+$35.94` | — | `2.74` | `$1.89` | `$35.53` | Baseline | `0` (`$0.00`) | — |
| `Dec 03–05` (`141w`) | `mep045_usd100` | `+$36.27` | `+$0.33` | `2.90` | `$0.82` | `$34.63` | `97.5%` | `0` (`$0.00`) | — |
| `Dec 03–05` (`141w`) | `mep045_usd150` | `+$39.67` | `+$3.73` | `3.02` | `$1.30` | `$38.03` | `107.0%` | `0` (`$0.00`) | — |
| `All Pristine` (`654w`) | `mep045_base` | `+$91.33` | — | `3.08` | `$20.33` | `$131.65` | Baseline | `10` (`-$38.72`) | `162,309` |
| `All Pristine` (`654w`) | `mep045_usd100` | `+$102.05` | `+$10.72` | `3.68` | `$13.25` | `$120.40` | `91.5%` | `6` (`-$24.57`) | `912,069` |
| `All Pristine` (`654w`) | `mep045_usd150` | `+$105.43` | `+$14.10` | `3.71` | `$15.26` | `$125.60` | `95.4%` | `6` (`-$24.57`) | `734,734` |

**[Decision — 2026-12-05]:** Closed as **`NO_GO`** for default promotion. Both arms failed the pre-committed `Dev-21` Maker Pair-Merge Gain retention bar (`79.6%` and `91.3%` < `95%`, net `-$6.61` and `-$2.43`) and also degraded `Nov 28–30` (`-$2.70` / `85.9%` and `-$1.45` / `88.2%`). Headline `654w` gains (`+$10.72` / `+$14.10`) concentrated in `Dec 01–02` (`+$13.09` / `+$11.82`) and only bypassed `2 / 6` underwater `UW6` entries (`1796106900`, `1796005800`). Replay-only `--exp-entry-toxic-usd-flow-micro` remains available for reproducibility; `DEFAULTS.json` is untouched.

### Track 1 Candidate Status and Markout Decision

**[Observation — 2026-12-06] The label `Track 1` now has a definition.** [GLOSSARY.md](GLOSSARY.md) records it as the `cand_b_admit_cancel` entry-gate line tested at three Leg-1 caps (`$0.45`, `$0.60`, `$0.65`), with only `max_entry_price` varied. The `Dec 07+` promotion contract is its closing condition. No Track 2 or Track 3 exists. PR #169 wrote that definition.

**[Verified Fact] Surviving candidate:** `arm0_control` runs `--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel` at the `DEFAULTS.json` `max_entry_price = 0.65` with `QueueDecay = conservative`. `DEFAULTS.json` is unchanged.

**[Verified Fact — 2026-12-06] `769w` latency stress** (`20261206_lat-stress-769w`, `769` pristine windows across `9` UTC dates, `0` reconciliation diffs):

| Cell | Net PnL | Retention vs `40 ms` | Day 95% CI (`$/w`) | `MO1s` |
| :--- | ---: | ---: | :--- | ---: |
| `arm0_control` `40 ms` | `+$86.38` | `100.0%` | `[+$0.0220, +$0.1997]` | `-6.2 bps` |
| `arm0_control` `100 ms` | `+$64.77` | `75.0%` | `[-$0.0078, +$0.2052]` | `-4.2 bps` |
| `arm0_control` `250 ms` | `-$20.67` | `-23.9%` | `[-$0.1615, +$0.1319]` | `-24.6 bps` |
| `mep_060` `100 ms` (challenger) | `+$43.59` | `55.0%` | `[-$0.0361, +$0.1752]` | `+1.0 bps` |

**[Decision] Track 1 pivot:** `mep_045` (Leg-1 cap `$0.45`) closed `NO_GO`. It trailed `arm0_control` by `-$55.35` across `733` non-discovery windows in `3` of `3` periods (`Dev-21` `-$15.82`, `Dec 01–05` `-$24.12`, `Dec 05–06` `-$15.41`). The `$0.45` cap starved the `$0.46–$0.60` pair-merge engine while still taking stranded losses. See [mep045-track1-oos-prereg.md](docs/experiments/mep045-track1-oos-prereg.md) §5.

**[Decision — 2026-12-06] Markout is a diagnostic, not a reject.** The `MO1s > 0` rule does not predict net PnL. `arm0_control` read `-6.2 bps` and earned `+$86.38`. `mep_045` read `+8.0 bps` and lost `-$9.73` on `115w`. Inside one candidate the sign flips from `-78.6 bps` (`11w`) to `+55.4 bps` (`104w`). PR #160 removed the rule and added pre-registration Amendment 1. PR #168 dropped the markout slot from the filter ladder, so [strategy-verification-spec.md](docs/strategy-verification-spec.md) §5.1 reports markout as a diagnostic outside the five filters. No PnL, CI, tail, drawdown, latency, or sign-off requirement was removed.

**[Verified Fact] What the `769w` pool establishes:** `arm0_control` at `40 ms` earned `+$86.38` across `769` pristine windows on `9` UTC dates. The run used real recorded books, so the measurement is verified. The result supports a positive-expectancy claim for the `Nov 28 - Dec 06` regime (`2026-11-28..2026-12-06`). It supports no claim about a regime that has not traded yet.

**[Observation] The selection correction is small:** one choice was fitted on this pool. `max_entry_price` was compared at `$0.65`, `$0.60`, and `$0.45` on the same `654w`. `$0.65` beat `$0.60` by `$7.06` at `40 ms`, and the arms track each other on most windows. The correction therefore sits near the top-two gap.

**[Observation] Corrected mean:** estimated cost is `8-18%` of the mean, leaving about `+$0.09-$0.10` per window. This is an estimate, not a recorded measurement. The day-clustered lower bound stays above zero after it.

**[Verified Fact] Tail-gate margin is `$0.11`:** the pre-registered tail gate is worst single window `>= -$12.50`. `arm0_control` at `40 ms` reads `-$12.39` on `769w`, so it clears by `$0.11`. A single window below `-$12.50` fails the gate. Recorded as risk, with no threshold change. Superseded 2026-12-11: report-only at every stage (see the Stage 3 amendment below).

**[Verified Fact] Why `Dec 07+` gates promotion:** two conditions bind. The pool holds `9` day-clusters, and the UTC day is the independent unit. The `100 ms` day `95%` CI is `[-$0.0078, +$0.2052]`, which contains zero. More windows inside the same `9` days fix neither condition. New UTC dates do.

**[Verified Fact] Next gate:** the pre-Stage-1 `Dec 07+` OOS pre-registration was purged as void and superseded by the Stage 1 -> Stage 2 tournament on the `553` clean windows in `tournament/stage-2/inputs/stage1-unseen-553w.txt`. Five promotion gates still bind before live canary: expectancy and CI, `100 ms` latency survival (the retention ratio is retired, `2026-12-13`), tail and hygiene, live-readiness tier 2, and operator sign-off. Markout is reported only.

## 4. Forward-Testing Campaign Audit

**[Audit Snapshot — 2026-12-02T14:55Z]** The current campaign is `fwd-20261128-cand_b_v1`, in the separate worktree `forward-campaign/fwd-20261128-cand-b-v1` on branch `forward-campaign/fwd-20261128-cand-b-v1` (`d8fb14b`). The campaign identity records engine commit `7059363ae2a93f64cda376ee3a1dbbafd736e68a`, clean at capture, and frozen candidate settings.

- **Processes:** No active `poly-as.exe` or replay process.
- **Recordings:** `42` recordings hold `517` paired windows across `5` UTC dates. Two incomplete recordings (`28-11_18-30-52Z_1h19m28s_15w.incomplete` and `01-12_15-33-06Z_3m47s_1w.incomplete`) stay quarantined, have no paired verification, and contribute `0` windows.
- **Valid windows:** `512` usable windows of `517` paired across `5` UTC dates (`2026-11-28`, `2026-11-29`, `2026-11-30`, `2026-12-01`, `2026-12-02`).
- **Verified pairs:** `40` captures and `512` usable windows pass paired replay with `all_passed == true`. `analysis/windows_paired.json` holds `517` rows and was last rebuilt `2026-12-02T14:55Z`. No replay backlog.
- **Window gate:** `scripts/data_clean_gate.py` (evolved from `replay_clean_gate.py`) judged every window on feed health and timing edges. It dropped `4` windows and wrote `513` clean rows. The verdict run excludes `1` further incomplete window from `29-11_14-20-42Z`.
- **Progress counters:** `8` truncated captures dropped `13` windows. The campaign holds `0` duplicate captures, `0` overlapping slugs, `75` feed-health interruptions, and `2` data-quality failures.
- **Verdict status:** `UNDETERMINED` (`day-clustered interval is binding`). A fresh run of `scripts/exp_window_verdict.py` on the gate-cleaned table covers `512` usable windows. It reports `5` distinct UTC dates, `+$23.1574` total delta (`+$0.045229` per window), delta sd `$1.051386`, `$7.7427` notional per window, `+0.5842%` return per window, return sd `13.5791%`, window CI `[-0.5354%, +1.8062%]`, day CI `[-0.4763%, +1.1482%]`, and `708` windows for `+/-1%`. All six guardrails pass (`cand_tail_le_base` `[-12.3938, -12.3938]`, `failed_flattens` `0`, `flatten_attempts` `0`, `cand_stranded_le_base` `[266.33, 207.81]`, `cand_dust_ticks_le_base` `[16950, 14250]`, `fees_micro` `0`).
- **Remaining work:** The `400`-window Filter 4 floor and the `3`-date Amendment 5 floor are both satisfied. The sample is `12` windows above the `400`-to-`500` collection band and holds `5` of the `7` target UTC dates. The day-clustered interval still contains zero.

**[Verified Fact] Pre-registered verdict rule:** [forward-testing-400-window-decision-rule.md](docs/forward-testing-400-window-decision-rule.md) fixes the primary metric, the risk guardrails, the sample size, and the four verdict classes. [exp_window_verdict.py](scripts/exp_window_verdict.py) executes that rule and enforces the section 2 acceptance table from the `metadata/` and `reports/` directories. It rejects a capture whose integrity fails. It admits a partial capture, because the capture filter drops a broken window alone without reading fills or PnL (Amendment 4). [exp_build_dataset.py](scripts/exp_build_dataset.py) rebuilds `windows_paired.json` and `fills.json` from the paired reports.

**[Observation — 2026-12-02]** The per-window delta is concentrated in a few windows. The total survives removal of the two largest and turns negative when five are removed. [forward-delta-attribution.md](docs/forward-delta-attribution.md) records the recomputation on `512` usable windows: total `+$23.1574`, `+$20.0665` with the two largest windows removed, and `-$1.7201` with the five largest removed.

The campaign report and paired verification manifests remain in the forward worktree under `logs/forward-testing/fwd-20261128-cand_b_v1/`. These are local operational artifacts and are not committed.

**[Decision — 2026-12-01]** The owner lowered the UTC-date floor for the verdict from `10` to `3`. `MIN_WINDOWS = 400` and every verdict threshold stay unchanged. PR #116 records this as Amendment 5 in [forward-testing-400-window-decision-rule.md](docs/forward-testing-400-window-decision-rule.md). Amendment 5 follows the then-current `UNDETERMINED` reading. It is a disclosed exception to section 5.2, not a pre-registered rule. The campaign satisfies the date gate at 5 dates. The window gate is satisfied on the current read, at 512 usable windows.

**[Refresh procedure]** Every forward-audit refresh follows these four steps.
1. Run `scripts/exp_window_verdict.py` fresh. Do not copy a figure from this file.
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
| `fwd-20261128-cand_b_v1` | Closed forward test (`UNDETERMINED`, verdict read `2026-12-02` on `512w`) | Replay and parameter work permitted. |
| `track1-dec07-oos` | Void pre-registered OOS, never executed (`95w`, `94` replayed by Stage 1; pre-registration purged) | Replay and parameter work permitted. Treat as ordinary development data. |

**[Audit Snapshot]** No sealed Holdout files were opened, hashed, or replayed for this update. Formal Holdout manifest and inspection-ledger artifacts remain a prerequisite to any unlock. Sealed Holdout captures (`#22`, `#24–#26`) are isolated in `data/holdout-sealed/`. All `988` gate-verified 300s windows live flat in `data/pristine/` (`manifest.json`), verified by `scripts/data_guard.py --verify-pristine`. They span `14` UTC dates, `2026-11-28` to `2026-12-11`. Origins: `513` `forward-campaign-fwd-20261128-cand_b_v1`, `144` `live-record-raw`, `115` `fwd-cand-b-060-20261206`, `95` `track1-dec07-oos`, `65` `stage6-20261210`, `46` `live-workload-20261203`, and `10` `salvage-inprogress-20261205`. Sealed Holdout holds a further `60` windows (`2026-11-26`).

**[Verified Fact — 2026-12-09]** `data/pristine/` carries no origin filter. All `903` windows are discoverable by `-AllCaptures` and replayable by `-InputPath`. Stage 1 did not replay one fixed set. Its `43` sweeps ran over `7` distinct window sets: `285w` (`S1-01..02`), `295w` (`S1-03..07`), and five shifting `300w` sets (`S1-08..43`, with `S1-42` and `S1-43` reusing `S1-41`'s exact `300w` Set 7) as new `Dec 07–08` windows entered `data/pristine/`. Their union is `350` unique windows over `5` UTC dates. `553` pristine windows were not replayed by Stage 1, over `7` UTC dates. Of those, `513` belong to `forward-campaign-fwd-20261128-cand_b_v1` and were used by a campaign that is now closed (see the clean-pool decision below). Only `40` windows (`16` on `2026-12-07`, `24` on `2026-12-08`) sit outside both Stage 1 and the `654w` corpus. The earlier `300` / `603` / `11` figures in this file described only the `S1-41` set. They were wrong for Stage 1 as a whole.

**[Decision — 2026-12-08] Abandoned campaigns do not consume clean windows.** The `forward-campaign-*` line, the `654w` ablations, and the `769w` sweeps are closed. They will not be extended. Their window usage does not constrain Stage 2. Stage 2 starts from the Stage 1 record only: `43` sweeps and `425` configurations. The clean pool is `data/pristine/` minus the `350` windows Stage 1 replayed: `553` windows over `7` UTC dates, listed one per line in `tournament/stage-2/inputs/stage1-unseen-553w.txt`. Condition: this holds while no Stage 2 arm inherits a parameter that an abandoned campaign tuned on those windows. If an arm carries one, report it.

**[Decision — 2026-12-09] Stage 2 holdback pool definition and zero-overlap proof.** Stage 2 uses all `553` pristine windows listed in [stage1-unseen-553w.txt](tournament/stage-2/inputs/stage1-unseen-553w.txt) (`data/pristine/<date>_<slug>_1w.jsonl`, spanning `7` UTC dates: `2026-11-28` `117w`, `2026-11-29` `70w`, `2026-11-30` `90w`, `2026-12-01` `147w`, `2026-12-02` `89w`, `2026-12-07` `16w`, `2026-12-08` `24w`), passed via `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt` in [sweep-params.ps1](scripts/sweep-params.ps1) with `-QueueDecay conservative` and `-DeferOrderGates` omitted. `-SampleSplit holdback` was **removed** (now fails closed): after PR #200 dropped the origin filter from `data/pristine/`, `-AllCaptures` loads all `903` files across `11` UTC dates, so the old `holdback` split selected `603` files of which **`233` (`38.64%`) overlapped the `350`-window Stage 1 union**. By direct measurement against all `43` Stage 1 `sweep-manifest.json` files (`S1-01..S1-43`, `7` distinct sets), [stage1-unseen-553w.txt](tournament/stage-2/inputs/stage1-unseen-553w.txt) has `0` overlapping windows (`Manifests = 43`, `Pristine = 903`, `Stage1Union = 350`, `Stage2Pool = 553`, `MissingFromPristine = 0`, `Overlap = 0`, `ExactComplement = True`). **Regime-awareness & split notes:** `513 / 553` (`92.8%`) of Stage 2 windows (`Nov 28–Dec 02`) were previously inspected in closed campaigns, so true virgin OOS proof exists only in Stage 6. The `553` windows are not sub-split with Stage 6: a day-disjoint split cannot give both Stage 2 and Stage 6 `>= 300` windows (`Nov 28–30` = `277w`, `Dec 01–08` = `276w`), a within-day stratified split breaks UTC-day independence, and `553 >= 400` clears `verification filter 4` on its own. Stage 6 Clean OOS will therefore require `>= 300` virgin pristine windows across `>= 3` UTC dates (a virgin window has not been seen, replayed, or used for selection by any configuration, stage, or sweep, regardless of capture date relative to the Stage 5 freeze; **[Amendment — 2026-12-13, operator directive]** virginity replaces the earlier capture-after-freeze condition, and the operator confirmed on `2026-12-13` that no run has used the Dec `09–13` pristine windows yet). Stage 2 evaluates two parallel tracks — **Track A** (Canary-compatible Non-Kelly `<= $25–$50` for Stage 8a) and **Track B** (Scaled Kelly `$250–$1000` for Stage 8b after 8a passes). See [tournament/tournament-hub.html](tournament/tournament-hub.html) (Unified Tournament Hub), [tournament/stage-2/plan.md](tournament/stage-2/plan.md) for the Stage 2 execution contract, promoted roster (`49` runs across `S2-01..S2-05`), and broad Stages `0–8a/8b` roadmap.

**[Verified Fact — 2026-12-09] Stage 1 `S1-43-kelly-ep07-hardcap-100` on `S1-41`'s exact `300w` Set 7 (`0` Stage 2 overlap).** Tested `KellyHardCap=$100` on `MaxEntryProb=0.7, Bankroll=large ($1000), Kelly c=0.25, AdmitCancelOrders=false` across `ToxicEntrySpreads` (`off`, `$0.02`, `$0.03`, `$0.04`) (`4` configs, `QueueDecay=conservative`, `G1–G4=DEFERRED`). All `4` configs cleared Stage 1 promotion cleanly (`+$112.63..+$146.20` vs `+$62.21` `DEFAULTS`): `#2/4` (`$0.02`) earned `+$146.20` (`+9.60%` ROI, `6%/19%` drag/tail, `MaxDD $15.80`, `ROMAD 9.25`, `ExTop5 +$64.08`, `5/5` UTC days, `DayCI95_Lo +$0.1011`), `#4/4` (`$0.04`) `+$134.24` (`9%/23%`), `#3/4` (`$0.03`) `+$121.35` (`9%/24%`), and `#1/4` (`off`) `+$112.63` (`10%/26%`). `S1-43` earned promotion as `S2-02a-kelly-ep07-cap100` (`4` runs in `Tier A`), replacing the earlier `2`-run `[Diagnostic]` entry.

**[Verified Fact — 2026-12-09] Stage 1 `S1-42-kelly-ep07-toxic-grid` on `S1-41`'s exact `300w` Set 7 (`0` forward-campaign windows, `0` Stage 2 overlap).** Tested the full symmetric `ToxicEntrySpreads` (`off`, `$0.02`, `$0.03`, `$0.04`, `$0.05`) × `AdmitCancelOrders` (`false`, `true`) grid on `Entry Prob=0.7, Bankroll=large ($1000), Kelly c=0.25` (`9` configs, `QueueDecay=conservative`, `G1–G4=DEFERRED`, `target/sweep-build/release/poly-as.exe`). Exact parity held against `S1-41`: `#1/9` (`off`, `false`) matched `S1-41 #5/16` (`+$216.13`, `+12.32%`, `11%/22%` drag/tail, `MaxDD $23.54`, `ROMAD 9.18`), and `#4/9` (`$0.03`, `false`) matched `S1-41 #7/16` (`+$229.63`, `+12.67%`, `9%/19%`, `MaxDD $20.77`, `ROMAD 11.06`). Across the full grid, `Admit Cxl=false` beat `Admit Cxl=true` at all four active spreads (`$0.02–$0.05`; `off` collapses `Admit Cxl`), and two untested neighbors outperformed `$0.03`: `#2/9` (`$0.02`, `false`) earned `+$247.30` (`+13.47%`, `9%/19%`, `MaxDD $24.40`, `ROMAD 10.14`) and `#6/9` (`$0.04`, `false`) earned `+$244.55` (`+13.08%`, `10%/20%`, `MaxDD $24.47`, `ROMAD 9.99`); `#8/9` (`$0.05`, `false`) earned `+$190.96` (`+10.68%`), while `Admit Cxl=true` dropped to `+$78.56` (`$0.02`), `+$88.63` (`$0.03`), `+$177.14` (`$0.04`), and `+$175.60` (`$0.05`). **Provenance note:** `Toxic Spr=$0.03` was originally tuned on `Dev-21` (`241w`, `cand_b_admit_cancel`), never tuned on `fwd-20261128-cand_b_v1` (which only evaluated frozen `cand_b_admit_cancel` on `512/513` forward windows), and `S1-42` shows on Set 7 alone (`0` forward windows) that `Admit Cxl=false` with `$0.02–$0.04` forms the true Stage 1 plateau while `Admit Cxl=true` hurts.

**[Verified Fact — 2026-12-10, pre-amendment]** Stage 2 holdback validation is complete under the original gates, and it promotes nothing. The retention and first-failed-gate counts below come from that run, before the §3.3 gate amendment (`G3` chronological tail per window, `G4` gated on `G1`, `G5` report-only). All `18` blocks (`49` promoted configurations: `21` Tier A + `28` Tier B) replayed the `553` windows in [stage1-unseen-553w.txt](tournament/stage-2/inputs/stage1-unseen-553w.txt) with `-QueueDecay conservative` and live `G1–G6`. Result: `0 / 49` approved at `0%` and `3%` rebate; `45 / 49` hold a positive Net and `31 / 49` a positive out-of-sample Net. The first failed gate splits `G2` out-of-sample Net `17`, `G4` max drawdown `17`, `G5` drag/tail `6`, `G3` retention `5`, and `G1` in-sample Net `4`. Best configuration is `S2-01b` `#2/5` (toxic spread `$0.02`) at `+$291.62`; it fails `G3` (retention `19%`). The `44%` drag / `82%` tail values belong to `S2-01b` `#3/5` (`+$69.49`). No Stage 2 configuration advances to Stage 3 under the pre-amendment gates. Results page: [tournament/stage-2/dashboard/stage-2-dashboard.html](tournament/stage-2/dashboard/stage-2-dashboard.html), rebuilt by [build_dashboard.py](tournament/stage-2/dashboard/build_dashboard.py) from each block's `summary.txt`.

**[Verified Fact — 2026-12-10, gatefix rerun]** The `18` blocks reran into `logs/sweeps/stage2-gatefix/` under the §3.3 amendment (PR #219: `G3` chronological tail per window, `G4` peak-to-trough gated on `G1`, `G5` report-only; no threshold changed). Net and Win match the pre-amendment runs. (`G3 C/R` reads chronological-tail retention per window / random-split median retention. Summaries from this rerun print the old label `Retain C/R`. The `SPLIT DIAGNOSTICS` label and `split_method` field from PR #220 landed after this rerun started, so the gatefix summaries and run records do not carry them.) Result: `5 / 49` approved at `0%` and `5 / 49` at `3%` rebate — `S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`, all Kelly. `43 / 49` hold a positive out-of-sample Net (random median). First failed gate @0%: `G3` 18, `G4` 17, `APPROVED` 5, `G2` 3, `G1` 3, `NEEDS-OOS` 2, `G6` 1. The §3.3 option (a) prediction of `10` approvals (range `7–13`) is not met. The count matches the option (b) prediction (`5`, range `3–7`). `G6` did not become the binding gate, and `3%` rebate added no promotion. The `5` qualifiers advance to Stage 3 only. Source: `python scripts/stage2-gate-report.py` on `logs/sweeps/stage2-gatefix/` summaries.

**[Verified Fact — 2026-12-11] Stage 3 read is complete, and one Track B finalist is named.** All `7` blocks ran into `logs/sweeps/stage-3/` with `903` windows each and `26` rows (`10,409 s` of block time). Input integrity holds: the pinned pool `SHA-256` and the plan `SHA-256` match the pre-run record, the binary `72135CC8…590A` did not change, each block carries the same config stems as its Stage 2 gatefix block (`26` rows in total, `4/5/4/6/2/4/1` per block), and `scripts/stage3-tailcheck.py` matched the summed `window_end` Net in `26 / 26` rows (`rows=26 sum_ok=26 void=0`, `0` incomplete windows). The read sheet reports `15 / 26` approved. The tail bound removes `11` of the `15`: every `S2-01b` and `S2-01a` Kelly row loses `-$39.15` to `-$55.79` in its worst window, past the `-3.5%` bound (`-$35.00` at `$1000`). The top Net row `S2-01b` `#2/5` (`+$572.09`) fails the tail. Four `S2-02a` rows survive, all inside `-$19.83`. **Track B finalist: `S2-02a` `#2/4`** (Kelly EP `0.7`, bankroll `$1000`, `c = 0.25`, toxic spread `$0.02`), Net `0%` `+$257.83` (`4.04%` ROI), MaxDD `6%`, worst window `-$19.83`. **Track A finalist: none.** `S2-04a` `#1/2` reads MaxDD `33%` and `#2/2` `38%`, both past `G4`. No gate was relaxed and no reserve was promoted. Record: [tournament/stage-3/ledger/results.md](tournament/stage-3/ledger/results.md). The pool supplies `0` new out-of-sample windows, so this confirms chronological robustness, not forward profitability.

**[Amendment — 2026-12-11, operator directive, retroactive]** The worst-window tail bound is removed as a disqualifier at every stage (verification spec §5.1, Stage 2 plan §2.3, Stage 3 PLAN §6.3, roadmap, Stage 6 gate), and the one-finalist-per-track cap is removed. Corrected Stage 3 pool: all `15` approved rows advance to Stage 4, `11` with a `TAIL-REVIEW` flag, `0` Track A (`G4`). Single-candidate freeze applies only before Stage 6. Original read retained in [tournament/stage-3/ledger/results.md](tournament/stage-3/ledger/results.md) §7.

**[Decision — 2026-12-11] Stage 3 roster splits into two labelled groups.** Group 1 holds the `5` gate qualifiers (`S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`). Group 2 holds `5` owner-directed metric leaders from the same gatefix run: `S2-01b` `#2/5` (Net `0%` `+$291.62`, ROI `4.11%`), `S2-04d` `#4/4` (Net `3%` `+$299.19`), `S2-05d` `#1/1` (Retention `1,254%`), `S2-02b` `#1/6` (Retain R `204%`), `S2-04a` `#1/2` (Tail gate, worst window `-$6.24` against `-$7.21` for `#2/2`). Every Group 2 row fails a gate, so the set is a disclosed exception to the no-`FAIL`-to-Stage-3 rule and does not replace Group 1. Labels appear on the [Stage 2 dashboard](tournament/stage-2/dashboard/stage-2-dashboard.html) as `G1`/`G2` badges with a group filter. Record: [plan.md](tournament/stage-2/plan.md) §3.4. Stage 3 has since run and closed.

**[Verified Fact — 2026-12-11] All three stage dashboards carry the same three stage-level KPI cards.** The cards are configurations measured, configurations that passed the stage, and the pass rate. Stage 1 reads `425` measured, `49` promoted (`21` Tier A + `28` Tier B), `11.5%`. Stage 2 reads `49`, `5` gate approvals, `10` advanced (`5` gates + `5` owner-selected metric leaders, `20.4%`). Stage 3 reads `26`, `15`, `15` (`57.7%`). The old six-card row mixed per-row statistics (`175` rows above the Δ bar) with stage counts (`49` promoted), so the two numbers looked contradictory. The `175` vs `49` funnel card and the flat-parameter card were removed from Stage 1 section `03` on operator request. Superseded for the results table on `2026-12-12` (see the results-table entry below).

**[Verified Fact — 2026-12-11] The committed Stage 1 page had no drawdown data.** `D.meta.has_romad` was `false` because `drawdown.json` was absent at build time. Every `MaxDD` and `ROMAD` value therefore read empty, and the `ROMAD` toggle drew an empty chart. The page now hides both columns and the second toggle mode shows the sweep's median `Δ/w`. A rebuild that runs `drawdown.py` before `build_data.py` restores `ROMAD`.

**[Verified Fact — 2026-12-12] Every stage dashboard lists the promoted configurations as rows in section `03`.** The table row count equals the count in the KPI card and in the section heading. Stage 1 lists all `80` rows that clear its filter, from `22` of `43` sweeps, and its second KPI card now reads `80` of `425` (`18.8%`) with `22` sweeps and `49` runs to Stage 2 in the sub-label. The old five-row winners card is gone. Stage 2 keeps its `10` rows (`5` gate approvals plus `5` metric leaders) and now prints the parameters that differ from `DEFAULTS`. Stage 3 lists all `15` approved rows in place of the `10`-row named roster. All three tables keep one column order: identity (stage unit, configuration id, changed parameters), performance (`Net`, `ROI`, `Win`, `MaxDD`, `ROMAD`, `Drag / Tail`), stage gates, then the verdict and the reason in the last column. The header row, the two identity columns and the frozen `DEFAULTS` row stay in place on scroll. The class is `.res-wrap` in [tournament/dashboard.css](tournament/dashboard.css). The Stage 1 `DEFAULTS` row is the median of the `22` sweep baselines, because each sweep measures against its own baseline. Every value is computed in the page from the embedded payload, so no `data.json` rebuild was needed.

**[Verified Fact — 2026-12-13] Stage 1–4 dashboards unified, with recorded exceptions.** Section titles are identical in Stages 1–4 (`01` gates, `03` results, `04` stage analysis from different angles, `05` method and selection rule, `06` inputs and run record); the results tables keep one grouping everywhere: identity (`בלוק | הגדרה`, the first two frozen columns), then performance (`Net`, `ROI`, `Win`, `MaxDD`, `ROMAD`, `Drag / Tail` in that relative order where measured), then stage gates, then the changed parameters (third in all stages since 2026-12-14), then `פסק דין` and the reason last. The Stage 3 track pill sits inside the block cell. Stage 1 gained the verdict column, the shared three-tier `Drag / Tail` colouring and `Net` sign colour; its full table now uses the same performance order. Stages 2–4 gained the Stage 1 row-detail modal (click or Enter/Space on a row, Escape to close) and the missing threshold colours (retention, `Nbr`, `MaxDD` text, 3-tier Drag/Tail). Shared thresholds: retention good 100%+ / ok 50–99%, `Nbr` good 60+ / ok 50–59%, `Drag` good ≤30% / ok ≤50%, `Tail` good ≤50% / ok ≤80%, `MaxDD` bad >25%. Recorded exceptions, each noted on the page: `ROMAD` is shown only in Stage 1; Stage 1 has no `Win` and its `MaxDD` is dollars (per-window money keeps 4 decimals, `Net לחלון` right after `Net 0%`); Stage 4 is an ablation, so it measures no `ROI`/`Win`/`ROMAD`, puts the changed parameters third, and inserts parent `Net`, retention versus parent with the paired 95% interval and worst window between `Net 3%` and `MaxDD`, then eligibility and its reason, and has no single `DEFAULTS` row. Contract in [tournament/README.md](tournament/README.md) §Dashboard section order. Built pages were re-rendered from the payloads already embedded in the committed HTML because the sweep logs are absent locally; no data value changed. Stage 1 header KPI cards were restored with a writer (the committed `#kpis` div had none and rendered empty), and its gates verdict now passes only the profit path, so the tiles, the table verdict pill, the heading and the matrix all read `80`. Section `03` was then checked visually in the browser in all four stages. Fixes from that check: verdict tiles keep a four-up grid (`2×2` below `1100px`) instead of a lone orphan tile; identity cells clip inside the cell (`.src`) instead of spilling into neighbouring columns, and the Stage 2 frozen offset now matches its `156px` first column; the changed-parameters column wraps its chips in every stage (the `210px` minimum no longer widens the `Net` column in Stages 1–3); gates cells wrap text at a `112px` minimum column width; negative percents render through `<bdi dir="ltr">` and the Stage 1 Hebrew gates phrase is no longer wrapped in an LTR `<bdi>`, so both read in the correct direction. The inline `<style>` in each built page matches `tournament/dashboard.css` exactly. Residual: at the extreme horizontal end of the results table the first changed-parameter chip can sit partly under the frozen identity columns (inherent to frozen columns). Canonical block and configuration IDs now appear in all four dashboards and the hub: block `NN-mnemonic` with global numbers `01`–`43` (Stage 1), `44`–`61` (Stage 2, reused in Stage 3), `62`–`70` (Stage 4), and config `NN-letter` by order in the block. Source sweep names in logs and historical documents are unchanged. The convention is recorded in [tournament/README.md](tournament/README.md).

**[Verified Fact — 2026-12-14] Every stage dashboard charts account value by window, and the changed-parameters column is third everywhere.** Section `05` in Stages 1–4 opens with one account-value chart: `X` = window `0..n` (`0` = opening of window 1), `Y` = account value in dollars (opening Kelly bankroll + cumulative Net; a window's opening value is the previous window's closing value, `0` for flat sizing). Each configuration is its own coloured line; controls filter by verdict (Stage 4 adds eligible-only) and recolour by configuration, verdict, block and the stage group (Stage 2 promotion group, Stage 3 track, Stage 4 arm). Hovering pins a window and reads opening, closing and per-window Net for the nearest lines; legend chips toggle lines. Coverage verified in the browser on 2026-12-14: Stage 2 `49/49` lines (`553` windows), Stage 3 `26/26` and Stage 4 `41/41` (`903` windows), every series verified against its row Net within 2 cents by [scripts/equity_series.py](scripts/equity_series.py) before charting. Stage 1 shows the empty state: its per-window replay logs were cleaned after the runs (#189 auto-clean), so no series exists; `drawdown.py` now emits the series too, so a rebuild with logs present fills the chart. The Stage 4 section `05` worst-window chart is removed (operator request); the worst-window column stays in section `04` as report-only. The changed-parameters column moved to third in the Stage 1–3 results tables (it was already third in Stage 4), and the Stage 4 candidate matrix now uses the shared sticky-column classes.

**[Verified Fact — 2026-12-12] The Stage 4 run tooling is tracked.** [run-stage4.ps1](scripts/run-stage4.ps1) runs the nine blocks in order and checks the pre-flight list before the first one. [watch-stage4.ps1](scripts/watch-stage4.ps1) prints block progress. [stage4-report.py](scripts/stage4-report.py) prints the read sheet. [stage4-paired.py](scripts/stage4-paired.py) writes the paired `95%` interval to [paired.json](tournament/stage-4/dashboard/paired.json). `stage3-tailcheck.py --stage 4` checks the tail and the log sums. `sweep-params.ps1 -LatencyMs` writes the wire delay to the sweep manifest and rejects a resume at another value. The run is complete: `9` of `9` blocks, `41` of `41` configurations, `14` eligible, `10` flags cleared and `1` held, and `19` of `19` rows at `100 ms` ineligible. Record: [tournament/stage-4/ledger/results.md](tournament/stage-4/ledger/results.md).

**[Verified Fact — 2026-12-10] The Kelly zero-edge freeze is fixed and rerun.** The first Kelly run left `17 / 18` configurations at `total_observed_cycles = 100` with `f_eff_star = 0.0`. With no estimated edge, `V_max` fell to `0`, no quote filled, and the estimator never reached a recalibration point. PR #212 ([kelly.rs](crates/risk-lifecycle/src/kelly.rs)) adds a probe floor (`min_f_eff = 0.05`), shrinks `f_eff*` toward `warmup_f_eff` with a `100`-window prior, and caps each step at `0.25`. All `18` Kelly configurations now pass `100` observed cycles and hold `f_eff` in `0.167..0.832`. The five Kelly blocks reran into `logs/sweeps/stage2-kellyfix/`; the frozen rows under `logs/sweeps/stage2/` stay as history. The `13` non-Kelly blocks reran into `logs/sweeps/stage2-win-fix/` under the PR #213 `Win` rule; Net, gate rows and verdicts did not move, and `Win` now reads `48–58%` on all `49` rows.

**[Verified Fact — 2026-12-08] The `$0.82` accounting gap was a rebate, and it is closed.** A sum over per-window logs gave `+$63.03` for the default arm while `logs/sweeps/stage1/stage1-baseline.json` holds `$62.21`. The difference is the estimated maker rebate. [lifecycle_report.rs](crates/cli/src/lifecycle_report.rs) line `2987` states the rule: `estimated_rebate_micro` is reported beside net and is not booked into realized or net PnL. The `3%` Tier-1 share applies only above `$200K` 30-day weighted volume ([accounting.rs](crates/paper-sim/src/accounting.rs) `MAKER_REBATE_FLOOR_SHARE_E6 = 0`). Owner ruling: `$62.21` is net, `$63.03` is net plus a rebate that is not banked. Both readings are correct. No reconciliation work remains.

**[Verified Fact — 2026-12-08]** Stage 1 replayed `94` of the `95` windows in `track1-dec07-oos`. That origin carries a pre-registration that was never executed, and it cannot be executed as written: it asks for `>= 300` untouched `Dec 07+` windows across `>= 3` dates, and `85%` of the set was already replayed. The `Dec 07+` OOS is void. Only `data/holdout-sealed/` (`60` windows) stays out of bounds.

## 6. Outstanding Engineering Work

**[Verified Fact on current `main`]** These follow-ups remain after PR #85–#90:

1. `LifecycleMergeEvent` lacks maker-versus-flatten provenance and flatten fee attribution.
2. `WindowEndEvent` lacks per-window positive and negative merge-gain breakdowns.
3. **Resolved (`sweep-params.ps1` line `1641`):** `Read-CaptureJsonlMetrics` now skips `complete=false` `window_end` events (`if ($evObj.event -eq "window_end" ... $evP.complete -eq $false) { continue }`).
4. Ring overflows: the quarantined capture `28-11_18-30-52Z` hit 13 ring overflows. Its tape is kept as the only evidence. This is a watch item, not a blocker, and is deferred until it recurs in another capture.
5. Replay gap coverage: the canonical replay path removal also removed the only test that drove a gap over `600s` through `lifecycle --source replay` and asserted mandatory flatten before settlement. Simulator-level `MandatoryFlatten` coverage remains ([lifecycle_cmd.rs](crates/cli/src/lifecycle_cmd.rs)). A replacement test on the raw capture replay path is missing.

PR #85 merged forward-testing telemetry and manifests into `main`. That telemetry now supports the campaign's paired-replay verification.

## 7. Recommended Next Actions

**[Recommendation]**

1. **Stage 3 amended read: 15 approved advance, no Track A finalist.** `15 / 26` rows approved and advance under the 2026-12-11 amendment, `11` with a `TAIL-REVIEW` flag. Top Net overall is `S2-01b` `#2/5` at `+$572.09` (worst window `-$55.79`, flagged). `S2-02a` `#2/4` (`+$257.83`, MaxDD `6%`, worst window `-$19.83`) is unflagged. Every `S2-04a` canary row fails `G4`, so Track A reads `none` and the reserve stays unpromoted. Next: carry all `15` approved rows into Stage 4 ablation (`11` flagged for mechanism review), since the `903`-window pool supplies `0` new out-of-sample windows. Do not tune on the `553` windows, and do not advance a `FAIL` configuration. Stage 4 has since run and closed ([results.md](tournament/stage-4/ledger/results.md)); the open decision is the Stage 5 candidate set.
2. **The `Win` reporting rerun is done.** The `13` non-Kelly blocks reran into `logs/sweeps/stage2-win-fix/` on 2026-12-10. All `49` rows now show `Win` on the PR #213 rule (`9–49%` before, `48–58%` after). Net, gates and verdicts did not move, so no result changed.
3. **Keep parameters frozen and Holdout sealed:** Do not tune parameters on forward data or unlock Holdout `#22` and `#24–#26` without a formal unlock manifest and inspection ledger.
4. **Owner decision — next research on pre-fill entry toxicity:** The `6` immediately underwater Leg-1 entries (`1796191500`, `1796106900`, `1796167500`, `1796010900`, `1796177100`, `1796005800`, `-$21.80`) are forward-campaign windows (30 Nov – 2 Dec), not Development windows. Post-fill profitable-cross hedging (`NO_GO`, Issue #148) and pre-fill USD adverse flow (`NO_GO`, `--exp-entry-toxic-usd-flow-micro`) are both closed, leaving `mep045_base` / `cand_b_admit_cancel` unchanged. Do not design an entry gate from `Dec 01–02` forward windows; any future candidate must pass `Dev-21` first or be pre-registered for fresh forward data.
5. **Re-pre-register the out-of-sample contract:** the pre-Stage-1 `Dec 07+` OOS pre-registration was void and purged (Stage 1 replayed `94` of its `95` windows). Stage 2 consumes [stage1-unseen-553w.txt](tournament/stage-2/inputs/stage1-unseen-553w.txt) (§5 decision), so Stage 6 needs a new pre-registered contract on `>= 300` virgin pristine windows across `>= 3` UTC dates (a virgin window has not been seen, replayed, or used for selection by any configuration, stage, or sweep, regardless of capture date relative to the Stage 5 freeze; amended `2026-12-13` by operator directive). Do not tune on clean-pool windows. Do not lift the `canary-live` latch without the binding gates and operator sign-off.

**[Verified Fact — 2026-12-13] Section `03` of all four stage dashboards now follows one shape.** Order: verdict tiles, plain results table with every row and all per-row metrics (canonical heading `הגדרות שעברו את השלב — X מתוך Y`), then a gates matrix with gates vertical, configurations horizontal, green/red cells, and a frozen verdict row derived in the page from each stage's own gate values (a missing value never passes; Stages 2–4: `G1+G2+G3+G4+G6`, `G5` report-only; Stage 3 also reports `TAIL-REVIEW`; Stage 4 adds a separate eligibility row; Stage 1 screens on `Δ` and tail versus base with the risk path and `Nbr` report-only, `G1`–`G4` deferred). Promoted-only tables were removed; counts are unchanged (Stage 1 `80/425`, Stage 2 `5/49`, Stage 3 `15/26`, Stage 4 `14/41`).

**[Decision — 2026-12-14, gate close-out]** Five items closed by operator decision. (1) Passive reducing-leg hedge override is permanently `NO_GO`; Path 2 is cancelled and no `Dev-21` mechanism test runs. Evidence and closing note: [stage345-gate-fairness-research.md](docs/experiments/stage345-gate-fairness-research.md). (2) `G4` stays a percent peak-to-trough drawdown gate. The equity curve opens at the bankroll when one is defined, else at a `$250` default opening balance (`DefaultOpeningBalanceUsd`, PR #264); flat configs no longer start equity at per-window `VMax`. Historical verdicts are not rewritten. (3) `G5` leaves the blocking gates from Stage 5 onward and remains a measured statistic (verification spec amendment `2026-12-14`). (4) `G7` also leaves the blocking gates: the worst single window is reported beside Net and never disqualifies a configuration, restoring the `2026-12-11` reading over the `2026-12-13` freeze clause (spec amendment `2026-12-14`; Stage 6 gate list updated). (5) Path 1 measurements are recorded (PR #262): home RTT `n=100`, and both frozen `S2-04a` rows keep `DayCI95_Lo > 0` at `60 ms` and `100 ms` one-way on the `903` pool. Nothing is frozen, and the `canary-live` latch stays closed.

**[Verified Fact — 2026-12-14] AWS `eu-west-1` (Dublin, Ireland) paired 5-minute latency smoke test — CLOSED (`GO`, PR #288).** Synchronized `300 s` probe (`2026-12-14T10:36:31Z..10:41:40Z`) on a disposable `t4g.micro` (Ubuntu 24.04 ARM64, `chrony` → Amazon Time Sync `169.254.169.123`) vs. the Windows Israel baseline: Polymarket CLOB REST warm `GET /time` **`22.25 / 27.22 ms`** p50/p95 (`4.0× / 4.5×` faster than Israel `87.85 / 123.18 ms`, Cloudflare `DUB` PoP), CLOB WS `PING/PONG` **`11.74 / 16.68 ms`** (`5.5× / 7.2×` faster than Israel `64.23 / 120.91 ms`), Binance WS `PING/PONG` **`247.89 / 290.56 ms`** (`0` drops, `103.89 ms` p50 one-way, `sd 2.08 ms`), and `chrony` clock offset **`+0.012 → -0.002 ms`** (vs. `w32tm` `-78.8 → -102.6 ms`). Confirmed `country: IE` (CLOB API unrestricted; frontend close-only). Disposable EC2 instance, security group, and key pair were terminated immediately (`0` running instances, `0` EBS volumes, `0` Elastic IPs; `$0/hr` ongoing spend). Free AWS account defaults enabled across Management (`management` profile) and Bot (`poly-bot` profile) accounts: EBS encryption by default, IMDSv2 required (`hop limit 1`), EBS snapshot public-sharing block, and S3 account-level Block Public Access; future server runbook hardened to custom SSH port `29417` (`ufw`, `fail2ban`, `unattended-upgrades`, port `22` closed). Full record, redacted paired data, and plain-Hebrew beginner guide: [docs/aws-eu-west-1-latency-feasibility.md](docs/aws-eu-west-1-latency-feasibility.md), `docs/research/aws-eu-west-1-latency/`, and [docs/explanations/aws-ireland-server-guide.html](docs/explanations/aws-ireland-server-guide.html). Pending before Track B live deploy: synchronized 24-hour probe and Linux ARM64 `poly-as` build verification.

**[Decision — 2026-12-14, Stage 5 locked & launcher ready]** Stage 5 pre-registration is locked in [tournament/stage-5/PLAN.md](tournament/stage-5/PLAN.md) (`15` blocks `71`–`85`, `48` runs on `903w`, `0` virgin windows touched) across `5 ms` (`London delay`, `eu-west-2` post-KYC/KYB), `20 ms` (`Ireland delay`, `eu-west-1` smoke test), `40 ms` (Stage 4 anchor), and `60 ms` (network stress), evaluating `13` unique Track B Kelly configs (`12` unique from Stage 4's `14` eligible rows + operator-approved `46-b` carry-in) alongside `2` Benchmark controls (`DEFAULTS.json` `44-c` + `Flat EP=0.7` `44-a`) under `9` blocking conditions (`G5`/`G7` report-only). Freeze headcount and selection are decided by the operator after reading Stage 5 results. Tracked launcher with 5-second live window ticker and ETA: [scripts/run-stage5.ps1](scripts/run-stage5.ps1). Pre-run dashboard: [tournament/stage-5/dashboard/stage-5-dashboard.html](tournament/stage-5/dashboard/stage-5-dashboard.html). Verified virgin pool in `data/pristine/` as of `2026-12-14`: `181 / 300` virgin windows across `6` UTC dates (`2026-12-09`..`2026-12-14`; `119` needed for Stage 6). Linux ARM64 build and 24-hour AWS probe remain deferred until after Stage 6 passes.

**[Verified Fact — 2026-12-14, Stage 5 READ COMPLETE (`15/15` blocks, `48/48` rows)]** All `15` Stage 5 blocks (`71`–`85`, `43,344` window replays, `0` virgin windows touched) finished cleanly with `48/48` log sync (`max diff $0.0048`) and exact `$0.0000` 3-arm determinism on `65-b == 66-c` (`+$285.88` at `5 ms`, `+$278.53` at `20 ms`, `+$191.83` at `60 ms`). All `13/13` unique Kelly candidates remained strictly profitable with `MaxDD <= 17%` across `5 / 20 / 40 / 60 ms` (`100%` envelope survival, beating both flat Benchmarks which hit `38%–66%` MaxDD at `40 ms`), while `64-c`, `64-d`, and `65-a` (`Tox off`) failed `summary.txt` gates under delay stress (`65-a` collapsed to `+$41.35 NEEDS-OOS` at `60 ms`, proving the `$0.02` toxic-flow guard). Under the pre-registered strict `20 ms DAY_CI95_LO > $0` gate, `0/13` passed (`65-b` missed by `-$0.0129/w` on `11` UTC dates due to two `-$36` days, while clearing `+$0.0257/w` at `5 ms` and `+$0.0397/w` at `40 ms`, making it the only candidate with positive 4-delay average `DAY_CI95_LO = +$0.0104/w`; conservative `Cap $100` leader `46-b` held `5%–6%` MaxDD across all `4` delays). Full record: [tournament/stage-5/ledger/results.md](tournament/stage-5/ledger/results.md) and [tournament/stage-5/dashboard/stage-5-dashboard.html](tournament/stage-5/dashboard/stage-5-dashboard.html). **Freeze decision for Stage 6 remains open pending operator sign-off; `181/300` virgin pristine windows (`6` UTC dates) are ready.**
