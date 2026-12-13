# Path 1 Measurement Results — 2026-12-14

Measurement only. No gate changed. No candidate frozen. No virgin window
used. No real order sent. Replay reads the old `903` window pool only.

- Pool: `tournament/stage-3/inputs/pristine-903w.txt`, SHA-256
  `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F`.
- Binary: `target/release/poly-as.exe`, SHA-256
  `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A`
  (same hash Stage 3 pinned).

## 1. Home network measurement (`n=100`)

Measured `2026-12-13T22:59Z` from the operator home machine to
`clob.polymarket.com`. Evidence: `logs/path1-measurement/home-rtt.json`
(local log, not committed).

| Probe | n | Failures | Min | p50 | Mean | p90 | Max |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TCP connect (fresh socket) | 100 | 0 | 51.35ms | 103.98ms | 107.55ms | 155.69ms | 265.07ms |
| HTTPS `GET /time` (keep-alive) | 100 | 0 | 95.89ms | 124.89ms | 139.81ms | 204.70ms | 331.46ms |

One-way delay estimate is RTT/2, about `52–62ms` at p50. Directional only.
No `POST` was measured. No `eu-west` host exists in this repository, so no
cloud-side sample was taken. An `eu-west` number matters only if the bot
will run on a server there.

## 2. Frozen `S2-04a` at 60ms and 100ms one-way delay

Same flags as the Stage 3 block, plus `-LatencyMs`. Both configs ran at
each delay on the `903` window pool (`-G5ReportOnly`, `12` workers).

| Config | Delay | Net @0% | DayCI95_Lo $/w | DayCI95_Lo total-equiv | Lo > 0 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `#1/2` PX $0.75 | 40ms (Stage 3) | +$172.71 | +0.1010 | +$91.24 | yes |
| `#1/2` PX $0.75 | 60ms | +$176.65 | +0.0927 | +$83.72 | yes |
| `#1/2` PX $0.75 | 100ms | +$161.76 | +0.1060 | +$95.74 | yes |
| `#2/2` PX off | 40ms (Stage 3) | +$164.09 | +0.0940 | +$84.89 | yes |
| `#2/2` PX off | 60ms | +$162.63 | +0.0733 | +$66.19 | yes |
| `#2/2` PX off | 100ms | +$162.17 | +0.0921 | +$83.20 | yes |

All six rows: `903` complete windows, `0` incomplete, `11` UTC days.
Paired Net retention against the 40ms row on identical windows:

| Config | 60ms retained | 100ms retained |
| :--- | ---: | ---: |
| `#1/2` | 102.3% | 93.7% |
| `#2/2` | 99.1% | 98.8% |

Path 1 success condition (`S2-04a #1/2` DayCI95_Lo > 0 at 60ms): **met**.
Sweep gate verdicts still read `FAIL` at 100ms (`FAIL(G3)`, `FAIL(G4)`).
This measurement changes no gate and freezes nothing.

Delay method: `day_bootstrap_ci` in `scripts/exp_window_verdict.py`
(lines 56–71, internal seed+1), `10,000` resamples, seed `20261129`.
Evidence: `logs/path1-measurement/dayci-path1.json` (local log).

## 3. Stage 5 `DayCI95` recomputation (`V1`–`V7`, 40ms)

Recomputed from the Stage 4 logs named in the Stage 5 plan, same method.

| Setting | Net | DayCI95_Lo $/w | DayCI95_Lo total-equiv | Lo > 0 |
| :--- | ---: | ---: | ---: | :---: |
| `V1` | +$201.60 | -0.0407 | -$36.78 | no |
| `V2` | +$257.83 | +0.0651 | +$58.77 | yes |
| `V3` | +$220.11 | -0.0174 | -$15.67 | no |
| `V4` | +$215.23 | -0.0482 | -$43.55 | no |
| `V5` | +$180.13 | -0.0449 | -$40.59 | no |
| `V6` | +$88.13 | -0.0934 | -$84.30 | no |
| `V7` | +$85.96 | -0.1008 | -$90.98 | no |

Every Net matches the Stage 5 plan table exactly. Only `V2` passes.
The `+$58.77` lower bound matches the external research report exactly.
Evidence: `logs/path1-measurement/dayci-stage5.json` (local log).

## 4. Virgin window inventory

Pristine total is `1063` windows. Virgin windows (Dec 09–13) total `160`
of the `300` Stage 6 requires: `10, 65, 27, 17, 41` per UTC day.
`140` more windows are needed. `data/raw/` is empty, so collection has
not started. Collection needs live capture of about `140 × 5` minutes
of market time, then the normal verify-to-pristine pipeline.

## 5. Commands run

```powershell
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -VMax 25 -BaseSize 10 -MaxEntryPrices 0.75,off -EntryCutoffs off -LatencyMs 60 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/path1/S2-04a-lat60

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -VMax 25 -BaseSize 10 -MaxEntryPrices 0.75,off -EntryCutoffs off -LatencyMs 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/path1/S2-04a-lat100
```

Sweep elapsed: `1435.33s` (60ms), `1405.64s` (100ms).

## 6. Not done / not checked

- No `eu-west` measurement. No host is defined in the repo.
- No `POST` timing. Only `GET /time` and TCP connect were measured.
- No freeze decision. That needs the gate decision plus the strong-model
  addendum, not this measurement.
- No virgin collection. Count verified, capture not started.
- Replay fill realism (zero-print trade-through share) stays open
  until Stage 7. These Nets are replay readings, not live proof.
