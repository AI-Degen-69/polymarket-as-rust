# Boundary sweep rerun: scoring and comparison

Runbook for the `9`-config grid once a sweep finishes. It fixes the two baselines in writing, so nobody re-derives them from the report.

Weights are fixed in [../scripts/score_sweep.py](../../scripts/score_sweep.py): A profit `25%`, B out-of-sample `30%`, C risk `25%`, D robustness `20%`.

## Assumptions

1. The run scored the same grid: `MaxEntryPrices 0.60,0.65,0.70` x `EntryCutoffs 90,105,120`, `Tier1HedgeTriggers off`, `QueueDecay conservative`. A different grid makes the normalised scores incomparable.
2. Scores are normalised across the configs **inside** the run. Compare rank order and gaps, not absolute values, against the baseline.
3. The `769`-window pool and the `226`-window baseline sample are disjoint. The overlap is `0` windows, checked in §4. If a later export backfills those captures, the rerun becomes a superset and stops being independent evidence.

Full knob surface, with bounds and defaults: [sweep-param-reference.md](sweep-param-reference.md).

## 1. Confirm the sweep is done

```powershell
Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'" | Select-Object ProcessId, ExecutablePath
```

No output means no sweep process holds the release binary. Do not score while a capture writes to `logs/sweeps/`.

## 2. Find the run directory

```powershell
Get-ChildItem logs/sweeps -Directory | Sort-Object LastWriteTime | Select-Object -Last 3 Name, LastWriteTime
```

Multi-capture runs are named `<DD-MM_HH-MM-SSZ>_9runs_<M>caps-<W>w`. `<W>` is the total window count and should read `769`. Single-capture runs end in the capture stem instead. Score the directory that holds `summary.txt`, never a capture subfolder.

```powershell
Get-ChildItem logs/sweeps/<run-dir> | Select-Object Name
```

Expect `summary.txt` plus one folder per capture. Each capture folder must hold nine `*.log` files, one per config.

## 3. Score the run

```powershell
python scripts/score_sweep.py logs/sweeps/<run-dir> --json logs/sweeps/<run-dir>/score.json
```

- Exit `0`: scored. Any other exit: read the message and stop.
- `missing <sweep>/summary.txt` means the wrong directory.
- `integrity failure: <config>: capture nets sum to $X, summary says $Y` means a partial or mixed run. Rescore nothing. Inspect the run.
- `integrity failure: <config>: capture nets sum to $0.00` means the log labels moved under the scorer. Current logs print `EPOCH ROLLOVER   |` with padding and `Net P&L (no reb)`. Older logs print `Net (0% reb)` and `Notional $`. `scripts/score_sweep.py` accepts both wordings. Any other mismatch means a partial or mixed run.

Read the table top to bottom. Columns are `Rk`, `Config`, `(px/cut)`, `A`, `B`, `C`, `D`, `Weighted`, `Equal`, `Net0`. Rows are sorted by `Weighted`.

## 4. Baseline to compare against

Published ranking, `226` windows, `20` captures, binary before the `Cap#20` timing fix ([boundary-sweep-selection-report.md](../strategy-research/boundary-sweep-selection-report.md) §3.5):

| Metric | `#6/9` `0.65/120` | `#3/9` `0.60/120` | Gap (higher is `0.65/120`) |
| :--- | ---: | ---: | ---: |
| A profit | `81.5` | `91.2` | `-9.7` |
| B out-of-sample | `79.8` | `79.6` | `+0.2` |
| C risk | `79.5` | `75.1` | `+4.4` |
| D robustness | `78.4` | `61.5` | `+16.9` |
| Weighted | `79.9` | `77.7` | `+2.2` |
| Equal-weight | `79.8` | `76.8` | `+3.0` |

**Correction to the working shorthand.** `79.9` and `77.7` are weighted totals, not dimension B. Dimension B was near-tied at `79.8` vs `79.6`. The `2.2`-point margin came almost entirely from dimension D, a `16.9`-point robustness gap.

**Scorer-calibrated baseline.** Re-scoring the published run with `score_sweep.py` gives `79.77` for `0.65/120` and `78.04` for `0.60/120`. So the same-method margin is `1.73`, not `2.2`. Compare a new run's margin against `1.73` when the scorer produced both numbers.

**Independence check (verified `2026-12-06`).** The baseline `20` captures run `22-11_10-10-00Z` to `25-11_12-50-01Z` ([../scripts/dev_captures_manifest.json](../../scripts/dev_captures_manifest.json)), `226` windows. The pristine manifest holds `63` captures across `2026-11-28` to `2026-12-06`. It holds `0` windows before `2026-11-28 04:25` and no capture from `21-11` to `27-11`. That includes the `26-11_00-50-00Z` capture behind the `241`-window revalidation. So the rerun adds new UTC dates instead of resampling the selection set.

Reproduce from the checkout that holds `data/pristine/`:

```powershell
python -c "import json,re; m=json.load(open('data/pristine/manifest.json'))['windows_by_slug']; print(len(m), min(w['utc_date'] for w in m.values()), sum(1 for w in m.values() if re.match(r'^2[1-7]-11_', w['source_capture_id'])))"
```

Expected output: `769 2026-11-28 0`. The last number counts windows sourced from `21`-`27` November captures. Any value above `0` means the samples overlap. Recheck after every pool export, because an export can add old captures.

## 5. Comparison steps

Run these in order. Each one has an explicit reading.

1. **Rank order.** Read the `Rk` column. Baseline order of the three `120s` configs: `0.65/120`, `0.60/120`, `0.70/120`. A different top three is a reversal, not noise. The scorer allowed one swap, `#4`/`#5`, inside `1.2` points. It did not move the top three.
2. **Winner.** `0.65/120` must hold `Rk 1`. If `0.60/120` takes `Rk 1`, the promotion has no support on the wider sample.
3. **Weighted margin.** Subtract the `Weighted` of `0.60/120` from that of `0.65/120`. Compare with `1.73`. A margin at or above `1.5` keeps the baseline. A margin below `1.0` means the promotion rests on less than one point.
4. **Dimension B, per config.** Read `B` for `0.65/120` and `B` for `0.60/120`. Baseline `79.8` and `79.6`. Treat a gap under `2.0` in either direction as a tie. If `0.60/120` now leads `B` by more than `2.0`, the out-of-sample case for `0.65` weakens.
5. **Dimension D.** Baseline gap `+16.9` for `0.65/120`. This is the margin's source. A D gap below `10` while B stays tied removes the reason `0.65/120` won.
6. **Dimension A.** Baseline `91.2` for `0.60/120` against `81.5` for `0.65/120`. Confirm `0.60/120` still leads A. If it does not, the wider sample changed the profit profile, and step 3 needs a fresh explanation.
7. **Sample power.** Read the capture and fill totals from `summary.txt`. Baseline fills were `336`, under the `400`-window bar. Confirm the rerun clears the bar before treating a verdict as powered.

## 6. Decision rule

| Observation | Reading |
| :--- | :--- |
| Same top three, weighted margin `>= 1.5`, D gap `>= 10` | Baseline confirmed on the wider sample |
| Same top three, weighted margin `< 1.0` | Baseline holds, margin too thin to defend |
| Same top three, D gap `< 10` with B tied | Promotion unsupported. Escalate before any change |
| `0.60/120` first | Reversal. Stop and report. Do not change `DEFAULTS.json` |

Any row that changes the promoted baseline is a strategy decision. Report it. Do not merge a defaults change without the owner's approval.

## 7. Record the result

Write the scored table and the seven readings into `PROJECT_STATE.md` §3 under *Provisional baseline and frozen candidate* as an observation, with the run directory name and the `score.json` path. Link the run directory, not the whole `logs/` tree.

## Limits

- Independence rests on the disjoint pool above. It does not hold for a pool that backfills the November captures.
- The score normalises inside the run, so absolute values shift between runs. Rank and gaps survive, values do not.
- The scorer reproduced the published run to `0.13` on the winner and `0.34` on the runner-up, but `1.06` on third place. The residual came from counting active windows in `.log` files instead of pruned telemetry. Below the top two, small gaps are method noise.
- **Active window definition changed.** `score_sweep.py` now counts only windows with at least `0.5` filled shares (`ACTIVE_MIN_SHARES`). Figures quoted above and in older reports predate this rule, so `active_win_pct`, `oos_active_win_pct`, `profit_per_active_window`, and `avg_losing_active_window` will not match them. Re-score an old run before comparing it to a new one.
- The markout reject dropped in PR #168 is not in these scores. Do not read dimension B as a markout result.
