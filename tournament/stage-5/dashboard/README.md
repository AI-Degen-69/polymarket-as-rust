# Stage 5 dashboard

Static page for the Twin-2 latency freeze. It shows the locked rule, the `9` frozen configurations, every cell at `40 / 100 / 250 ms`, the `F0–F6` checks, and the freeze decision.

- **Sections:** the same seven sections as Stage 1–4, in the same order.
- **Style:** [`../../dashboard.css`](../../dashboard.css), inlined by [build_dashboard.py](build_dashboard.py).
- **Output:** `stage-5-dashboard.html` is the committed record. `data.json` is derived and git-ignored.
- **Source:** [`scripts/stage5-report.py`](../../../scripts/stage5-report.py) writes `data.json` from the six `summary.txt` files and the window logs.

## Rebuild

```powershell
py -3 scripts/stage5-report.py --json tournament/stage-5/dashboard/data.json
py -3 tournament/stage-5/dashboard/build_dashboard.py
```

`--refresh` runs the report first:

```powershell
py -3 tournament/stage-5/dashboard/build_dashboard.py --refresh
```

The report reads every `window_end` row. It checks the sum against the summary Net, sums the settlement and fee components, and bootstraps the `100 ms` Net. It exits with code `1` when a row is void.

The page prints `PARTIAL` when fewer than `9` cells exist or when any window log is void.
