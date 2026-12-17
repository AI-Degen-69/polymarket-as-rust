# Stage 6 — Pre-Registered Clean Virgin OOS (`LOCKED — POOL FROZEN 321w / 9d · READY TO RUN`)

- **Status:** `LOCKED (Amendment 1, 2026-12-15)` — pre-registration locked in [`PLAN.md`](PLAN.md). Virgin pool frozen on `2026-12-17` at [`inputs/pristine-virgin-oos.txt`](inputs/pristine-virgin-oos.txt): **`321 / 300` virgin windows across `9` UTC dates** (`0` overlap, `SHA-256` `5488B1C75B1B94E9C228F2F1A47AAD95224F4747E91D16F5629B667A5FFA0F44`). Ready to run.
- **Frozen Roster (`2` Track B Kelly + `1` Control):**
  - **Primary (`Cap $300`):** `65-b` — Kelly `$1000`, `c = 0.25`, `Cap = $300`, `EP = 0.8`, `Tox = $0.02`.
  - **Conservative Co-Finalist (`Cap $100`):** `46-b` — Kelly `$1000`, `c = 0.25`, `Cap = $100`, `EP = 0.7`, `Tox = $0.02`, `AdmitCxl = false`.
  - **Benchmark Control (Diagnostic):** `44-c` (`DEFAULTS.json`) — Flat `$50`, `EP = 0.8`, `Tox = off`.
- **Canonical Blocks (`86`–`89`):** Primary gated arm **`Ireland delay (20 ms)`** (`86-oos-ie20-cand`, `87-oos-ie20-bench`) + co-location arm **`London delay (5 ms)`** (`88-oos-lon5-cand`, `89-oos-lon5-bench`).
- **Naming:** the candidate ID (`65-b`, `46-b`, `44-c`) is the identity in every report and in launcher output. `86-a`–`89-a` are run slots that map to the physical run directories; see [`../README.md`](../README.md) §Block and configuration IDs.
- **Virgin Pool Floor:** `>= 300` virgin pristine `5m` windows across **`>= 7` distinct UTC dates** (`0` overlap with `pristine-903w.txt` / Stages `1–5` / `data/holdout-sealed/`).
- **Blocking Gates (`7`, `AND`, Zero Waiver):** `VIRGIN_POOL_OK`, `LOG_SYNC_N`, `EXEC_INTEGRITY`, `NET_0_USD > $0`, `BLOCK_BOOT_POS_PCT >= 60.0%` (`~25w` equal chronological blocks, `10,000` resamples), `MAX_DD_PCT <= 25%`, `BEATS_BENCH_NET`. `BLOCK_CI95_LO`, legacy `DAY_CI95_LO`, `Markout 1s/5s`, `WorstWin` (`G7`), and `Drag/Tail` (`G5`) are report-only diagnostics.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
- **Launcher & Dashboard:**
  - Pre-run / live dashboard: [`dashboard/stage-6-dashboard.html`](dashboard/stage-6-dashboard.html) (rebuilt by [`dashboard/build_dashboard.py`](dashboard/build_dashboard.py))
  - Single-command launcher: [`../../scripts/run-stage6.ps1`](../../scripts/run-stage6.ps1) (thin wrapper over [`../../scripts/run-stage.ps1`](../../scripts/run-stage.ps1); stage data in [`../../scripts/stages/stage6.json`](../../scripts/stages/stage6.json), thresholds in `gates.json`)
  - Current run (pool already frozen):
    1. `pwsh -NoProfile -File scripts/run-stage6.ps1 -PoolSha256 5488B1C75B1B94E9C228F2F1A47AAD95224F4747E91D16F5629B667A5FFA0F44` (runs all `6` configs, verifies `LOG_SYNC_N` & `EXEC_INTEGRITY`, and rebuilds `stage-6-dashboard.html` automatically)
    2. Add `-DryRun` to preview the `6` blocks and `1,926` window replays without running them
