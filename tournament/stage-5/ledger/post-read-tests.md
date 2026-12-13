# Stage 5 post-read tests

Two follow-ups from [`results.md`](results.md) §7. Both read the same `903`-window pool and the same binary. Neither changes a gate, a pool or a frozen rule.

- **`D1` day-level test:** the script [`scripts/stage5-daytest.py`](../../../scripts/stage5-daytest.py) replaces the window-level interval with a UTC-day resample. Result: no cell has a day-level lower bound above zero.
- **`S1` settlement drag:** the script [`scripts/stage5-settlement.py`](../../../scripts/stage5-settlement.py) decomposes settlement from the logs. Result: settlement is `40–74%` of gross profit at `40 ms`, and `100%` of it lands in windows that end with one-sided inventory.
- **`S2` cutoff run:** the causal test of the drag. It did not complete. See §2.3.

## 1. Day-level significance test (`D1`)

### Method

The Stage 5 read resamples the `903` windows as if each one were a new draw. They are not. The pool is `11` UTC days, and the windows inside a day share one market regime. The correct unit is the day.

`scripts/stage5-daytest.py` sums each cell's per-window Net by UTC date, then resamples the `11` day totals with replacement (`10,000` resamples, seed `20261213`). It reports:

- a `95%` interval for `Net(100)`, built from day totals.
- the same for retention `Net(100) / Net(40)`.
- the paired day difference `Net(100) - Net(40)`.
- the count of positive days at each delay.

### Result

Days `2026-11-28` to `2026-12-08`, `11` days, `9` cells.

| Cell | Net `40` | Net `100` | Days `+` at `40` | Days `+` at `100` | CI95 Net `100` (day, pool) | CI95 Net `100` (window, per window) | CI95 retention (day) | Window retention |
| :--- | ---: | ---: | :--- | :--- | :--- | ---: | :--- | ---: |
| `C1` | `+$201.60` | `+$50.48` | `9/11` | `6/11` | `-$64`…`+$162` | `-$0.10` | `-67%`…`103%` | `25%` |
| `C2` | `+$257.83` | `+$8.09` | `10/11` | `6/11` | `-$113`…`+$130` | `-$0.16` | `-112%`…`42%` | `3%` |
| `C3` | `+$220.11` | `+$30.00` | `10/11` | `7/11` | `-$84`…`+$138` | `-$0.14` | `-85%`…`62%` | `14%` |
| `C4` | `+$215.23` | `+$25.75` | `9/11` | `6/11` | `-$100`…`+$149` | `-$0.16` | `-108%`…`73%` | `12%` |
| `C5` | `+$180.13` | `+$13.57` | `9/11` | `6/11` | `-$88`…`+$119` | `-$0.12` | `-130%`…`67%` | `8%` |
| `C6` | `+$363.67` | `-$22.40` | `6/11` | `5/11` | `-$130`…`+$94` | `-$0.19` | `-111%`…`28%` | `-6%` |
| `C7` | `+$243.33` | `+$61.80` | `7/11` | `8/11` | `-$75`…`+$195` | `-$0.14` | `-57%`…`133%` | `25%` |
| `C8` | `+$303.75` | `+$125.45` | `6/11` | `7/11` | `-$65`…`+$316` | `-$0.12` | `-40%`…`144%` | `41%` |
| `C9` | `+$387.74` | `-$12.75` | `7/11` | `5/11` | `-$148`…`+$130` | `-$0.20` | `-133%`…`42%` | `-3%` |

**Counts:**

- day-level `Net(100)` CI95 low `> 0`: **`0/9`**.
- day-level retention CI95 low `>= 50%`: **`0/9`**.
- day-level paired difference CI95 excludes zero and is positive: **`0/9`**.
- positive days at `100 ms`: `5` to `8` of `11`.

### Reading

- **The window interval is far too tight.** The two columns use different units. The window column is a per-window mean. The day column is a pool total. On one scale, `C8` reads a window lower bound of `-$0.12` per window, about `-$108` across the pool, against a day lower bound of `-$65`. The window interval is still narrower. Treating `903` windows as independent invented most of the precision.
- **The `50%` bar is unresolvable at day level.** For `C8` the day interval runs `-40%` to `144%`. No run of `11` days can separate `41%` from `50%`.
- **No cell shows a day-level positive Net at `100 ms`.** The best point estimate is `C8` at `+$125.45`, and its day interval still holds zero.
- **The `40 ms` base is stronger but not proven.** `C2` and `C3` win on `10` of `11` days. Their day intervals still hold zero, because one day carries a large loss.
- **The right rule is therefore `D1` plus `F5`.** One test: the day-level lower bound of `Net(100)` is above zero. Keep `MaxDD <= 25%`. Report retention, do not gate on it.

## 2. Settlement drag (`S1`)

### 2.1 Where settlement comes from

Every window that ends with one-sided inventory pays a settlement. Every window that ends flat pays nothing. This holds in all `903` windows of all `27` rows: settlement inside residual windows equals total settlement, and settlement outside them is `$0.00`. A row is one cell at one delay. Residual means `residual_q_up + residual_q_dn > 0` on the `window_end` record.

| Cell | Delay | Windows with residual inventory | Net | Settlement | Gross | Share of gross |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `C1` (`large`, tox `off`, cap `$100`) | `40 ms` | `219` of `903` | `+$201.60` | `-$189.07` | `+$390.68` | `48%` |
| `C2` (`large`, tox `$0.02`, cap `$100`) | `40 ms` | `227` of `903` | `+$257.83` | `-$193.94` | `+$451.78` | `43%` |
| `C8` (`$750`, `c 0.30`, cap `$300`) | `40 ms` | `264` of `903` | `+$303.75` | `-$798.04` | `+$1,102.35` | `72%` |
| `C8` | `100 ms` | `310` of `903` | `+$125.45` | `-$422.44` | `+$548.26` | `77%` |

`Gross` is `Net + Fees - Settlement`. Fees are under `$0.60` in every row.

**Checked against the raw logs.** The same parser reads all `27` rows in `logs/sweeps/stage-5` (`903` windows each, `24,381` windows in total). The four rows above reproduce to the cent: `219`/`227`/`264`/`310` residual windows, the Net, the settlement, the gross and the share.

The check also settles the residual rule. `0` of the `24,381` windows pays a settlement with no residual inventory. So the rule is a property of the engine, not of the four rows.

The share at `40 ms` runs `40–74%`: `40–48%` on the five cap-`$100` cells, `71–74%` on the four scale cells. At `250 ms` the share passes `100%` on all four scale cells (`106–123%`), because settlement grows there and gross does not.

**The `43%` figure in Stage 4 is cell-specific, not general.** It is the `C2` value alone. [`results.md`](results.md) §7 now gives the measured range, `40–74%` at `40 ms`. On the scale cell `C8` the drag is `72%` at `40 ms` and `77%` at `100 ms`. A larger bankroll pays a larger share, because the settlement loss scales with the position and the merge gain does not keep pace.

### 2.2 The engine rarely tries to flatten

| Cell | Delay | Flatten attempts | Flatten executed | Stranded shares | Dust shares |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `C1` | `40 ms` | `2` | `2` | `395` | `199` |
| `C2` | `40 ms` | `2` | `2` | `429` | `189` |
| `C8` | `40 ms` | `8` | `8` | `2,278` | `240` |
| `C8` | `100 ms` | `7` | `7` | `1,250` | `343` |

In the four rows above the engine asks to flatten `2–8` times in `903` windows, and every attempt executes. Across all `27` rows the count runs `1–10`, and `5` rows have one attempt that does not execute: `C9` at `100 ms` and the four scale cells at `250 ms`. So the settlement loss is mostly not a failed flatten and not a blocked exit. It is inventory the model holds to expiry by design: one leg fills, the other does not, and the position stays open until the outcome is known.

### 2.3 The causal test did not complete (`S2`)

The clean test is to stop entries before expiry. `sweep-params.ps1 -EntryCutoffs` sets the elapsed second when fresh Leg-1 entries stop (`off` means enter until expiry). The Stage 5 rows run the engine default, `120 s`. The planned arm was `180 s` against that `120 s` baseline on cell `C8` at `40 ms`, same `903` windows.

`180 s` is looser than `120 s`, so it allows later entries. It is a control, not a cut. If settlement does not rise at `180 s`, the cutoff does not bite, and a tighter cutoff cannot help.

The replay ran at about `2.4–6` windows per minute on this machine. The Stage 4 block of the same size ran at `154` per minute. The machine was idle (CPU `0–3%`, disk `3%`), so the cause is not load. At that rate the arm needs `2.5–6` hours. It was stopped, and its partial output was deleted, so no cutoff number is claimed here.

To resume:

```powershell
pwsh -NoProfile -File scripts/sweep-params.ps1 `
  -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls 750 -KellyFractions 0.30 -MaxEntryProbs 0.8 `
  -ToxicEntrySpreads 20000 -KellyHardCap 300 -EntryCutoffs 180 `
  -LatencyMs 40 -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath <abs>/target/release/poly-as.exe -OutputDir logs/sweeps/stage-5-settlement180

py -3 scripts/stage5-settlement.py `
  --a-dir logs/sweeps/stage-5/S5-B2-lat40 --a-match "_ep-0p8_bk-750_kf-0p3_ts-20000" `
  --b-dir logs/sweeps/stage-5-settlement180 --b-match "_ec-180_"
```

The A/B mode prints Net, settlement, fees, fills, the settlement share, and a day-level CI for the change. It needs the finished block.

### 2.4 What this establishes

- **Verified:** settlement is exactly the expiry value of one-sided inventory. A flat window pays nothing. No window of `24,381` breaks this.
- **Verified:** the drag is `40–74%` of gross at `40 ms`. `C2` reads `43%`; `C8` reads `72%` at `40 ms` and `77%` at `100 ms`. It is larger than the Stage 4 note said, and at `250 ms` it passes `100%` on the scale cells.
- **Verified:** flatten runs `1–10` times in `903` windows. The loss is a holding choice, not a blocked exit.
- **Not established:** whether an earlier entry cutoff reduces the drag. That needs the `S2` run.
- **Risk:** if the residual inventory is the source of the edge (the merge gain needs both legs, and one leg often stays open), then cutting entries before expiry may cut the gross faster than the settlement. The `S2` run is the only way to know.

## 3. Amendments

None. These are new measurements. They do not change `PLAN.md`, its hash, the pool or `F0–F6`.
