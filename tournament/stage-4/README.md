# Stage 4 — Targeted Mechanism Ablation (`DONE`)

- **Status:** Done on `2026-12-12`. `9` blocks, `41` rows. `22` rows pass the gates, `10` flags cleared, `1` held, and `14` of `15` rows advance to Stage 5. Read: [dashboard](dashboard/stage-4-dashboard.html).
- **Dataset:** the Stage 3 pool, `903` windows across `11` UTC dates. It supplies `0` new out-of-sample windows.
- **Purpose & Gate:** Test only unresolved high-value interactions against the Stage 3 advancing pool, and give every `TAIL-REVIEW` row a mechanism review, before freezing candidates.
- **Subfolders:** `inputs/`, `ledger/`, `dashboard/`.
- **Plan and record:** [`PLAN.md`](PLAN.md) is the locked pre-registration, [`ledger/pre-run-record.md`](ledger/pre-run-record.md) holds the inputs, and [`ledger/results.md`](ledger/results.md) holds the read.

## Run

The run tooling lives in `scripts/`:

```powershell
# Pre-flight only. Starts nothing.
pwsh -NoProfile -File scripts/run-stage4.ps1 -DryRun

# Nine blocks in order. A finished block is never rerun.
pwsh -NoProfile -File scripts/run-stage4.ps1

# Progress in a second terminal.
pwsh -NoProfile -File scripts/watch-stage4.ps1

# Read the sheet, then check the tail and the log sums.
py -3 scripts/stage4-report.py
py -3 scripts/stage3-tailcheck.py --stage 4
```

`run-stage4.ps1` stops the run when the release binary, the pool hash, the `903`-row count, a running `poly-as.exe`, or a block directory fails a check. All stage launchers and watchers (`run-stage4/5/6.ps1`, `watch-stage3/4.ps1`) are thin wrappers over one launcher, `scripts/run-stage.ps1`; stage data lives in `scripts/stages/stage<N>.json`. The commands above are unchanged.

The latency arm passes `-LatencyMs 100` to `scripts/sweep-params.ps1`. The sweep writes that value to its manifest and rejects a resume at another value.

## Outputs

- `logs/sweeps/stage-4/<block-id>/` holds `summary.txt`, `sweep-run-record.json` and one `.jsonl` per window. Local and git-ignored.
- `logs/sweeps/stage-4/run-logs/<stamp>_<block>.log` holds the console output of each block.
- [`dashboard/paired.json`](dashboard/paired.json) is built by `py -3 scripts/stage4-paired.py --json tournament/stage-4/dashboard/paired.json`.

Stage 4 runs only in a checkout that holds `data/pristine/` and the release binary. Both are git-ignored.
