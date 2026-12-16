# Stage 3 dashboard

Static page for the full chronological confirmation. It shows the locked plan, the `15` approved configurations, all `26` rows with their track, the gates, the Stage 4 advancement rule, the tail flags and the pinned pool.

Section `04` lists the `15` rows that moved to Stage 4, one row per configuration, with the reason in the last column. Columns follow the shared order: identity, performance, stage gates, then the tail flag, the verdict and the reason. The frozen `DEFAULTS` row is the `S2-01a` control row. The tail bound is report-only since the `2026-12-11` amendment (PR 243): a row is never dropped for one bad window, and no finalist is named at this stage.

Status at first build: not run. `0` of `7` blocks. `26` rows in `4` tracks: `2` Track A, `17` Track B, `3` Track A reserve, `4` diagnostic.

The page opens at [stage-3-dashboard.html](stage-3-dashboard.html). Values are embedded, so it needs no server. KaTeX loads from a CDN, so a network connection is needed for the gate formulas.

## Run sources

The builder reads each block from the newest run that has it, in this order:

| Order | Folder | Note |
|---|---|---|
| 1 | `logs/sweeps/stage-3/<block>/summary.txt` | The Stage 3 run. Wins when present. |
| 2 | `logs/sweeps/stage2-gatefix/<block>/summary.txt` | Stage 2 baseline for the same 26 rows. Shown only until Stage 3 runs. |

Stage 3 values are drawn from the `CONFIG LEADERBOARD` and `STRATEGY VERIFICATION` tables. The block header supplies `V_max`, `Base` and the window count.

## Page layout

The page uses the shared stage design and the shared seven-section order: gates, candidates, method, results, analysis, inputs, caveats. See [../../README.md](../../README.md#dashboard-section-order). The interface is in Hebrew and reads right to left. The style comes from [`../../dashboard.css`](../../dashboard.css), inlined at build time; the template holds only the `<style>__SHARED_CSS__</style>` placeholder.

## Rebuild

Run from the repository root:

```powershell
py -3 tournament/stage-3/dashboard/build_dashboard.py
```

It writes `data.json` and renders `stage-3-dashboard.html` through `dashboard_page.py` (shared shell + `page.html`/`page.js`). It takes a few seconds. The sweep logs are git-ignored. When they are absent, the builder reads `record.json`, the committed row record of the `2026-12-11` read, so the page can still be rebuilt. A live build also reads per-window `window_end` tails through `scripts/equity_series.py` for the section `05` account-value chart (every series verified against its row Net) and refreshes the `record.json` rows, so an archive rebuild keeps the chart. `--logs-dir`, `--data-dir` and `--bin` point the inputs at another checkout.

## Recorded vs measured

The page states its data source in the header chip and in section 06. Each checklist row carries a `נמדד בבנייה` (measured at build) or `נרשם בקריאה` (recorded in the read) badge.

| Fact | Live build (logs present) | Archive build (`record.json`) |
|---|---|---|
| Row Net, gates, verdicts | Measured from `summary.txt` | Recorded |
| Worst window and tail flag | Recorded from `ledger/results.md` §3, then compared | Same |
| Checklist items 1–5 | Measured at build time | Recorded from the read |
| Checklist items 6–7 | Measured at build time | Measured at build time |
| Pool counts, binary hash, commit ids | Measured at build time | Recorded from the read |

The archive fallback exists because the logs are not in Git. It never upgrades a recorded value to a measured one.

## Files

| File | Committed | Role |
|---|---|---|
| `stage-3-dashboard.html` | yes | The record. Values embedded |
| `page.html` + `page.js` | yes | Stage copy blocks + stage script (shared shell: `../../dashboard-page.html`) |
| `build_dashboard.py` | yes | Parses `summary.txt`, builds the payload, renders the page |
| `record.json` | yes | Row record of the `2026-12-11` read, used when the logs are absent |
| `data.json` | no | Derived payload |

## Track rule

The builder computes the track from each row's parameters and its block:

- **Track A:** non-Kelly, `V_max <= $25`. Tail report bound `-$12.50` per window.
- **Track B:** Kelly. Tail report bound `-3.5%` of bankroll: `-$17.50` at `$500`, `-$26.25` at `$750`, `-$35.00` at `$1000`.
- **Track A reserve:** flat `$50`. Shown as context. It does not fit the live canary cap of `$25`.
- **Diagnostic:** flat `$100` (`S2-04d`). Informs the record only.

The track sets the tail report bound. It does not create a winner. Every `APPROVED` row advances, with no headcount cap.

Named roster membership comes from the `ROSTER` table in `build_dashboard.py`, which mirrors `PLAN.md` section 2.

## Reading the page

- Net is at `0%` rebate. The `3%` column is a memo and cannot turn a fail into a pass.
- A verdict reads `FAIL(Gx)` for the first gate that fails. `G5` is report-only and reads `REPORT`.
- `pending` means the row has no Stage 3 summary yet. The Stage 2 Net and verdict stay visible beside it.
- The worst-window column prints the recorded worst single window from `ledger/results.md` section 3. The `TAIL-REVIEW` column compares it with the track bound. A breach is a report flag, not a fail.
- Each checklist row shows its source. In an archive build, items 1–5 are the recorded run values, not the values of this checkout. Items 6–7 are always measured at build time.
- The page is a record. It cannot change the pool. Every `APPROVED` row advances. One candidate is frozen only before Stage 6, by the pre-registered freeze rule, not by Net.
