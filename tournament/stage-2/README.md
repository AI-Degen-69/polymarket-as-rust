# Stage 2 — Holdback Validation (`COMPLETE / 5 PROMOTED`)

- **Status:** `18 / 18` blocks ran on the locked `553w` pool under the amended gates (PR #219, [plan.md](plan.md) §3.3). `5` of `49` configurations clear the Tier A gates at `0%` and `3%` rebate: `S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`. All five are Kelly configurations. They advance to Stage 3.
- **Dataset:** `553` unseen pristine windows across `7` UTC dates (`2026-11-28`..`2026-12-02`, `2026-12-07`, `2026-12-08`), `0` overlap with Stage 1 (`350 + 553 = 903`), passed via `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt`.
- **Promoted Roster:** `49` runs (`21` Tier A confirmatory + `28` Tier B secondary) across `S2-01..S2-05`.
- **Dashboard:** [dashboard/stage-2-dashboard.html](dashboard/stage-2-dashboard.html) — every configuration, its Net, gates and first failed gate. Rebuild with `py -3 tournament/stage-2/dashboard/build_dashboard.py`.

## Headline results (553 windows, conservative queue, 0% rebate)

| Measure | Value |
|---|---|
| Configurations scored | `49` |
| Net > `$0` | `45 / 49` |
| Out-of-sample Net > `$0` | `43 / 49` |
| Approved at `0%` rebate | `5 / 49` |
| Approved at `3%` rebate | `5 / 49` |
| Best Net | `+$291.62` (`S2-01b` `#2/5`, Kelly `$1000`, c `0.25`, EP `0.7`, toxic spread `$0.02`) |

First failed gate across the `49`: `G3` chronological retention `18`, `G4` max drawdown `17`, `APPROVED` `5`, `G2` out-of-sample Net `3`, `G1` in-sample Net `3`, `NEEDS-OOS` `2`, `G6` neighbors `1`. The §3.3 prediction was `10` approvals (range `7–13`). The `5` approvals fall below the range, so the prediction is not met. `G6` did not become the binding gate.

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

## Gatefix rerun (PR #219, §3.3 amendment)

The `18` blocks reran into `logs/sweeps/stage2-gatefix/` under the amended gates: `G3` chronological tail per window, `G4` peak-to-trough of equity gated on `G1`, `G5` report-only. No threshold changed. Net and Win match the earlier runs.

First fail @0%: `G3` 18, `G4` 17, `APPROVED` 5, `G2` 3, `G1` 3, `NEEDS-OOS` 2, `G6` 1. The `5` approvals match the option (b) prediction (`5`, range `3–7`), not the option (a) prediction (`10`, range `7–13`).

## Advancement groups (2026-12-11)

Stage 3 replays `10` configurations in two labelled groups. See [plan.md §3.4](plan.md).

| Group | Meaning | Configurations |
|---|---|---|
| **Group 1** | Cleared the amended Tier A gates | `S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4` |
| **Group 2** | One leader per metric, owner-directed | `S2-01b` `#2/5` (Net 0%, ROI), `S2-04d` `#4/4` (Net 3%), `S2-05d` `#1/1` (Retention), `S2-02b` `#1/6` (Retain R), `S2-04a` `#1/2` (Tail gate) |

Group 2 is a disclosed exception to the no-`FAIL`-to-Stage-3 rule. It does not replace Group 1. The dashboard shows a green `G1` or blue `G2` badge on each of the `10` rows, and a group filter. Neither group has run Stage 3 yet.

## Contents

- [`plan.md`](plan.md) — locked Stage 2 execution contract, zero-overlap proof, risk mechanics, promotion gates, and exact sweep commands.
- [`inputs/stage1-unseen-553w.txt`](inputs/stage1-unseen-553w.txt) — chronological `553`-window manifest list (`0` Stage 1 overlap).
- [`dashboard/`](dashboard/stage-2-dashboard.html) — results page and its builder.
- `ledger/`, `artifacts/` — reserved for Stage 2 outputs.
