# Scripts Index

Utility, data-pipeline, sweep, forward-testing, analysis, and test scripts for `polymarket-as-rust`.

Active CLI entry points and PowerShell runners stay at the root of `scripts/` so documented commands and `$PSScriptRoot` calls remain stable.

## Directory Layout

| Path | Purpose |
| :--- | :--- |
| `scripts/*.py`, `scripts/*.ps1` | Active CLI scripts, PowerShell runners, and shared helpers. |
| `scripts/stages/` | Stage launcher JSON descriptors (`stage3.json`–`stage6.json`). |
| `scripts/analysis/` | Standalone historical research scripts (zero runtime callers). |
| `scripts/tests/` | Python `pytest` unit and parity tests (`conftest.py` puts `scripts/` on `sys.path`). |

## Data Pipeline & Protection

| Script | Role |
| :--- | :--- |
| `data_record_raw.py` | Record live Polymarket + Binance captures into `data/raw/`. |
| `data_verify_raw.py` | Verify raw capture integrity, ordering, and hashes. |
| `data_clean_gate.py` | Apply per-window feed-health and timing clean gates. |
| `data_export_pristine.py` | Export clean `1w` JSONL files into `data/pristine/` (auto-sealed). |
| `data_verify_gates.py` | Recompute gate summaries against `manifest.json`. |
| `data_guard.py` | Fail-closed dataset boundary validation and NTFS sealing helpers. |
| `data_inventory.py` | Report window counts and UTC coverage per pool. |
| `data_theme.py` | Shared terminal formatting for the data pipeline. |
| `protect-pristine.ps1` | Inspect, lock, or harden OS immutability on protected capture pools. |

## Sweeps & Tournament Stages

| Script | Role |
| :--- | :--- |
| `sweep-params.ps1` | Main parameter-sweep runner and survival-gate scorer. |
| `score_sweep.py` | Balanced 100-point scorer for `9`-config boundary sweeps. |
| `sweep_ledger.py` | Track tested vs untested sweep parameter coverage. |
| `equity_series.py` | Build chronological per-window equity series for dashboards. |
| `run-stage.ps1` | Shared launcher core driven by `stages/stage{3,4,5,6}.json`. |
| `run-stage4.ps1` / `run-stage5.ps1` / `run-stage6.ps1` | Thin stage launcher wrappers. |
| `watch-stage3.ps1` / `watch-stage4.ps1` | Live progress watch wrappers. |
| `stage3-report.py` / `stage3-tailcheck.py` / `stage4-report.py` | Stage summary and tail-check helpers. |

## Forward Testing & Experiments

| Script | Role |
| :--- | :--- |
| `exp_paired_replay.py` | Paired baseline-vs-candidate replay verifier. |
| `exp_build_dataset.py` | Build `windows_paired.json` and `fills.json` from paired reports. |
| `exp_window_verdict.py` | Execute the pre-registered `400w` campaign verdict rules. |
| `exp_delta_attribution.py` | Attribute paired delta across windows. |
| `exp_deep_dive.py` (+ `exp_deep_dive_template.html`) | Render interactive forward-test deep-dive HTML reports. |
| `prereg_contract.py` | Drift guard comparing frozen pre-registration flags against runners. |
| `run_dust_and_cap_ablation.py` | Dust-tolerance and Leg-1 notional-cap ablation runner. |
| `run_entry_selection_replay.py` | Entry-selection replay runner. |
| `audit_settlement_fallback.py` | Audit settlement fallback sources against Polymarket CLOB. |

## Operations & Probes

| Script | Role |
| :--- | :--- |
| `latency_probe.py` | Measure REST/WS wire latency and clock offset. |
| `aws-CLI-shortcuts.ps1` | PowerShell shortcuts for AWS `eu-west-1` operations. |
| `bot-CLI-shortcuts.ps1` | PowerShell shortcuts for `poly-as` CLI tasks. |

## Standalone Historical Analysis (`scripts/analysis/`)

- [analysis/analyze_entry_selection_signals.py](analysis/analyze_entry_selection_signals.py) — Episode-level entry-selection signal analysis.
- [analysis/analyze_mandatory_flatten_root_cause.py](analysis/analyze_mandatory_flatten_root_cause.py) — Mandatory-flatten root-cause audit (`40` settlement-exposed windows).
- [analysis/analyze_merge_edge_feasibility.py](analysis/analyze_merge_edge_feasibility.py) — Pair-merge edge vs settlement-drag study (`241w`).
- [analysis/measure_trade_through_gift.py](analysis/measure_trade_through_gift.py) — Trade-through fill print verification (`315w`).

## Tests (`scripts/tests/` & `*.tests.ps1`)

- Python: `python -m pytest scripts/ -q` runs all `21` suites inside `scripts/tests/`.
- PowerShell: `pwsh -NoProfile -File scripts/sweep-style.tests.ps1` and `pwsh -NoProfile -File scripts/stage-launcher.tests.ps1`.
