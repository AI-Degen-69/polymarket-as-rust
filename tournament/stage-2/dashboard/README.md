# Stage 2 results dashboard

Static page for the Stage 2 holdback validation. It reads every block's `summary.txt` and shows the 49 promoted configurations, their Net, gate rows and the first failed gate.

Counts: `18` blocks, `49` configurations (`18` Kelly-sized, `31` non-Kelly; the five Kelly blocks hold 20 rows because two `S2-01a` configurations run flat with `Bankroll=off`), `553` windows over `7` UTC dates. `0` configurations approved at `0%` and `3%` rebate.

The page opens at [index.html](index.html). Values are embedded, so it needs no server and no network.

## Run sources

The builder takes each block from the newest run that has it. It checks these folders in order:

| Blocks | Folder | Note |
|---|---|---|
| `13` non-Kelly | `logs/sweeps/stage2-win-fix/` | Win-fix rerun under the PR #213 rule. Win is current. Net and gate rows match the first run. |
| `5` Kelly | `logs/sweeps/stage2-kellyfix/` | Post-fix run on the PR #212 build. Net, Win and gate rows are current. |
| none now | `logs/sweeps/stage2/` | First run, kept as history. The page does not use it. |

All `49` rows share one `Win` rule: windows won over windows with results, zero-trade windows left out. Values sit in `48–58%`. Under the old all-window denominator they read `9–49%`.

## Rebuild

Run from the repository root:

```powershell
py -3 tournament/stage-2/dashboard/build_dashboard.py
```

It writes `data.json` and renders `index.html` from `template.html`. It takes a few seconds. It needs the local sweep logs, which are git-ignored, so the committed `index.html` is the durable record.

## Files

| File | Committed | Role |
|---|---|---|
| `index.html` | yes | The record. Values embedded |
| `template.html` | yes | Page source |
| `build_dashboard.py` | yes | Parses `summary.txt`, builds the payload, renders the page |
| `data.json` | no | Derived payload |

## Reading the page

- Net is at `0%` rebate. The `3%` column is an estimate and is not banked. Promotion reads `0%`.
- Gates read `FAIL(Gx)` for the first gate that fails: `G1` in-sample Net, `G2` out-of-sample Net, `G3` retention, `G4` max drawdown, `G5` drag and tail, `G6` neighbors.
- A single-configuration block shows `n/a` for `G6`, because there is no neighbor to compare.
- `Retention` is the out-of-sample per-window average Net divided by the in-sample per-window average Net, times 100: `(OOS Net / OOS windows) / (IS Net / IS windows) × 100`. A negative out-of-sample Net gives a retention below zero.
- `Win` counts windows won over windows with results. Zero-trade windows stay out. All rows use this rule.
