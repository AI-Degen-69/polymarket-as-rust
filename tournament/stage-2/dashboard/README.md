# Stage 2 results dashboard

Static page for the Stage 2 holdback validation. It reads every block's `summary.txt` and shows the 49 promoted configurations, their Net, gate rows and the first failed gate.

Counts: `18` blocks, `49` configurations (`18` Kelly-sized, `31` non-Kelly; the five Kelly blocks hold 20 rows because two `S2-01a` configurations run flat with `Bankroll=off`), `553` windows over `7` UTC dates. `5` configurations approved at `0%` and `3%` rebate under the amended gates: `S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`.

The page opens at [stage-2-dashboard.html](stage-2-dashboard.html). Values are embedded, so it needs no server. KaTeX loads from a CDN, so a network connection is needed for the gate formulas.

## Run sources

The builder takes each block from the newest run that has it. It checks these folders in order:

| Blocks | Folder | Note |
|---|---|---|
| `18` | `logs/sweeps/stage2-gatefix/` | Rerun under the amended gates (PR #219, plan.md §3.3). Net and Win match the earlier runs. Gate rows and verdicts are the amended-gate readings. |
| `0` now | `logs/sweeps/stage2-win-fix/` | Win-fix rerun under the PR #213 rule. Superseded by the gatefix rerun. |
| `0` now | `logs/sweeps/stage2-kellyfix/` | Post-fix run on the PR #212 build. Superseded by the gatefix rerun. |
| none now | `logs/sweeps/stage2/` | First run, kept as history. The page does not use it. |

All `49` rows share one `Win` rule: windows won over windows with results, zero-trade windows left out. Values sit in `48–58%`. Under the old all-window denominator they read `9–49%`.

## Page layout

The page uses the shared stage design and the shared seven-section order: gates, candidates, method, results, analysis, inputs, caveats. See [../../README.md](../../README.md#dashboard-section-order). The interface is in Hebrew and reads right to left. The style comes from [`../../dashboard.css`](../../dashboard.css), inlined at build time; the template holds only the `<style>__SHARED_CSS__</style>` placeholder.

## Rebuild

Run from the repository root:

```powershell
py -3 tournament/stage-2/dashboard/build_dashboard.py
```

It writes `data.json` and renders `stage-2-dashboard.html` through `dashboard_page.py` (shared shell + `page.html`/`page.js`). It takes a few seconds. It needs the local sweep logs, which are git-ignored, so the committed `stage-2-dashboard.html` is the durable record. The build also reads per-window `window_end` tails through `scripts/equity_series.py` for the section `05` account-value chart (every series verified against its row Net). `--logs-dir` points the summary and log roots at another checkout.

## Files

| File | Committed | Role |
|---|---|---|
| `stage-2-dashboard.html` | yes | The record. Values embedded |
| `page.html` + `page.js` | yes | Stage copy blocks + stage script (shared shell: `../../dashboard-page.html`) |
| `build_dashboard.py` | yes | Parses `summary.txt`, builds the payload, renders the page |
| `data.json` | no | Derived payload |

## Advancement groups

Section `04` lists the `10` rows that moved to Stage 3, one row per configuration, with the reason in the last column. Columns follow the shared order: identity, performance, stage gates, then the verdict and the reason. The frozen `DEFAULTS` row is the `S2-01a` control row.

The page labels `10` rows for Stage 3. A green `G1` badge marks the `5` configurations that cleared the amended Tier A gates. A blue `G2` badge marks the `5` owner-directed metric leaders (Net 0%, Net 3%, ROI, Retention, Retain R, Tail gate). Use the **All groups** filter to show one set. The roster and values live in [../plan.md](../plan.md) §3.4. The badges come from the `GROUP1` and `GROUP2` tables in `build_dashboard.py`.

## Reading the page

- Net is at `0%` rebate. The `3%` column is an estimate and is not banked. Promotion reads `0%`.
- Gates read `FAIL(Gx)` for the first gate that fails: `G1` in-sample Net, `G2` out-of-sample Net (random-split median), `G3` chronological-tail retention per window, `G4` max drawdown of peak equity (needs G1), `G5` drag and tail (report-only), `G6` neighbors.
- A single-configuration block shows `n/a` for `G6`, because there is no neighbor to compare.
- `Retention (G3)` uses time order only: `(late Net / 166) / (early Net / 387) × 100`, where early is the first 387 windows in time order and late is the last 166. It is not Out sample / In sample. The early and late profit per window sit under Retention in each row. Values solve from Net and Retention for the gatefix run. Newer runs with SPLIT DIAGNOSTICS supply exact totals.
- `In sample` and `Out sample` use the random 70/30 split (387w / 166w, shuffled, median repeat). They feed G1 and G2. Do not divide them to check Retention.
- `Retain R` is the random-split median retention, a G2 diagnostic. A negative late Net gives a retention below zero.
- Colors: green = good, amber = ok, red = bad. Retention and Retain R: good >=100%, ok 50-99%, bad <50%. Drag: good <=30%, ok 31-50%, bad >50%. Tail: good <=50%, ok 51-80%, bad >80%. Nbr: good >=60%, ok 50-59%, bad <50%, grey for n/a.
- `Win` counts windows won over windows with results. Zero-trade windows stay out. All rows use this rule.
