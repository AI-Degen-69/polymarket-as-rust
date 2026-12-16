# Stage 1 Split A dashboard

Static page for the Stage 1 Split A parameter tournament. It scores every configuration in the directional ledger against the `DEFAULTS` baseline.

Counts: `43` sweeps (`S1-01` to `S1-43`), `425` matched configuration rows, `0` unmatched.

The page opens at [stage-1-dashboard.html](stage-1-dashboard.html). It needs no server and no Python, because every value is embedded in the HTML. KaTeX loads from a CDN, so a network connection is needed for the gate formulas.

## Rebuild

Run from the repository root. `drawdown.py` runs first, because `build_data.py` reads its output.

```powershell
py -3 tournament/stage-1/dashboard/drawdown.py
py -3 tournament/stage-1/dashboard/build_data.py
```

`drawdown.py` reads the `summary` event at the tail of every replay jsonl and prints `sweeps N | matched N | unmatched N`. It takes about four minutes, because it reads every replay file under the sweep root. Without it, `build_data.py` still renders the page, but `MaxDD`, `ROMAD` and the section `05` account-value series stay empty. The replay jsonls were cleaned after the Stage 1 runs, so a rebuild today matches `0` sweeps and the chart shows its empty state; with logs present the chart fills from the same cache.

`build_data.py` takes seconds. It writes `data.json` and renders `stage-1-dashboard.html` through `dashboard_page.py` (shared shell `../../dashboard-page.html` + `page.html`/`page.js`).

Both scripts find the ledger at `logs/sweeps/stage1/`. Set `STAGE1_LEDGER_DIR` to point at another sweep root.

## Files

| File | Committed | Role |
|---|---|---|
| `stage-1-dashboard.html` | yes | The record. Values embedded, so the page reads with no rebuild |
| `page.html` + `page.js` | yes | Stage copy blocks + stage script (shared shell: `../../dashboard-page.html`) |
| `drawdown.py` | yes | Max drawdown and ROMAD from replay settle events |
| `build_data.py` | yes | Builds the payload and renders the page |
| `data.json` | no | Derived payload |
| `drawdown.json` | no | Derived drawdown cache |

## Why the two JSON files stay git-ignored

`data.json` and `drawdown.json` are outputs, not inputs. Every number in them is recomputed from the ledger and the replay logs.

Committing them would duplicate `stage-1-dashboard.html`, add roughly `217` KB of churn to every rebuild, and let a stale copy drift from the ledger hash that the page records.

`stage-1-dashboard.html` keeps the result readable without a rebuild. A full rebuild needs the local sweep logs under `logs/sweeps/stage1/`, and those logs are not tracked. The committed page is therefore the durable reference.

## Page layout

The three KPI cards read stage-level counts only: configurations measured, configurations that passed the stage, and the pass rate. `80` of the `425` rows pass the stage filter, across `22` of `43` sweeps, so the pass rate is `18.8%`. Those sweeps supplied the `49` runs that went to Stage 2 (`21` Tier A + `28` Tier B), and the second card prints that count. Round counts and per-row statistics stay out of the KPI row.

Section `04` lists every configuration that passed, one row per configuration, with the reason in the last column. The section heading prints the same count as the KPI card. The frozen `DEFAULTS` row holds the median of the `22` sweep baselines, because each sweep measures against its own baseline. The `bucket` filter in the full table shows the material rows.

`MaxDD` and `ROMAD` need `drawdown.json`. When that cache is missing at build time, the page hides both columns and the second toggle mode in section `05` shows the sweep's median `Δ/w`. Section `05` lays four charts in two columns.

The page uses the shared stage design and the shared seven-section order: gates, candidates, method, results, analysis, inputs, caveats. See [../../README.md](../../README.md#dashboard-section-order). The interface is in Hebrew and reads right to left, as in the Stage 2 and Stage 3 dashboards. The page reads one sweep layer at a time in section 05.

The style comes from [`../../dashboard.css`](../../dashboard.css), inlined at build time. The shared shell holds a `<style>__SHARED_CSS__</style>` placeholder and no local CSS.

## Reading the page

The page shows no win rate. Its percentage columns are `ROI` and `ROI−Base`. `ROI` is total net PnL divided by total deployed dollars. It is dollar-weighted, so a window with a cent of fills carries little weight. Its effect is not zero, so a tiny fill can still change the ratio. The ledger still stores a `win_pct` per config, copied from each sweep's `Win` cell. Rows from sweeps run before PR #213 keep the old all-window denominator, so do not read `win_pct` as the current win rate. The page script does not use the field.

The `Tail vs Baseline` column pairs the config's tail percentage with its signed `pp` change against the sweep baseline. Green means a smaller tail. Red means a larger tail. Grey means a change under `0.05pp`.

ROMAD appears in two forms. `Net0 ÷ MaxDD($)` fits flat betting. `(Net0 ÷ B0) ÷ MaxDD%` fits bankroll-scaled sizing, and it shows a dash for configs with no bankroll.
