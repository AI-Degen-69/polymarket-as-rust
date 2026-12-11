# Stage 3 — Full Chronological Confirmation (`PLANNED`)

- **Status:** Planned. Not started.
- **Roster (`10` configs in two groups):** **Group 1** holds the `5` Stage 2 gate qualifiers (`S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`). **Group 2** holds `5` owner-directed metric leaders (`S2-01b` `#2/5`, `S2-04d` `#4/4`, `S2-05d` `#1/1`, `S2-02b` `#1/6`, `S2-04a` `#1/2`). Group 2 is a disclosed exception to the no-`FAIL`-to-Stage-3 rule and does not replace Group 1. Roster and metric values: [../stage-2/plan.md](../stage-2/plan.md) §3.4.
- **Pre-registration:** [PLAN.md](PLAN.md) — locked `2026-12-11`. Roster, pinned pool, the seven sweep commands, gate rules and the finalist rule. No threshold change after the read.
- **Dataset:** All `903` pristine windows across `11` contiguous UTC dates (`2026-11-28` through `2026-12-08`), pinned one per line in [inputs/pristine-903w.txt](inputs/pristine-903w.txt) and passed with `-InputList`. Supplies `0` new OOS windows.
- **Pool pin (`2026-12-11`):** `data/pristine/` now holds `978` windows. The `75` windows on `2026-12-09` (`10`) and `2026-12-10` (`65`) stay out of this pool and stay untouched for Stage 6. The list holds `903` rows with `0` overlap against those `75`, and the two sets together equal `978`.
- **Purpose & Gate:** Verify unbroken chronological behavior (`G1–G6` full, `MaxDD <= 25%`, `70/30` retention `>= 50%`, continuous Kelly `Warmup -> Active` curve, `score_sweep.py`) and select `1` **Track A** + `1` **Track B** finalist.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
- **Tools:** `py -3 scripts/stage3-report.py` prints the `26`-row read sheet. `py -3 scripts/stage3-tailcheck.py` sums `net_pnl_micro` over the complete `window_end` rows, confirms the sum against the row Net, and prints the worst window against each track bound (`-$12.50` for A, `-3.5%` of bankroll for B). Both take `--dir` to run on a finished Stage 2 directory.
- **Ledger:** [ledger/pre-run-record.md](ledger/pre-run-record.md) — inputs, binary hash, checklist and result slots.
- **Dashboard:** [dashboard/index.html](dashboard/index.html) — plan, 10 named rows, all 26 rows, tracks, gates, finalist rule, checklist and pool. It fills in as the seven Stage 3 summaries appear. Rebuild with `py -3 tournament/stage-3/dashboard/build_dashboard.py`.
