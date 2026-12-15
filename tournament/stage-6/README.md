# Stage 6 — Pre-Registered Clean Virgin OOS (`LOCKED — COLLECTING VIRGIN DATA`)

- **Status:** `LOCKED` (`2026-12-15`) — pre-registration locked in [`PLAN.md`](PLAN.md). Awaiting virgin pristine pool completion (`181 / 300` virgin windows across `6 / 12` UTC dates as of `2026-12-14T22:55Z`).
- **Frozen Roster (`2` Track B Kelly + `1` Control):**
  - **Primary (`Cap $300`):** `65-b` (`=66-c`) — Kelly `$1000`, `c = 0.25`, `Cap = $300`, `EP = 0.8`, `Tox = $0.02`.
  - **Conservative Co-Finalist (`Cap $100`):** `46-b` (`63-b`) — Kelly `$1000`, `c = 0.25`, `Cap = $100`, `EP = 0.7`, `Tox = $0.02`, `AdmitCxl = false`.
  - **Benchmark Control (Diagnostic):** `44-c` (`DEFAULTS.json`) — Flat `$50`, `EP = 0.8`, `Tox = off`.
- **Canonical Blocks (`86`–`89`):** Primary gated arm **`Ireland delay (20 ms)`** (`86-oos-ie20-cand`, `87-oos-ie20-bench`) + co-location arm **`London delay (5 ms)`** (`88-oos-lon5-cand`, `89-oos-lon5-bench`).
- **Virgin Pool Floor:** `>= 300` virgin pristine `5m` windows across **`>= 12` distinct UTC dates** (`0` overlap with `pristine-903w.txt` / Stages `1–5` / `data/holdout-sealed/`).
- **Blocking Gates (`7`, `AND`, Zero Waiver):** `VIRGIN_POOL_OK`, `LOG_SYNC_N`, `EXEC_INTEGRITY`, `NET_0_USD > $0`, `DAY_CI95_LO_USD_W > $0/w`, `MAX_DD_PCT <= 25%`, `BEATS_BENCH_NET`. `Markout 1s/5s`, `WorstWin` (`G7`), and `Drag/Tail` (`G5`) are report-only diagnostics.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
- **Launcher & Dashboard:**
  - Pre-run / live dashboard: [`dashboard/stage-6-dashboard.html`](dashboard/stage-6-dashboard.html) (rebuilt by [`dashboard/build_dashboard.py`](dashboard/build_dashboard.py))
  - Single-command launcher: [`../../scripts/run-stage6.ps1`](../../scripts/run-stage6.ps1)
  - On `20.12` (once `>= 300` virgin windows across `>= 12` UTC dates are collected):
    1. `pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool`
    2. Commit `tournament/stage-6/inputs/pristine-virgin-oos.txt`
    3. `pwsh -NoProfile -File scripts/run-stage6.ps1` (runs all `6` configs, verifies `LOG_SYNC_N` & `EXEC_INTEGRITY`, and rebuilds `stage-6-dashboard.html` automatically)
