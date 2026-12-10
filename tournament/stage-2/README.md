# Stage 2 — Holdback Validation (`COMPLETE / NO PROMOTIONS`)

- **Status:** `18 / 18` blocks ran on the locked `553w` pool. `0` of `49` configurations clear the Tier A gates at `0%` and `3%` rebate. No configuration advances to Stage 3.
- **Dataset:** `553` unseen pristine windows across `7` UTC dates (`2026-11-28`..`2026-12-02`, `2026-12-07`, `2026-12-08`), `0` overlap with Stage 1 (`350 + 553 = 903`), passed via `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt`.
- **Promoted Roster:** `49` runs (`21` Tier A confirmatory + `28` Tier B secondary) across `S2-01..S2-05`.
- **Dashboard:** [dashboard/index.html](dashboard/index.html) — every configuration, its Net, gates and first failed gate. Rebuild with `py -3 tournament/stage-2/dashboard/build_dashboard.py`.

## Headline results (553 windows, conservative queue, 0% rebate)

| Measure | Value |
|---|---|
| Configurations scored | `49` |
| Net > `$0` | `45 / 49` |
| Out-of-sample Net > `$0` | `31 / 49` |
| Approved at `0%` rebate | `0 / 49` |
| Approved at `3%` rebate | `0 / 49` |
| Best Net | `+$291.62` (`S2-01b` `#2/5`, Kelly `$1000`, c `0.25`, EP `0.7`, toxic spread `$0.03`) |

First failed gate across the `49`: `G2` out-of-sample Net `17`, `G4` max drawdown `17`, `G5` drag/tail `6`, `G3` retention `5`, `G1` in-sample Net `4`.

## Kelly fix rerun (PR #212)

The first Kelly run stopped at `100` observed cycles with `f_eff_star = 0.0`: zero edge gave `V_max = 0`, so no quotes filled and the estimator never recalibrated. `17 / 18` Kelly configurations froze. The fix adds a probe floor (`min_f_eff = 0.05`), shrinks `f_eff*` toward `warmup_f_eff` with a `100`-window prior, and caps each step at `0.25`.

All `18` Kelly configurations now pass `100` windows and hold `f_eff` between `0.167` and `0.832`. Best per Kelly block:

| Block | Best config | Net 0% | Old run, same config |
|---|---|---|---|
| `S2-01a` | `#2/4` | `+$47.53` | `-$28.19` |
| `S2-01b` | `#2/5` | `+$291.62` | `+$387.55` |
| `S2-02a` | `#2/4` (cap `$100`) | `+$103.41` | `+$18.54` |
| `S2-02b` | `#5/6` (`$1000`, c `0.25`) | `+$33.03` | `+$32.42` |
| `S2-02c` | `#1/1` (`$250`, c `0.35`) | `+$11.85` | not run |

`S2-01b` is lower than the old run because the only old configuration that escaped the freeze traded larger before the shrink and step cap took effect. That is the expected result of the fix.

## Win-fix rerun (PR #213)

The first non-Kelly run started before PR #213 changed the `Win` column denominator. The `13` blocks reran into `logs/sweeps/stage2-win-fix/` with the same arguments. Net, gate rows and verdicts did not move. Only `Win` changed, from `9–49%` to `48–58%`. No gate reads `Win`.

All `49` rows now use the PR #213 rule. The builder prefers `stage2-win-fix` when a block exists there, then `stage2-kellyfix`, then `stage2`.

## Contents

- [`plan.md`](plan.md) — locked Stage 2 execution contract, zero-overlap proof, risk mechanics, promotion gates, and exact sweep commands.
- [`inputs/stage1-unseen-553w.txt`](inputs/stage1-unseen-553w.txt) — chronological `553`-window manifest list (`0` Stage 1 overlap).
- [`dashboard/`](dashboard/index.html) — results page and its builder.
- `ledger/`, `artifacts/` — reserved for Stage 2 outputs.
