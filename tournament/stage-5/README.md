# Stage 5 — Candidate Freeze & Dual-Track `Twin 2` (`PLAN LOCKED`)

- **Status:** Plan locked `2026-12-13`. Not run. `G5` fails on all `7` candidate settings, so the settlement read comes before any replay.
- **Dataset:** the `903`-window Stage 3 pool at `40 / 100 / 250 ms` (`--latency-ms`). The `75` windows of `2026-12-09` and `2026-12-10` stay sealed for Stage 6.
- **Candidates:** `11` Stage 4 rows, `7` unique settings. See [PLAN.md](PLAN.md) §2.
- **Purpose & Gate:** Freeze the Track A and Track B settings and the commit hash. A setting freezes only when it holds the worst-window bound (`G7`), the drag and tail caps (`G5`, `30% / 50%`), window integrity, and a day-clustered `95%` lower bound on `Net` above zero at `40 ms` and `100 ms`. The parent-retention ratio is not read.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.

## Why `903` and not `988`

The `988` figure is the Stage 0 pristine count. This stage reads the `903`-window pool, because Stage 4 `PLAN.md` §3 seals the `75` windows of `2026-12-09` and `2026-12-10` for Stage 6. No stage replays a sealed window.

## Plan and record

- [`PLAN.md`](PLAN.md) is the locked pre-registration: the candidate set, the three decisions, the freeze rule and the run order.
- `ledger/` holds the pre-run record and the read.
- The three decisions close the open items in [Stage 4 results §8](../stage-4/ledger/results.md).
