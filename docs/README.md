# Documentation Index

Entry point for everything under `docs/`. Start here instead of guessing at a filename.

Term definitions live in [../GLOSSARY.md](../GLOSSARY.md). Read it before you write a document that names a stage, a tier, a gate, a filter, or an arm.
Parentage lives in [arm-lineage.md](arm-lineage.md). Read it before you compare two arms.

## Specification & verification

- [strategy-verification-spec.md](strategy-verification-spec.md) — the verification standard: sweep matrix, 70/30 in-sample / out-of-sample split, survival gates G1–G6, and the 400-window validation bar.
- [survival-gate-audit.md](survival-gate-audit.md) — audit of the six survival gates against the 49 Stage 2 configs: which gates are sound, which are defective, the peak-equity drawdown fix, and the seeded random 70/30 split.

## Pre-registrations & experiments

Frozen pre-registrations live in [experiments/](experiments/). Each one fixes a decision rule and a dataset before the run. Do not edit a frozen file to change a result. Record a numbered amendment instead.

- [experiments/mep045-track1-oos-prereg.md](experiments/mep045-track1-oos-prereg.md) — `mep_045` (`$0.45` entry cap) on untouched OOS windows. Closed `NO_GO`: the cap starved the `$0.46–$0.60` pair-merge engine.
- [experiments/dust-tolerance-and-leg1-cap-ablation.md](experiments/dust-tolerance-and-leg1-cap-ablation.md) — four-arm ablation of `< 1sh` dust tolerance and an `$8` Leg-1 notional cap. Protocol stage 1 `NO_GO` (`0/3` arms).
- [experiments/leg1-constant-notional-sizing-prereg.md](experiments/leg1-constant-notional-sizing-prereg.md) — `$10` vs `$12` Leg-1 notional caps. Protocol stage 1 `NO_GO` (`0/2` arms); family closed.
- [experiments/2026-12-24-obi3-maker-filter-no-go.md](experiments/2026-12-24-obi3-maker-filter-no-go.md) - OBI3 maker pull/skew `NO_GO` on `1,272w` post-NEX (`pull_60_ac` `-$3.76`, `skew_1t_70` `+$11.18` vs `base` `+$15.55`; blowup `-$19.78` came from a blocked `flatten`, not entry selection).
- [experiments/2026-12-24-post-nex-1272w-g0p25-l2e40.md](experiments/2026-12-24-post-nex-1272w-g0p25-l2e40.md) - post-NEX `1,272w` (`1,248w` `Fahri-5` `2026-12-18..22` + `24w` native `2026-12-23`) evaluation of `g0p25_l2e40` vs `46-b` (`+$11.44` / `+$15.53` vs `-$219.32` / `-$238.59`, `3/5` days+, `t=+0.36` / `+0.49`, `2/21` full-slice `-$19.78` tails, profitability unproven).
- [research/2026-12-29-btc-15m-ws-observation/OOS_VERDICT_46W.md](research/2026-12-29-btc-15m-ws-observation/OOS_VERDICT_46W.md) - pre-registered ([PREREG.md](research/2026-12-29-btc-15m-ws-observation/PREREG.md)) `46w` virgin `BTC 15m` passive making evaluation (`0/3` `NO_GO`, `fav_maker_75_92` `-$42.67`, `mid_swing_30_45` `-$26.37`, `cheap_buy_05_24` `-$44.95`; `@mo-money` `-$1,487.96` / `-6.89%` ROI on the same `46` epochs; prior `4w` DEV in [REPORT.md](research/2026-12-29-btc-15m-ws-observation/REPORT.md)).

## Tournament

- [../tournament/README.md](../tournament/README.md) — unified `Stage 1`–`Stage 8` tournament directory (`general/`, `stage-1/`, `stage-2/`, ...), [index.html](../tournament/tournament-hub.html) (single combined Tournament Hub), and [roadmap.md](../tournament/general/roadmap.md).

## Strategy findings ledger

- [strategy-ledger/README.md](strategy-ledger/README.md) — append-only decision digest of measured findings that changed a decision. Raw tournament artifacts stay under `tournament/`, and frozen experiments stay in `experiments/`.

## Strategy research

- [tournament/stage-2/plan.md](../tournament/stage-2/plan.md) — Stage 2 holdback pool zero-overlap proof (`553w`), `-InputList` execution rules (`-SampleSplit holdback` removed), promoted roster (`49` runs / `47` unique configs across `S2-01..S2-05`), and the dual-track Stages `0–8a/8b` roadmap.
- [arm-lineage.md](arm-lineage.md) — parentage of every arm and candidate, one name per cell, and which setting is live. Start here when two arm names look like the same thing.
- [boundary-sweep-selection-report.md](boundary-sweep-selection-report.md) — current baseline: the `9`-configuration boundary sweep and why Config `#6/9` (`$0.65`, `120s`) was promoted as a provisional research baseline. Authoritative for the shipped defaults.
- [sweep-results-investigation.md](sweep-results-investigation.md) — Part I: accounting telemetry validation and runtime default-resolution audit; Part II: `21`-capture G3/G5 failure investigation (`25-11_21-55-50Z` vs. `26-11_07-55-07Z`); Part III: what that failure means for the shipped defaults (under-powered sample, values unchanged) and the `UNDERPOWERED` gate verdict.
- [merge-edge-retention-feasibility.md](merge-edge-retention-feasibility.md) — `21`-capture (`241`-window) accounting audit and statistical power study separating repeatable maker pair-merge edge (`+$65.24`) from adverse-selection settlement drag (`-$33.56`, `85%` loss rate, `0` flattens); recommends a complementary 3-gate framework and a sealed Holdout Vault.
- [mandatory-flatten-root-cause-investigation.md](mandatory-flatten-root-cause-investigation.md) — root-cause audit of why `0` mandatory flattens executed across `40` settlement-exposed windows (`36/40` sub-`5sh` dust, `4/40` books collapsing empty before `tau = 30s`) and counterfactuals showing early taker flattens hurt Net PnL.
- [passive-reducing-hedge-override-replay.md](passive-reducing-hedge-override-replay.md) — **NO-GO** exact L2 replay evaluation of dynamic passive reducing-leg cross-tick overrides: rescued the `4` large settlement windows (`+$9.52`) but destroyed `24%–75%` of Net PnL on mean-reverting windows; defaults left unchanged.
- [entry-selection-adverse-trend-investigation.md](entry-selection-adverse-trend-investigation.md) — Development / In-Sample (`21` captures, `241` windows) investigation of pre-fill entry selection: why velocity, momentum, staleness, and imbalance filters failed, and why the flat-only `admit-cancel` toxicity gate (`cand_b_admit_cancel`) is the provisional candidate for single-shot Holdout validation.

## Forward testing

- [lifecycle-demo-forward-testing-audit.md](lifecycle-demo-forward-testing-audit.md) — audit of `poly-as lifecycle` as a live-demo forward-testing harness: proof that no live order-submission path is reachable, candidate flag isolation, and the simulator realism blockers.
- [forward-testing-smoke-test-and-collection-protocol.md](forward-testing-smoke-test-and-collection-protocol.md) — exact capture and paired-replay commands, feed-health policy, window retention rules, collection targets, and the session-inclusion acceptance criteria.
- [forward-testing-400-window-decision-rule.md](forward-testing-400-window-decision-rule.md) — pre-registered verdict thresholds, metric definitions, sample-size arithmetic, and the known validity threats for the 400-window campaign verdict. Executed by [../scripts/exp_window_verdict.py](../scripts/exp_window_verdict.py).
- [forward-verdict-404w/README.md](forward-verdict-404w/README.md) — auditable record of the `404`-window `UNDETERMINED` verdict: per-window deltas, runner output, input hashes, a generator that rebuilds the CSVs byte for byte, and a verifier that recomputes every figure from them.
- [forward-verdict-512w/README.md](forward-verdict-512w/README.md) — record of the `512`-window `UNDETERMINED` verdict on the gate-cleaned dataset: the four windows the gate removed, input hashes, the three reproduction commands, the guardrail table, the deviation from the `400`-`500` collection band, and the `3`-date verdict floor.
- [forward-delta-attribution.md](forward-delta-attribution.md) — where the campaign delta sits on the gate-cleaned `512` windows: exact tie rate, the five windows that carry the total, and the removal test that turns negative at five windows. Recomputed by [../scripts/exp_delta_attribution.py](../scripts/exp_delta_attribution.py).
- [paper-fill-print-test.md](paper-fill-print-test.md) — was the level we filled at a level the tape visited? Across `315` windows and `1,236` trade-through fills, `58.74%` had an earlier print at the filled level and `20.23%` never printed there at all. Measured by [../scripts/measure_trade_through_gift.py](../scripts/measure_trade_through_gift.py). No verdict.

## Operations

- [boundary-sweep-rerun-runbook.md](boundary-sweep-rerun-runbook.md) — exact scoring and comparison steps for a finished `9`-config sweep. Fixes the published margin and the dimension baselines in one table.
- [sweep-param-reference.md](sweep-param-reference.md) — every sweep knob in one table (26 grid axes, behaviors, disjoint sampling, and JSON coverage ledger).
- [../scripts/sweep_ledger.py](../scripts/sweep_ledger.py) — inspects `logs/sweeps/sweep-ledger.json` for tested vs untested parameters, exports Markdown reports, and backfills existing runs.
- [poly-as-cheatsheet.md](poly-as-cheatsheet.md) — every `poly-as` subcommand, flag, env override, and `data/raw` → `data/pristine` pipeline command in one page.
- [aws-server/README.md](aws-server/README.md) — canonical hub for all AWS server work: current region state, pointer table to every server doc, local station (`aws-server\`) layout, and binding server rules. Start here for anything server-related.
- [aws-eu-west-1-latency-feasibility.md](aws-eu-west-1-latency-feasibility.md) — **GO** feasibility study for AWS `eu-west-1` (Dublin, Ireland): synchronized 5-minute paired probe (`22.25 / 27.22 ms` CLOB REST, `11.74 / 16.68 ms` CLOB WS, `247.89 ms` Binance WS with `0` drops, `0.002 ms` `chrony` offset), AWS EU region matrix, Linux/ARM64 compatibility audit, strategy latency impact, and disposable EC2 setup/teardown runbook.
- [../scripts/data_verify_gates.py](../scripts/data_verify_gates.py) — recomputes the six pristine gate values from every tape and diffs them against `manifest.json`. Run it after `data_guard.py --verify-pristine` when the question is whether the recorded gate summaries are true, not only in bounds.
- [holdout-inspection-ledger.md](holdout-inspection-ledger.md) — record of the `2026-12-17` Holdout unseal, replay and clean-gate checks, and promotion of `60/60` windows into `data/pristine/`.

## Explainers

- [explanations/aws-ireland-server-guide.html](explanations/aws-ireland-server-guide.html) — plain-Hebrew beginner guide to our AWS `eu-west-1` setup: `t4g.micro` / Ubuntu 24.04 specs, AWS account hierarchy, `$100`/6-month pricing with interactive calculator, 5-minute smoke test summary, and console/PR/Library links.
- [explanations/sweep-to-live-workflow.html](explanations/sweep-to-live-workflow.html) — interactive 9-stage workflow from `sweep-params.ps1` (Split A/B tournament) through `canary-live`.
- [explanations/project-glossary.html](explanations/project-glossary.html) — glossary of the project's domain terms.
- [explanations/phase-2-math-engine.html](explanations/phase-2-math-engine.html) — how Stations 1–6 price a quote.
- [explanations/phase-3-paper-sim.html](explanations/phase-3-paper-sim.html) — FIFO paper simulation and accounting.
- [explanations/verification-and-survival-gates.html](explanations/verification-and-survival-gates.html) — how strategy verification and the survival gates work.
- [explanations/risk-lifecycle-refactor.html](explanations/risk-lifecycle-refactor.html) — what splitting `RiskActor::step` into stages changed, and what the actor-level equivalence driver proves.
- [../tournament/stage-1/dashboard/stage-1-dashboard.html](../tournament/stage-1/dashboard/stage-1-dashboard.html) — Stage 1 Split A sweep results: per-config Net0/w, ROI, max drawdown and ROMAD. Rebuild steps: [README.md](../tournament/stage-1/dashboard/README.md).
- [pr-presentations/5-presentation-risk-and-300s-lifecycle.html](pr-presentations/5-presentation-risk-and-300s-lifecycle.html) — visual showcase for the risk and 300s lifecycle work.
- [pr-presentations/16-presentation-offline-replay-and-sweep.html](pr-presentations/16-presentation-offline-replay-and-sweep.html) — visual showcase for offline replay and sweeping.
- [pr-presentations/58-presentation-winner-config.html](pr-presentations/58-presentation-winner-config.html) — interactive explainer of the promoted `$0.65` / `120s` configuration.
- [pr-presentations/85-presentation-entry-gate-and-trusted-runs.html](pr-presentations/85-presentation-entry-gate-and-trusted-runs.html) — visual walkthrough of the entry-toxicity gate and the trusted-run evidence chain.

## Conventions

- PR presentations live in `docs/pr-presentations/<pr>-presentation-<slug>.html` as self-contained files (inline CSS/JS, no external assets).
- Question and design explainers live in `docs/explanations/`.
- Research reports state their dataset, run id, and whether a figure is Observed, Derived, or Interpretation.
