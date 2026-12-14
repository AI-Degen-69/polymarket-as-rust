# Stage 6 — Pre-Registered Clean OOS (`PLANNED / NEEDS FRESH DATA`)

- **Status:** Planned (requires `>= 300` virgin pristine windows across `>= 3` UTC dates. A virgin window has not been seen, replayed, or used for selection by any configuration, stage, or sweep, regardless of capture date relative to the Stage 5 freeze. Operator amendment `2026-12-13`: virginity replaces the earlier capture-after-freeze condition.)
- **Purpose & Gate:** Single-shot pre-registered evaluation (`NET_0_USD > $0`, `DAY_CI95_LO_USD_W > $0/w` at `40` and `100 ms`, `MAX_DD_PCT <= 25%`, `LOG_SYNC_N` window integrity, `0` failed flattens / diffs). `WorstWin` is reported beside `NET_0_USD` only and never blocks (retired `G7`; operator amendment `2026-12-14`). The `100 ms` retention ratio is retired (`2026-12-13`); it reads as context only.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
