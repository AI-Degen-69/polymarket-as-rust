# Stage 3 dashboard

Static page for the full chronological confirmation. It shows the locked plan, the 10 named configurations, all 26 rows with their track, the gates, the finalist rule and the pinned pool. It fills in Net, gates and verdicts as the seven Stage 3 block summaries appear.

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

The page uses the shared stage design and the shared seven-section order: gates, candidates, results, analysis, method, inputs, caveats. See [../../README.md](../../README.md#dashboard-section-order). The interface is in Hebrew and reads right to left. The style comes from [`../../dashboard.css`](../../dashboard.css), inlined at build time; the template holds only the `<style>__SHARED_CSS__</style>` placeholder.

## Rebuild

Run from the repository root:

```powershell
py -3 tournament/stage-3/dashboard/build_dashboard.py
```

It writes `data.json` and renders `stage-3-dashboard.html` from `template.html`. It takes a few seconds. It needs the local sweep logs, which are git-ignored, so the committed `stage-3-dashboard.html` is the durable record.

## Files

| File | Committed | Role |
|---|---|---|
| `stage-3-dashboard.html` | yes | The record. Values embedded |
| `template.html` | yes | Page source |
| `build_dashboard.py` | yes | Parses `summary.txt`, builds the payload, renders the page |
| `data.json` | no | Derived payload |

## Track rule

The builder computes the track from each row's parameters and its block:

- **Track A:** non-Kelly, `V_max <= $25`. Tail bound `-$12.50` per window.
- **Track B:** Kelly. Tail bound `-3.5%` of bankroll: `-$17.50` at `$500`, `-$26.25` at `$750`, `-$35.00` at `$1000`.
- **Track A reserve:** flat `$50`. Shown, never named, because the live latch rejects a canary above `$25`.
- **Diagnostic:** flat `$100` (`S2-04d`). Informs the record only.

Named roster membership comes from the `ROSTER` table in `build_dashboard.py`, which mirrors `PLAN.md` section 2.

## Reading the page

- Net is at `0%` rebate. The `3%` column is a memo and cannot turn a fail into a pass.
- A verdict reads `FAIL(Gx)` for the first gate that fails. `G5` is report-only and reads `REPORT`.
- `pending` means the row has no Stage 3 summary yet. The Stage 2 Net and verdict stay visible beside it.
- The tail bound column prints the per-window loss limit as a negative amount. The worst window is computed from the `window_end` rows in the run logs, not read from the summary, per `PLAN.md` section 6.3.
- The pre-run checklist is measured at build time. Item 1 shows FAIL on a dirty tree, so rebuild after a commit.
- The page is a record. It cannot change the ranking. The finalists are named in the stage record, not by this page.
