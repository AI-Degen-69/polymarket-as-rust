# Stage 2 — Holdback Validation (`NEXT / LOCKED`)

- **Status:** Ready to run (locked plan, do not tune parameters on `553w`).
- **Dataset:** `553` unseen pristine windows across `7` UTC dates (`2026-11-28`..`2026-12-02`, `2026-12-07`, `2026-12-08`), `0` overlap with Stage 1 (`350 + 553 = 903`), passed via `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt`.
- **Promoted Roster:** `49` runs (`21` Tier A confirmatory + `28` Tier B secondary) across `S2-01..S2-05`.
- **Target Output:** Promote **all** configurations that clear the locked Tier A / Tier B gates in `plan.md` (no headcount cap) across `Track A` (`Canary <= $25–$50`) and `Track B` (`Kelly $250–$1000`).

## Contents

- [`plan.md`](plan.md) — Locked Stage 2 execution contract, zero-overlap proof, risk mechanics, promotion gates, and exact sweep commands.
- [`inputs/stage1-unseen-553w.txt`](inputs/stage1-unseen-553w.txt) — Chronological `553`-window manifest list (`0` Stage 1 overlap).
- `ledger/`, `dashboard/`, `artifacts/` — Reserved for Stage 2 outputs after execution.
