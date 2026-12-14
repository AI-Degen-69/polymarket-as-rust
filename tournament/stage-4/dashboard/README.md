# Stage 4 dashboard

Static page for the mechanism ablation. It shows the locked plan, the nine blocks, the `41` configurations, the measured rows with their Stage 3 parent, and the flag state of every `TAIL-REVIEW` row.

- **Sections:** the same seven sections as Stage 1–3, in the same order, with the shared style file.
- **Style:** [`../../dashboard.css`](../../dashboard.css), inlined by the build script.
- **Account chart:** section `05` opens with account value by window (`0..n`); the build reads per-window `window_end` tails through [`scripts/equity_series.py`](../../../scripts/equity_series.py) and verifies each series against its row Net.
- **Output:** `stage-4-dashboard.html` is the committed record. `data.json` is derived and git-ignored.
- **Archive:** `record.json` keeps the measured values, so the page rebuilds when the run logs are absent.
- **Paired interval:** `paired.json` holds the 95% interval for every Net-vs-parent figure. It is a measured record, not a value typed by hand. The tooling writes it with [`scripts/stage4-paired.py`](../../../scripts/stage4-paired.py).

## Rebuild

```powershell
py -3 tournament/stage-4/dashboard/build_dashboard.py
```

The run logs are git-ignored. Pass paths when the logs sit in another checkout:

```powershell
py -3 tournament/stage-4/dashboard/build_dashboard.py `
  --run-dir C:/path/to/logs/sweeps/stage-4 `
  --parent-dir C:/path/to/logs/sweeps/stage-3 `
  --bin C:/path/to/target/release/poly-as.exe
```

The build stops when `paired.json` is older than the run logs. It prints both times and the newer log. Add `--refresh-paired` to rebuild it from the logs in the same call. That pass reads `logs/sweeps/stage-4/` and `logs/sweeps/stage-3/`, and it takes a few minutes.

The page states `PARTIAL` until all nine blocks have a `summary.txt`. A measured row needs an `APPROVED` verdict, a positive Net, and `>= 50%` of the parent Net to read eligible.
