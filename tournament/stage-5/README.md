# Stage 5 — Delay Envelope (`5 / 20 / 40 / 60 ms`) & Benchmark Comparison

- **Status:** `READ COMPLETE` (`2026-12-14`) — `15/15` blocks (`48/48` rows) measured; freeze decision open for operator approval.
- **Pre-registration:** [`PLAN.md`](PLAN.md).
- **Results ledger:** [`ledger/results.md`](ledger/results.md).
- **Dashboard:** [`dashboard/stage-5-dashboard.html`](dashboard/stage-5-dashboard.html) (rebuild with `py -3 tournament/stage-5/dashboard/build_dashboard.py`).
- **Scope (`903w` pinned pool, `0` virgin windows touched):**
  - `13` unique Track B Kelly configurations (`12` unique from Stage 4's `14` eligible rows + operator-approved `46-b` / `63-b` carry-in) **plus `2` Benchmark controls** (`DEFAULTS.json` `44-c` + `Flat EP=0.7` `44-a`), organized into `5` blocks (`16` rows per delay, including `65-b == 66-c` determinism check).
  - `15` blocks (`71`–`85`, `48` runs): **Phase 5A** `Ireland delay (20 ms)` (`71`–`75`), **Phase 5B** `London delay (5 ms)` (`76`–`80`), **Phase 5C** `Stress (60 ms)` (`81`–`85`), anchored against Stage 4's verified `40 ms` runs.
- **Active gate rules (`2026-12-14`):** `9` blocking conditions (`MIN_SAMPLE_N`, `LOG_SYNC_N`, `IS_NET_0_USD`, `OOS_NET_0_USD`, `NET_0_USD @ 5/20/40/60ms`, `DAY_CI95_LO_USD_W @ 20/40ms`, `CHRON_RET_PCT`, `MAX_DD_PCT @ 20/40/60ms`, `NBR_PCT`). `G5` (`Drag/Tail`) and `G7` (`WorstWin`) are report-only diagnostics.
- **Freeze decision:** Open until after Stage 5 results are reviewed by the operator.
- **Deferred until after Stage 6 passes:** Linux ARM64 build and 24-hour AWS `eu-west-1` probe.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
