# Stage 5 — Candidate Freeze & Delay Envelope (`5 / 20 / 40 / 60 ms`)

- **Status:** `LOCKED` (`2026-12-14`) — ready to run via `pwsh -NoProfile -File scripts/run-stage5.ps1`.
- **Pre-registration:** [`PLAN.md`](PLAN.md).
- **Dashboard:** [`dashboard/stage-5-dashboard.html`](dashboard/stage-5-dashboard.html) (rebuild with `py -3 tournament/stage-5/dashboard/build_dashboard.py`).
- **Scope (`903w` pinned pool, `0` virgin windows touched):**
  - `13` unique Track B Kelly configurations (`12` unique from Stage 4's `14` eligible rows + operator-approved `46-b` / `63-b` carry-in), organized into `4` grids (`14` rows per delay, including `65-b == 66-c` determinism check).
  - `12` blocks (`71`–`82`, `42` runs): **Phase 5A** `Ireland delay (20 ms)` (`71`–`74`), **Phase 5B** `London delay (5 ms)` (`75`–`78`), **Phase 5C** `Stress (60 ms)` (`79`–`82`), anchored against Stage 4's verified `40 ms` runs.
- **Active gate rules (`2026-12-14`):** `9` blocking conditions (`MIN_SAMPLE_N`, `LOG_SYNC_N`, `IS_NET_0_USD`, `OOS_NET_0_USD`, `NET_0_USD @ 5/20/40/60ms`, `DAY_CI95_LO_USD_W @ 20/40ms`, `CHRON_RET_PCT`, `MAX_DD_PCT @ 20/40/60ms`, `NBR_PCT`). `G5` (`Drag/Tail`) and `G7` (`WorstWin`) are report-only diagnostics.
- **Deferred until after Stage 6 passes:** Linux ARM64 build and 24-hour AWS `eu-west-1` probe.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
