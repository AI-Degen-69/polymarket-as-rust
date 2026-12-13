# Stage 5 results — read of `2026-12-13`

- **Status:** `COMPLETE` — `6` of `6` blocks ran. `27` of `27` rows scored. `0` integrity failures. **`NO-FREEZE`.**
- **Plan:** [`../PLAN.md`](../PLAN.md), locked `2026-12-12`, `SHA-256` `72929AFF…439C5`.
- **Pool:** [`../../stage-3/inputs/pristine-903w.txt`](../../stage-3/inputs/pristine-903w.txt), `903` rows, `SHA-256` `8E75D610…0E1F`. No new windows.
- **Binary:** `target/release/poly-as.exe`, `SHA-256` `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A` (the Stage 4 binary).
- **Branch:** `freebuff/verify-state-and-run-stage-5`.
- **Blocks:** `S5-B1-lat40` (`1,650 s`), `S5-B1-lat100` (`1,641 s`), `S5-B1-lat250` (`1,548 s`), `S5-B2-lat40` (`1,405 s`), `S5-B2-lat100` (`1,404 s`), `S5-B2-lat250` (`1,328 s`). Total `2.5 h`.

## 1. Input integrity

| Check | Result |
| :--- | :--- |
| Pool rows | `903`, hash matches the pinned value |
| Windows per row | `903` in `27` of `27` rows, `0` incomplete |
| Sum of `net_pnl_micro` vs row Net | matches in `27` of `27` rows (`windows_checked=27`, `integrity_failures=0`) |
| Latency level | printed in each block summary (`40`, `100`, `250 ms`) |
| `G5` report-only | active in all six blocks |
| Settlement and fees | read per row from the window logs (§5) |

The first read of this run could not load the window logs for `24` of `27` rows. The cause was a unit mismatch in the log key: the summary prints the toxic spread in dollars (`0.02`), and the log file name prints micro units (`20000`). The key now accepts both. The repair changed no Net, no gate and no verdict. See `A1`/`A2` in [`pre-run-record.md`](pre-run-record.md).

## 2. Read sheet

`Ret100` is `Net(100) / Net(40)`. The interval is the `2.5%` quantile of a `10,000`-resample bootstrap of the `100 ms` per-window Net. All `9` rows read `APPROVED` at `40 ms`.

| Cell | Bankroll | `c` | EP | Toxic | Cap | Net `40` | Net `100` | Net `250` | Ret `100` | Ret `250` | MaxDD `100` | Nbr `100` | CI95 low `100` | F0 | F1 | F2 | F3 | F4 | F5 | F6 | Freeze |
| :--- | :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `C1` | `large` | `0.25` | `0.7` | `off` | `$100` | `+$201.60` | `+$50.48` | `-$36.95` | `25%` | `-18%` | `7%` | `100%` | `-$0.10` | Y | Y | Y | N | N | Y | Y | — |
| `C2` | `large` | `0.25` | `0.7` | `$0.02` | `$100` | `+$257.83` | `+$8.09` | `+$88.31` | `3%` | `34%` | `8%` | `100%` | `-$0.16` | Y | Y | Y | N | N | Y | Y | — |
| `C3` | `large` | `0.25` | `0.7` | `$0.03` | `$100` | `+$220.11` | `+$30.00` | `+$65.68` | `14%` | `30%` | `7%` | `100%` | `-$0.14` | Y | Y | Y | N | N | Y | Y | — |
| `C4` | `large` | `0.25` | `0.7` | `$0.04` | `$100` | `+$215.23` | `+$25.75` | `+$85.12` | `12%` | `40%` | `9%` | `100%` | `-$0.16` | Y | Y | Y | N | N | Y | Y | — |
| `C5` | `large` | `0.25` | `0.7` | `$0.05` | `$100` | `+$180.13` | `+$13.57` | `+$78.20` | `8%` | `43%` | `7%` | `100%` | `-$0.12` | Y | Y | Y | N | N | Y | Y | — |
| `C6` | `$1000` | `0.25` | `0.8` | `$0.02` | `$300` | `+$363.67` | `-$22.40` | `-$34.27` | `-6%` | `-9%` | `6%` | `50%` | `-$0.19` | Y | Y | N | N | N | Y | N | — |
| `C7` | `$750` | `0.25` | `0.8` | `$0.02` | `$300` | `+$243.33` | `+$61.80` | `-$67.98` | `25%` | `-28%` | `7%` | `50%` | `-$0.14` | Y | Y | Y | N | N | Y | N | — |
| `C8` | `$750` | `0.30` | `0.8` | `$0.02` | `$300` | `+$303.75` | `+$125.45` | `-$65.11` | `41%` | `-21%` | `8%` | `50%` | `-$0.12` | Y | Y | Y | N | N | Y | N | — |
| `C9` | `$1000` | `0.30` | `0.8` | `$0.02` | `$300` | `+$387.74` | `-$12.75` | `-$63.75` | `-3%` | `-16%` | `7%` | `50%` | `-$0.20` | Y | Y | N | N | N | Y | N | — |

**Reading:** `C8` has the best `100 ms` Net (`+$125.45`), and it keeps `41%` of its `40 ms` Net. `C7` keeps `25%`. The five cap-`$100` cells keep `3–25%`. No cell reaches the `50%` bar.

## 3. Freeze decision

**`NO-FREEZE`.** No cell passes `F0–F6`. Stage 6 stays blocked. Track A freezes nothing (recorded before the run).

| Gate | Pass | Fail | Why |
| :--- | ---: | ---: | :--- |
| `F0` integrity | `9` | `0` | `903` windows per row, sum matches Net |
| `F1` `40 ms` base | `9` | `0` | all `9` rows read `APPROVED` with Net `> $0` |
| `F2` `100 ms` Net | `7` | `2` | `C6` (`-$22.40`) and `C9` (`-$12.75`) are negative |
| `F3` retention `>= 50%` | `0` | `9` | range `3–41%` |
| `F4` CI95 low `> 0` | `0` | `9` | lower bound `-$0.10` to `-$0.20` |
| `F5` MaxDD `<= 25%` | `9` | `0` | range `6–9%` |
| `F6` neighbours `>= 60%` | `5` | `4` | the four `$750`/`$1000` scale cells read `50%` |

`F3` decides this read. The `50%` bar is the exact test that Stage 4 §8 asked to replace, because `45%` retention has a `95%` interval of `-13%` to `103%`. So `NO-FREEZE` here is the expected output of a bar the data cannot resolve. It is not on its own proof that the edge is absent.

## 4. `F4`: plan text versus code

The locked `F4` text in `PLAN.md` §5.1 reads: the paired `95%` interval of `Net(100) - Net(40)` excludes zero, using `t` with `902` degrees of freedom.

That test cannot stand next to `F2` and `F3`. With `Net(100) > 0` and retention `>= 50%`, the difference is always negative. So the text passes only when the latency loss is large and certain. It fails a cell that keeps its Net, and it rewards a cell that loses it.

The code that produced this read does something else. It resamples the `903` per-window values of the `100 ms` row (`10,000` resamples, seed `20261212`) and passes when the `2.5%` quantile is above `0`. That is a test of "the `100 ms` Net is above zero", and it is the rule this record uses. Amendment `A2` in [`pre-run-record.md`](pre-run-record.md) records the change. `PLAN.md` is unchanged, because its hash is recorded.

**Second defect, still open:** the bootstrap treats the `903` windows as independent. They are `11` UTC days of five-minute windows, and they are correlated. The valid unit is the day. A window-level interval is too narrow, so it passes too easily. A future stage must resample the `11` days. Stage 6 already uses a day-level `CI95`.

The correction does not change this read. F4 passes `0/9` under either reading.

## 5. Settlement and fees at `100 ms`

| Cell | Settlement | Fees | Net `100` |
| :--- | ---: | ---: | ---: |
| `C1` | `-$208.89` | `$0.01` | `+$50.48` |
| `C2` | `-$240.43` | `$0.00` | `+$8.09` |
| `C3` | `-$236.01` | `$0.01` | `+$30.00` |
| `C4` | `-$258.20` | `$0.01` | `+$25.75` |
| `C5` | `-$191.33` | `$0.00` | `+$13.57` |
| `C6` | `-$352.20` | `$0.00` | `-$22.40` |
| `C7` | `-$375.60` | `$0.31` | `+$61.80` |
| `C8` | `-$422.44` | `$0.37` | `+$125.45` |
| `C9` | `-$400.75` | `$0.10` | `-$12.75` |

Settlement is the largest single cost at every cell. Fees are near zero in this model, so each Net is gross of trading fees. Both points need an audit before any Net is read as a live return.

## 6. What the read establishes

- **Verified:** all `27` rows replayed `903` windows, and the window-log sum matches the summary Net in `27` of `27` rows.
- **Verified:** no cell keeps half of its `40 ms` Net at `100 ms`. Retention is `3–41%`.
- **Verified:** two scale cells lose money at `100 ms` (`-3%`, `-6%` retention).
- **Verified:** `250 ms` is not a smooth loss. Four of the five cap-`$100` cells earn more at `250 ms` than at `100 ms` (`+$65.68…+$88.31` against `+$8.09…+$50.48`). The four scale cells lose at both levels.
- **Verified:** `14` of the `27` rows repeat a Stage 4 block to the cent (`B1` at `40` and `100 ms`, `B2` at `40 ms`). Only `13` rows are new, and only the four `B2` rows at `100 ms` could change a verdict.
- **Not established:** anything about a regime outside these `11` days, any fill-realism claim, or any claim that the strategy has no edge. `F3` is the deciding test, and Stage 4 showed that test sits inside the noise.

## 7. Next step

1. **Do not rerun Stage 5 and do not change a gate.** The rule is locked and the result stands.
2. **Test the settlement drag next.** It costs `40–74%` of gross trade profit at `40 ms`, and no arm has touched it. This is the largest unresolved cost. The share is not flat. It reads `40–48%` on the five cap-`$100` cells and `71–74%` on the four scale cells. See [`post-read-tests.md`](post-read-tests.md) §2.1 for the measured values.
3. **Replace `F3` with the day-level test before the next freeze.** One positive-Net test on `11` UTC-day blocks, plus `MaxDD`. Keep the `50%` bar as a report, not a gate.
4. **Stage 6 stays blocked.** Do not open the `Dec 09–11` windows for a freeze decision. They are pre-freeze data and cannot serve Stage 6.

## 8. Amendments

- **`A1` — `2026-12-13`:** PLAN §2 says `85` windows sit in `Dec 09–11`. The pool now holds `102`, and `data/pristine/` holds `1,055`. The reason to keep them out of the read is the exact per-window pair with Stage 3 and Stage 4, not a saved reserve.
- **`A2` — `2026-12-13`:** `F4` ran as the bootstrap lower bound of the `100 ms` Net, not as the paired difference in `PLAN.md` §5.1. The unit should be the UTC day. See §4.

Both are recorded in [`pre-run-record.md`](pre-run-record.md). `PLAN.md` keeps its locked text and hash.
