# Stage 5 — Not Started

- **Status:** Not started (the unexecuted `2026-12-13` draft plan was removed on `2026-12-14` so Stage 5 begins from a clean slate).
- **Inputs from Stage 4 (`14` eligible configurations, `903w` pool):**
  - **Cap `$100` Kelly arm (`7` eligible):** `62-b` (`62-cap100-anchor`), `63-a`, `63-c`, `63-d`, `63-e` (`63-cap100-ktoxic`), `64-c`, `64-d` (`64-cap100-scale`).
  - **Toxic-neighbor arm (`7` eligible):** `65-a`, `65-b`, `65-c` (`65-ep08-toxic`), `66-a`, `66-b`, `66-c`, `66-d` (`66-tox20-scale`).
- **Active gate rules (`2026-12-14`):** `G5` (drag/tail) and `G7` (worst single window) are report-only diagnostics and do not block. The parent-retention ratio and `100 ms` latency-retention ratio are retired.
- **Verified cloud hosting context (`2026-12-14`):** AWS `eu-west-1` (Dublin, Ireland) passed the 5-minute paired latency smoke test (`11.7 ms` CLOB WS / `22.2 ms` CLOB REST p50; see [docs/aws-eu-west-1-latency-feasibility.md](../../docs/aws-eu-west-1-latency-feasibility.md)).
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
