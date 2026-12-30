# Documentation Index

Entry point for everything under `docs/`. Start here instead of guessing at a filename.

Term definitions live in [../GLOSSARY.md](../GLOSSARY.md). Read it before you write a document that names a stage, a tier, a gate, a filter, or an arm.
Parentage lives in [specs/arm-lineage.md](specs/arm-lineage.md). Read it before you compare two arms.

## Directory layout

| Directory | Purpose |
| :--- | :--- |
| `specs/` | Authoritative verification standards, gate audits, and arm lineage. |
| `strategy-research/` | Foundational strategy analyses, sweeps, and root-cause audits. |
| `experiments/` | Dated subfolders for controlled bot experiments and frozen pre-registrations (report + JSONs together). |
| `research/` | Dated subfolders for market, wallet, dataset, and latency research studies. |
| `forward-testing/` | Forward-test protocols, decision rules, audits, and immutable verdict bundles (`verdict-404w/`, `verdict-512w/`). |
| `operations/` | Runbooks, CLI cheatsheet, sweep parameter reference, Holdout unseal ledger, and `aws-server/`. |
| `strategy-ledger/` | Append-only decision digest of measured findings. |
| `explanations/` | Self-contained HTML explainers for questions and designs. |
| `pr-presentations/` | Visual PR showcases (`<pr>-presentation-<slug>.html`). |

## Specification & verification (`specs/`)

- [specs/strategy-verification-spec.md](specs/strategy-verification-spec.md) — the verification standard: sweep matrix, 70/30 in-sample / out-of-sample split, survival gates G1–G6, and the 400-window validation bar.
- [specs/survival-gate-audit.md](specs/survival-gate-audit.md) — audit of the six survival gates against the 49 Stage 2 configs: which gates are sound, which are defective, the peak-equity drawdown fix, and the seeded random 70/30 split.
- [specs/arm-lineage.md](specs/arm-lineage.md) — parentage of every arm and candidate, one name per cell, and which setting is live.

## Pre-registrations & experiments (`experiments/`)

Each experiment lives in its own dated subfolder alongside its pinned JSON outputs. Do not edit a frozen pre-registration to change a result. Record a numbered amendment instead.

- **`2026-12-pre-nex/`:**
  - [mep045-track1-oos-prereg.md](experiments/2026-12-pre-nex/mep045-track1-oos-prereg.md) — `mep_045` (`$0.45` entry cap) on untouched OOS windows. Closed `NO_GO`: the cap starved the `$0.46–$0.60` pair-merge engine.
  - [dust-tolerance-and-leg1-cap-ablation.md](experiments/2026-12-pre-nex/dust-tolerance-and-leg1-cap-ablation.md) — four-arm ablation of `< 1sh` dust tolerance and an `$8` Leg-1 notional cap. Protocol stage 1 `NO_GO` (`0/3` arms).
  - [leg1-constant-notional-sizing-prereg.md](experiments/2026-12-pre-nex/leg1-constant-notional-sizing-prereg.md) — `$10` vs `$12` Leg-1 notional caps. Protocol stage 1 `NO_GO` (`0/2` arms); family closed.
  - [settlement-fallback-audit-903w.md](experiments/2026-12-pre-nex/settlement-fallback-audit-903w.md) — Issue #152 settlement fallback and CLOB ground-truth audit across `903` consumed windows.
  - [stage345-gate-fairness-research.md](experiments/2026-12-pre-nex/stage345-gate-fairness-research.md) — Stage 3–5 gate fairness review and passive reducing-leg hedge override closure.
- **`2026-12-21-1c-gate-study/`:**
  - [2026-12-21-stage7-1c-regime-and-gate-study.md](experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md) — Stage 7 Attempt 3 `1¢` deep-book shift and 9-arm gate study (`adopted` in ledger).
- **`2026-12-22-stage7-288w-gates/`:**
  - [2026-12-22-stage7-288w-taker-pair-gate.md](experiments/2026-12-22-stage7-288w-gates/2026-12-22-stage7-288w-taker-pair-gate.md) — simple taker/hybrid pair accumulation gate (`0/4` `NO_GO`).
  - [2026-12-22-stage7-288w-binance-lead-lag-gate.md](experiments/2026-12-22-stage7-288w-gates/2026-12-22-stage7-288w-binance-lead-lag-gate.md) — Binance spot lead-lag stale-ask gate `L1–L4` (`0/4` `NO_GO`).
  - [2026-12-22-stage7-288w-binance-lead-lag-followup.md](experiments/2026-12-22-stage7-288w-gates/2026-12-22-stage7-288w-binance-lead-lag-followup.md) — Binance lead-lag chase + exit follow-up `R1–R8` (`0/8` `NO_GO`).
- **`2026-12-24-post-nex-1272w/`:**
  - [2026-12-24-post-nex-1272w-g0p25-l2e40.md](experiments/2026-12-24-post-nex-1272w/2026-12-24-post-nex-1272w-g0p25-l2e40.md) — post-NEX `1,272w` evaluation of `g0p25_l2e40` vs `46-b` (`+$15.53` vs `-$238.59`, `t=+0.49`, `inconclusive`) + [results JSON](experiments/2026-12-24-post-nex-1272w/2026-12-24-post-nex-1272w-g0p25-l2e40-results.json).
  - [2026-12-24-post-nex-research-closeout.md](experiments/2026-12-24-post-nex-1272w/2026-12-24-post-nex-research-closeout.md) — expanded `1,536w` closeout (`Momentum Maker`, `TW_bin`, `Leg-1` caps, `0x73adf00f`; ledger `inconclusive` due to missing raw artifacts).
- **`2026-12-24-obi3-maker-filter/`:**
  - [2026-12-24-obi3-maker-filter-no-go.md](experiments/2026-12-24-obi3-maker-filter/2026-12-24-obi3-maker-filter-no-go.md) — OBI3 maker pull/skew `NO_GO` on `1,272w` post-NEX (`adopted` in ledger) + DEV/OOS/`46-b` JSONs.
- **`2026-12-24-stuck-inventory/`:**
  - [2026-12-24-stuck-inventory-unhedged-stop-no-go.md](experiments/2026-12-24-stuck-inventory/2026-12-24-stuck-inventory-unhedged-stop-no-go.md) — unhedged stop-loss, max-hold flatten, and `xtick_off` `NO_GO` on `840w` cold OOS (`adopted` in ledger) + DEV/OOS JSONs.

## Market & infrastructure research (`research/`)

- [research/2026-12-22-5m-maker-edge-verification/REPORT.md](research/2026-12-22-5m-maker-edge-verification/REPORT.md) — BTC `5m` maker-edge audit, sampled wallets, and DSP taker reverse-engineering.
- [research/2026-12-22-live-microstructure-scan/REPORT.md](research/2026-12-22-live-microstructure-scan/REPORT.md) — live 12-minute microstructure comparison across BTC/ETH/SOL/XRP `5m`/`15m`/`1h`/`4h`.
- [research/2026-12-24-sii-dataset-btc5m-coverage/REPORT.md](research/2026-12-24-sii-dataset-btc5m-coverage/REPORT.md) — read-only BTC `5m` metadata coverage audit of `SII-WANGZJ/Polymarket_data` (`v2026-12-23`).
- [research/2026-12-29-btc-15m-ws-observation/OOS_VERDICT_46W.md](research/2026-12-29-btc-15m-ws-observation/OOS_VERDICT_46W.md) — pre-registered ([PREREG.md](research/2026-12-29-btc-15m-ws-observation/PREREG.md)) `46w` virgin `BTC 15m` passive making evaluation (`0/3` `NO_GO`, `@mo-money` `-$1,487.96` / `-6.89%`, `adopted` in ledger; prior `4w` DEV in [REPORT.md](research/2026-12-29-btc-15m-ws-observation/REPORT.md)).
- `research/aws-eu-west-1-latency/` — raw redacted data for the AWS `eu-west-1` paired 5-minute latency smoke test.

## Tournament

- [../tournament/README.md](../tournament/README.md) — unified `Stage 1`–`Stage 8` tournament directory (`general/`, `stage-1/`, `stage-2/`, ...), [index.html](../tournament/tournament-hub.html) (single combined Tournament Hub), and [roadmap.md](../tournament/general/roadmap.md).

## Strategy findings ledger (`strategy-ledger/`)

- [strategy-ledger/README.md](strategy-ledger/README.md) — append-only decision digest of measured findings that changed a decision ([ledger.md](strategy-ledger/ledger.md)). Raw tournament artifacts stay under `tournament/`, and frozen experiments stay in `experiments/`.

## Strategy research (`strategy-research/`)

- [tournament/stage-2/plan.md](../tournament/stage-2/plan.md) — Stage 2 holdback pool zero-overlap proof (`553w`), `-InputList` execution rules (`-SampleSplit holdback` removed), promoted roster (`49` runs / `47` unique configs across `S2-01..S2-05`), and the dual-track Stages `0–8a/8b` roadmap.
- [strategy-research/boundary-sweep-selection-report.md](strategy-research/boundary-sweep-selection-report.md) — current baseline: the `9`-configuration boundary sweep and why Config `#6/9` (`$0.65`, `120s`) was promoted as a provisional research baseline. Authoritative for the shipped defaults.
- [strategy-research/sweep-results-investigation.md](strategy-research/sweep-results-investigation.md) — Part I: accounting telemetry validation and runtime default-resolution audit; Part II: `21`-capture G3/G5 failure investigation; Part III: what that failure means for the shipped defaults.
- [strategy-research/merge-edge-retention-feasibility.md](strategy-research/merge-edge-retention-feasibility.md) — `21`-capture (`241`-window) accounting audit and statistical power study separating repeatable maker pair-merge edge from adverse-selection settlement drag.
- [strategy-research/mandatory-flatten-root-cause-investigation.md](strategy-research/mandatory-flatten-root-cause-investigation.md) — root-cause audit of why `0` mandatory flattens executed across `40` settlement-exposed windows and counterfactuals showing early taker flattens hurt Net PnL.
- [strategy-research/passive-reducing-hedge-override-replay.md](strategy-research/passive-reducing-hedge-override-replay.md) — **NO-GO** exact L2 replay evaluation of dynamic passive reducing-leg cross-tick overrides.
- [strategy-research/entry-selection-adverse-trend-investigation.md](strategy-research/entry-selection-adverse-trend-investigation.md) — Development / In-Sample (`21` captures, `241` windows) investigation of pre-fill entry selection leading to `cand_b_admit_cancel`.
- [strategy-research/path1-measurement-results.md](strategy-research/path1-measurement-results.md) — Path 1 home-RTT latency measurements (`n=100`) and `60 ms` / `100 ms` `S2-04a` replay checks on `903w`.

## Forward testing (`forward-testing/`)

- [forward-testing/lifecycle-demo-forward-testing-audit.md](forward-testing/lifecycle-demo-forward-testing-audit.md) — audit of `poly-as lifecycle` as a live-demo forward-testing harness.
- [forward-testing/forward-testing-smoke-test-and-collection-protocol.md](forward-testing/forward-testing-smoke-test-and-collection-protocol.md) — capture and paired-replay commands, feed-health policy, window retention rules, and acceptance criteria.
- [forward-testing/forward-testing-400-window-decision-rule.md](forward-testing/forward-testing-400-window-decision-rule.md) — pre-registered verdict thresholds and validity threats for the 400-window campaign verdict. Executed by [../scripts/exp_window_verdict.py](../scripts/exp_window_verdict.py).
- [forward-testing/verdict-404w/README.md](forward-testing/verdict-404w/README.md) — auditable record of the `404`-window `UNDETERMINED` verdict.
- [forward-testing/verdict-512w/README.md](forward-testing/verdict-512w/README.md) — auditable record of the `512`-window `UNDETERMINED` verdict on the gate-cleaned dataset.
- [forward-testing/forward-delta-attribution.md](forward-testing/forward-delta-attribution.md) — where the campaign delta sits on the gate-cleaned `512` windows. Recomputed by [../scripts/exp_delta_attribution.py](../scripts/exp_delta_attribution.py).
- [forward-testing/paper-fill-print-test.md](forward-testing/paper-fill-print-test.md) — trade-through print verification across `315` windows and `1,236` fills. Measured by [../scripts/analysis/measure_trade_through_gift.py](../scripts/analysis/measure_trade_through_gift.py).

## Operations (`operations/`)

- [operations/boundary-sweep-rerun-runbook.md](operations/boundary-sweep-rerun-runbook.md) — exact scoring and comparison steps for a finished `9`-config sweep.
- [operations/sweep-param-reference.md](operations/sweep-param-reference.md) — every sweep knob in one table (26 grid axes, behaviors, disjoint sampling, and JSON coverage ledger).
- [../scripts/sweep_ledger.py](../scripts/sweep_ledger.py) — inspects `logs/sweeps/sweep-ledger.json` for tested vs untested parameters, exports Markdown reports, and backfills existing runs.
- [../scripts/README.md](../scripts/README.md) — index of all data-pipeline, sweep, forward-testing, analysis, and test scripts.
- [operations/poly-as-cheatsheet.md](operations/poly-as-cheatsheet.md) — every `poly-as` subcommand, flag, env override, and `data/raw` → `data/pristine` pipeline command in one page.
- [operations/aws-server/README.md](operations/aws-server/README.md) — canonical hub for all AWS server work: current region state, pointer table, local station layout, and binding server rules.
- [operations/aws-eu-west-1-latency-feasibility.md](operations/aws-eu-west-1-latency-feasibility.md) — **GO** feasibility study for AWS `eu-west-1` (Dublin, Ireland).
- [../scripts/data_verify_gates.py](../scripts/data_verify_gates.py) — recomputes the six pristine gate values from every tape and diffs them against `manifest.json`.
- [operations/holdout-inspection-ledger.md](operations/holdout-inspection-ledger.md) — record of the `2026-12-17` Holdout unseal, replay and clean-gate checks, and promotion of `60/60` windows into `data/pristine/`.

## Explainers (`explanations/` & `pr-presentations/`)

- [explanations/aws-ireland-server-guide.html](explanations/aws-ireland-server-guide.html) — plain-Hebrew beginner guide to our AWS `eu-west-1` setup.
- [explanations/sweep-to-live-workflow.html](explanations/sweep-to-live-workflow.html) — interactive 9-stage workflow from `sweep-params.ps1` through `canary-live`.
- [explanations/project-glossary.html](explanations/project-glossary.html) — glossary of the project's domain terms.
- [explanations/phase-2-math-engine.html](explanations/phase-2-math-engine.html) — how Stations 1–6 price a quote.
- [explanations/phase-3-paper-sim.html](explanations/phase-3-paper-sim.html) — FIFO paper simulation and accounting.
- [explanations/verification-and-survival-gates.html](explanations/verification-and-survival-gates.html) — how strategy verification and the survival gates work.
- [explanations/risk-lifecycle-refactor.html](explanations/risk-lifecycle-refactor.html) — what splitting `RiskActor::step` into stages changed, and what the actor-level equivalence driver proves.
- [../tournament/stage-1/dashboard/stage-1-dashboard.html](../tournament/stage-1/dashboard/stage-1-dashboard.html) — Stage 1 Split A sweep results. Rebuild steps: [README.md](../tournament/stage-1/dashboard/README.md).
- [pr-presentations/5-presentation-risk-and-300s-lifecycle.html](pr-presentations/5-presentation-risk-and-300s-lifecycle.html) — visual showcase for the risk and 300s lifecycle work.
- [pr-presentations/16-presentation-offline-replay-and-sweep.html](pr-presentations/16-presentation-offline-replay-and-sweep.html) — visual showcase for offline replay and sweeping.
- [pr-presentations/58-presentation-winner-config.html](pr-presentations/58-presentation-winner-config.html) — interactive explainer of the promoted `$0.65` / `120s` configuration.
- [pr-presentations/85-presentation-entry-gate-and-trusted-runs.html](pr-presentations/85-presentation-entry-gate-and-trusted-runs.html) — visual walkthrough of the entry-toxicity gate and the trusted-run evidence chain.

## Conventions

- One dated subfolder per experiment in `docs/experiments/` and per study in `docs/research/`.
- Zero loose content files in `docs/` (only `README.md`) or `docs/experiments/`.
- PR presentations live in `docs/pr-presentations/<pr>-presentation-<slug>.html` as self-contained files (inline CSS/JS, no external assets).
- Question and design explainers live in `docs/explanations/`.
- Research reports state their dataset, run id, and whether a figure is Observed, Derived, or Interpretation.
