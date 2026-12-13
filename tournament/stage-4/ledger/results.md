# Stage 4 results — read of `2026-12-12`

- **Status:** `COMPLETE` — `9` of `9` blocks ran. `41` of `41` configurations scored. `14` are eligible.
- **Plan:** [`PLAN.md`](../PLAN.md), locked `2026-12-12`.
- **Pool:** [`../../stage-3/inputs/pristine-903w.txt`](../../stage-3/inputs/pristine-903w.txt), `903` rows, `SHA-256` `8E75D610…0E1F`.
- **Binary:** `target/release/poly-as.exe`, `SHA-256` `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A`.
- **Blocks run:** `S4-01a-cap100` (cap arm, `4` configs, `1,566 s`), `S4-01b-cap100` (cap arm, `5` configs, `1,478 s`), `S4-02b-cap100` (cap arm, `6` configs, `1,893 s`), `S4-01c-ep08-toxic` (tox arm, `3` configs, `1,712 s`), `S4-02b-tox20000` (tox arm, `4` configs, `1,761 s`), `S4-L01a-lat100` (latency arm, `4` configs, `1,370 s`), `S4-L01b-lat100` (latency arm, `5` configs, `1,432 s`), `S4-L02a-lat100` (latency arm, `4` configs, `1,310 s`), `S4-L02b-lat100` (latency arm, `6` configs, `1,651 s`). Work tree: the checkout that holds `data/pristine/`. Run one block at a time, as PLAN §8 requires.

## 1. Input integrity

| Check | Result |
| :--- | :--- |
| Pool rows | `903`, `0` missing from `data/pristine/` |
| Pool SHA-256 | matches the pinned value |
| Windows per configuration | `903`, `0` incomplete |
| Sum of `net_pnl_micro` vs row Net | matches in `41` of `41` rows (`rows=41 sum_ok=41 void=0`) |
| Worst window against the bound | `32` rows pass. `9` rows fail: `S4-01c-ep08-toxic` `#1/3`–`#3/3`, `S4-02b-tox20000` `#1/4`–`#4/4`, `S4-02b-cap100` `#1/6` and `S4-L02b-lat100` `#6/6`. The bound follows the bankroll: `-$17.50` at `$500`, `-$26.25` at `$750`, `-$35.00` at `$1000` |
| `G5` report-only | active, `REPORT-ONLY` printed in both summaries |
| Latency arm | `Latency : 100 ms wire delay` printed in the block summary |

## 2. Cap arm (`S4-01b-cap100`)

The arm ran three blocks. This section reads `S4-01b-cap100` first, then §2.1 and §2.2 for the other two.

Kelly `$1000`, `c 0.25`, `EP 0.7`, toxic spread grid, parent = `S2-01b` at the `$300` default cap.

| Row | Toxic | Net `0%` | Parent Net | Net vs parent % (95%) | MaxDD | Worst window | Verdict | Eligible |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/5` | `off` | `+$201.60` | `+$321.14` | `63% (-5…130)` | `7%` | `-$19.83` | `APPROVED` | yes |
| `#2/5` | `$0.02` | `+$257.83` | `+$572.09` | `45% (-13…103)` | `6%` | `-$19.83` | `APPROVED` | no |
| `#3/5` | `$0.03` | `+$220.11` | `+$326.33` | `67% (15…120)` | `8%` | `-$19.83` | `APPROVED` | yes |
| `#4/5` | `$0.04` | `+$215.23` | `+$314.44` | `68% (13…124)` | `9%` | `-$19.83` | `APPROVED` | yes |
| `#5/5` | `$0.05` | `+$180.13` | `+$299.11` | `60% (5…115)` | `8%` | `-$19.83` | `APPROVED` | yes |

**The bracket is a paired 95% interval.** It comes from the per-window difference `Net(variant) - Net(parent)`, divided by the parent Net. It answers one question: is the gap from the parent larger than the noise? A bracket that holds `100%` says no.

**Worst window falls to `-$19.83` in all five rows.** At the `$300` cap the same rows lost `-$44.18` to `-$55.79`. This is the mechanism the flag asked for: the tail breach tracks active sizing, not the toxicity value.

**This block repeats Stage 3.** `S4-01b-cap100` `#1/5`–`#4/5` carry the same four configurations as `S2-02a` `#1/4`–`#4/4`. The two runs agree in `903` of `903` windows, to the micro, not only in the total. `S2-02a` already read worst window `-$19.83` in the Stage 3 record (PLAN §2). **The block therefore adds `0` new evidence, and the four clearances below restate a Stage 3 fact.** It confirms deterministic replay and a clean binary.

**One row misses the eligibility bar.** `#2/5` (`$0.02`) keeps only `45%` of its parent Net, below the `50%` bar. It is not eligible. The other four are.

### 2.1 Cap arm, anchor rows (`S4-01a-cap100`)

Kelly `$1000`, `c 0.25`, `EP 0.7 / 0.8`, parent = `S2-01a`. Two rows are flat (bankroll `off`) and two are Kelly.

| Row | Sizing | EP | Net `$300` | Net `$100` | Net vs parent % (95%) | MaxDD | Worst window `$300` | Worst window `$100` | Verdict | Eligible |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/4` | flat | `0.7` | `+$95.54` | `+$95.54` | `100% (100…100)` | `66%` | `-$12.39` | `-$12.39` | `FAIL(G4)` | no |
| `#2/4` | Kelly `$1000` | `0.7` | `+$321.14` | `+$201.60` | `63% (-5…130)` | `7%` | `-$45.04` | `-$19.83` | `APPROVED` | yes |
| `#3/4` | flat | `0.8` | `+$76.37` | `+$76.37` | `100% (100…100)` | `38%` | `-$12.39` | `-$12.39` | `FAIL(G4)` | no |
| `#4/4` | Kelly `$1000` | `0.8` | `+$200.55` | `+$31.23` | `16% (-79…110)` | `7%` | `-$39.15` | `-$19.72` | `APPROVED` | no |

**The cap does nothing to a flat row.** Both flat rows read the same Net and the same worst window as their parent, to the cent. A flat stake never reaches `$300`, so the `$100` cap cannot bite. That is a clean negative control: the arm changes only the rows it can reach.

**The cap does two things to the Kelly rows.** It cuts Net by `37%` and `84%`, and it cuts the worst window to `-$19.83` and `-$19.72`, inside the `-$35.00` bound. `#2/4` clears the flag with retention of `63%`. `#4/4` does not, with retention of `16%`.

**One configuration repeats across blocks, to the cent.** `S4-01a` `#2/4` is the same setting as `S4-01b` `#1/5`, and both read `+$201.60` with a worst window of `-$19.83`.

### 2.2 Cap arm, scale grid (`S4-02b-cap100`)

Kelly bankrolls `500 / 750 / 1000`, `c 0.25 / 0.30`, `EP 0.8`, toxic `off`, cap `$100`. Parent = `S2-02b` at the `$300` default cap.

| Row | Bankroll | `c` | Net `$300` | Net `$100` | Net vs parent % (95%) | G3 C/R | MaxDD | Nbr | Worst window | Bound | Verdict | Eligible |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/6` | `$500` | `0.25` | `+$61.16` | `+$62.73` | `103% (92…113)` | `194%/75%` | `14%` | `50%` | `-$18.56` | `-$17.50` | `FAIL(G6)` | no |
| `#2/6` | `$500` | `0.30` | `-$3.08` | `-$3.08` | `—` | `-664%/-248%` | `8%` | `100%` | `-$15.64` | `-$17.50` | `FAIL(G2)` | no |
| `#3/6` | `$750` | `0.25` | `+$162.24` | `+$88.13` | `54% (-19…128)` | `188%/85%` | `7%` | `100%` | `-$19.72` | `-$26.25` | `APPROVED` | yes |
| `#4/6` | `$750` | `0.30` | `+$139.40` | `+$85.96` | `62% (-42…165)` | `197%/96%` | `8%` | `67%` | `-$19.72` | `-$26.25` | `APPROVED` | yes |
| `#5/6` | `$1000` | `0.25` | `+$200.55` | `+$31.23` | `16% (-79…110)` | `8627%/25%` | `7%` | `100%` | `-$19.72` | `-$35.00` | `APPROVED` | no |
| `#6/6` | `$1000` | `0.30` | `+$164.36` | `+$74.38` | `45% (-121…212)` | `262%/83%` | `8%` | `100%` | `-$19.72` | `-$35.00` | `APPROVED` | no |

**Two rows pass the eligibility bar.** `#3/6` keeps `54%` and `#4/6` keeps `62%` of parent Net. They clear `S2-02b` `#3/6` and `#4/6`. The two `$1000` rows keep `16%` and `45%` and do not clear. `#3/6` is the tightest clearance in the stage, at `4` points above the bar. Its bracket holds `100%`, so `54%` is not a measured lead over `62%`.

**The cap does not reach the `$500` row.** `#1/6` reads `+$62.73` against a parent of `+$61.16`, a ratio of `103%`. A `$500` stake with `c 0.25` rarely reaches `$100`, so the cap almost never bites. The row still fails `G6`: only `1` of its `2` neighbours is profitable (`50%`, bar `60%`).

**The tail stays inside the bound in five rows.** The four `$750` and `$1000` rows read `-$19.72`, because the loss is `19%` of the cap. `#1/6` reads `-$18.56` and fails by `$1.06`, because its bound is `-$17.50`, the lower `$500` value. `#2/6` reads `-$15.64`.

**`#2/6` fails on a negative Net, not on the cap.** It reads `-$3.08`, the same as its parent, and fails `G2` on a negative out-of-sample Net. A negative Net row cannot clear a flag, by condition 1 of PLAN §6.2.

## 3. Tox arm

Both blocks test one question: does the tail breach track the entry-toxicity value? Each parent row runs again with a neighbouring toxic spread.

### 3.1 Tox arm, `EP 0.8` (`S4-01c-ep08-toxic`)

Kelly `$1000`, `c 0.25`, `EP 0.8`, cap `$300`, toxic `off -> $0.02, $0.03`. Parent = `S2-01a` `#4/4`.

| Row | Toxic | Net `0%` | Parent Net | Net vs parent % (95%) | G3 C/R | MaxDD | Worst window | Bound | Verdict | Eligible |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/3` | `off` | `+$200.55` | `+$200.55` | `100% (100…100)` | `559%/95%` | `7%` | `-$39.15` | `-$35.00` | `APPROVED` | yes |
| `#2/3` | `$0.02` | `+$363.67` | `+$200.55` | `181% (11…352)` | `187%/100%` | `16%` | `-$51.90` | `-$35.00` | `APPROVED` | yes |
| `#3/3` | `$0.03` | `+$238.46` | `+$200.55` | `119% (47…191)` | `359%/101%` | `7%` | `-$46.69` | `-$35.00` | `APPROVED` | yes |

**All three rows are eligible, and all three breach the tail bound.** The flag asked whether the breach tracks the entry-gate value. At `EP 0.8` it does not. The parent row already reads `-$39.15` against `-$35.00`, and both neighbours read worse. A toxic spread of `$0.02` adds `+$163.12` of Net and `-$12.75` of worst window. Profit and tail loss move together, as they did for the cap.

**`#1/3` repeats the parent to the cent.** `+$200.55` and `-$39.15` are the `S2-01a` `#4/4` values. It is a determinism control and adds no evidence. The `S2-01a` `#4/4` clearance rests on the two new rows, and both of them breach the bound.

**`G3 C/R` reads above `100%`.** The chronological-tail retention is `187%` and `359%` of the random-split median. This row keeps its Net in the late windows. Gate `G3` passes.

### 3.2 Tox arm, cap grid (`S4-02b-tox20000`)

Kelly bankrolls `750 / 1000`, `c 0.25 / 0.30`, `EP 0.8`, toxic `off -> $0.02`, cap `$100`. Parents = `S2-02b` `#3/6`–`#6/6` at cap `$300`.

| Row | Bankroll | `c` | Parent | Parent Net | Net `0%` | Net vs parent % (95%) | G3 C/R | MaxDD | Worst window | Bound | Verdict | Eligible |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/4` | `$750` | `0.25` | `S2-02b` `#3/6` | `+$162.24` | `+$243.33` | `150% (12…288)` | `227%/109%` | `16%` | `-$38.56` | `-$26.25` | `APPROVED` | yes |
| `#2/4` | `$750` | `0.30` | `S2-02b` `#4/6` | `+$139.40` | `+$303.75` | `218% (-3…439)` | `212%/104%` | `17%` | `-$47.84` | `-$26.25` | `APPROVED` | yes |
| `#3/4` | `$1000` | `0.25` | `S2-02b` `#5/6` | `+$200.55` | `+$363.67` | `181% (11…352)` | `187%/100%` | `16%` | `-$51.90` | `-$35.00` | `APPROVED` | yes |
| `#4/4` | `$1000` | `0.30` | `S2-02b` `#6/6` | `+$164.36` | `+$387.74` | `236% (7…465)` | `225%/112%` | `16%` | `-$59.73` | `-$35.00` | `APPROVED` | yes |

**All four rows clear their parent flag, and all four breach the tail bound.** Net rises to `150–236%` of parent. `+$387.74` is the best Net in the stage and `+$303.75` is a clear gain over parent Net of `+$139.40`.

**The toxic spread undoes the cap's tail clearance.** Compare with `S4-02b-cap100`: same grid, same cap, toxic `off`. That block reads Net `+$62.73…+$88.13` and worst window `-$15.64…-$19.72`. Toxic `$0.02` adds `+$155.20` to `+$332.44` of Net and moves the worst window to `-$38.56…-$59.73`. The `$100` cap then does not hold the bound in any row. **The cap and the toxic spread pull in opposite directions, and the tail follows the toxic spread.**

**Drawdown rises with the gain.** `MaxDD` is `16–17%` in all four rows, against `7–8%` for the same grid with toxic `off`. The `25%` bar still passes, with less room than any cap row.

**One row repeats across blocks, to the cent.** `#3/4` is the same setting as `S4-01c-ep08-toxic` `#2/3`, and both read `+$363.67` with a worst window of `-$51.90`. This is the second determinism check in the tox arm.

**Reading:** the tox arm answers its flag question in the negative. A neighbouring toxic spread does not remove the tail breach, and a gain from it makes the breach larger. The four `S2-02b` clearances rest on Net only. Stage 5 must not read them as tail evidence.

## 4. Latency arm (`S4-L02a-lat100`)

Kelly cap `$100`, `EP 0.7`, toxic grid, `100 ms` wire delay, parent = `S2-02a` at `40 ms`.

| Row | Toxic | Net `0%` | Parent Net | Net vs parent % (95%) | MaxDD | Worst window | Verdict | Eligible |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/4` | `off` | `+$50.48` | `+$201.60` | `25% (-39…89)` | `7%` | `-$19.83` | `APPROVED` | no |
| `#2/4` | `$0.02` | `+$8.09` | `+$257.83` | `3% (-54…60)` | `8%` | `-$19.83` | `NEEDS-OOS` | no |
| `#3/4` | `$0.03` | `+$30.00` | `+$220.11` | `14% (-54…82)` | `7%` | `-$19.83` | `APPROVED` | no |
| `#4/4` | `$0.04` | `+$25.75` | `+$215.23` | `12% (-53…77)` | `9%` | `-$19.83` | `NEEDS-OOS` | no |

**The edge loses most of its Net at `100 ms`.** Net falls by `75–97%` against `40 ms`, and no row keeps the `50%` bar. Two rows read `NEEDS-OOS`, so their out-of-sample Net is not positive under the random split. The worst window stays inside the report bound and the replay is deterministic (`0` log mismatches).

**Reading:** the `$100` cap removes the tail breach, but that setting is latency-fragile. Stage 5's `40 / 100 / 250 ms` freeze is the right next test, and a `$100`-cap candidate cannot pass it on this evidence.

### 4.1 Latency arm, scale grid (`S4-L02b-lat100`)

Kelly bankrolls `500 / 750 / 1000`, `c 0.25 / 0.30`, `EP 0.8`, `100 ms`. Parent = `S2-02b` at `40 ms`, same windows.

| Config | Net `40 ms` | Net `100 ms` | Ratio | Paired diff | `t` | `100 ms` bootstrap `95%` |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `$500` `c 0.25` | `+$61.16` | `-$33.13` | `-0.54` | `-$94.29` | `-1.44` | `-$178` to `+$110` |
| `$500` `c 0.30` | `-$3.08` | `-$10.10` | `3.28` | `-$7.03` | `-0.15` | `-$107` to `+$88` |
| `$750` `c 0.25` | `+$162.24` | `+$63.18` | `0.39` | `-$99.06` | `-1.02` | `-$107` to `+$239` |
| `$750` `c 0.30` | `+$139.40` | `+$1.79` | `0.01` | `-$137.60` | `-1.31` | `-$139` to `+$143` |
| `$1000` `c 0.25` | `+$200.55` | `-$21.67` | `-0.11` | `-$222.23` | `-1.64` | `-$193` to `+$141` |
| `$1000` `c 0.30` | `+$164.36` | `-$133.96` | `-0.82` | `-$298.32` | `-1.74` | `-$394` to `+$113` |

**Four of the six read a negative Net at `100 ms`.** The other two read `+$63.18` and `+$1.79`. No row is eligible. Every `100 ms` Net sits inside a bootstrap interval that contains zero. `#6/6` also breaches the worst-window bound at `-$43.26`.

**Reading:** the latency loss is general, not one bad configuration. All ten `100 ms` configurations read across the two latency blocks lose `55–100%` of their `40 ms` Net, and none is distinguishable from zero. The spread falls only to `55–95%` of its `40 ms` value, so the delay does not make the strategy quieter. It removes the profit and leaves most of the variation. This is the strongest and most useful result of Stage 4.

### 4.2 Latency arm, toxic plate (`S4-L01b-lat100`)

Kelly `$1000`, `c 0.25`, `EP 0.7`, toxic spread grid, parent = `S2-01b` at `40 ms`. This is the parent row that produced four of the four `cap` clearances.

| Row | Toxic | Net `40 ms` | Net `100 ms` | Net vs parent % (95%) | MaxDD | Worst window `40 ms` | Worst window `100 ms` | Verdict | Eligible |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/5` | `off` | `+$321.14` | `+$15.50` | `5% (-82…92)` | `7%` | `-$45.04` | `-$24.79` | `FAIL(G6)` | no |
| `#2/5` | `$0.02` | `+$572.09` | `+$46.86` | `8% (-60…76)` | `7%` | `-$55.79` | `-$22.78` | `APPROVED` | no |
| `#3/5` | `$0.03` | `+$326.33` | `+$86.28` | `26% (-39…92)` | `6%` | `-$47.19` | `-$22.63` | `APPROVED` | no |
| `#4/5` | `$0.04` | `+$314.44` | `+$17.08` | `5% (-71…82)` | `7%` | `-$45.04` | `-$22.78` | `FAIL(G6)` | no |
| `#5/5` | `$0.05` | `+$299.11` | `+$4.34` | `1% (-78…80)` | `7%` | `-$44.18` | `-$22.64` | `FAIL(G2)` | no |

**All five rows keep a positive Net and none is eligible.** Retention is `1–26%`, far below the `50%` bar. Three rows also fail a gate: two read `FAIL(G6)` on a neighbour share of `0%` or `50%`, and one reads `FAIL(G2)` with an out-of-sample Net of `-$1.26`.

**The delay also cuts the tail loss.** The worst window falls from `-$44.18…-$55.79` at `40 ms` to `-$22.63…-$24.79` at `100 ms`, about `50%`. So this row does not reach the same breach at `100 ms`. The cause is the same lost profit, not a safer mechanism. A smaller profit and a smaller tail come from the same trade set.

### 4.3 Latency arm, anchor rows (`S4-L01a-lat100`)

Parent = `S2-01a` at `40 ms`. `4` configs: two flat (bankroll `off`) and two Kelly `$1000` `c 0.25`. Parent = the Stage 3 block of the same name.

| Row | Sizing | EP | Net `40 ms` | Net `100 ms` | Net vs parent % (95%) | MaxDD | Worst window `100 ms` | Verdict | Eligible |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `#1/4` | flat | `0.7` | `+$95.54` | `+$41.36` | `43% (-27…113)` | `53%` | `-$12.39` | `FAIL(G4)` | no |
| `#2/4` | Kelly `$1000` | `0.7` | `+$321.14` | `+$15.50` | `5% (-82…92)` | `7%` | `-$24.79` | `FAIL(G6)` | no |
| `#3/4` | flat | `0.8` | `+$76.37` | `+$49.40` | `65% (-26…156)` | `41%` | `-$12.39` | `FAIL(G3)` | no |
| `#4/4` | Kelly `$1000` | `0.8` | `+$200.55` | `-$21.67` | `-11% (-143…122)` | `7%` | `-$19.93` | `FAIL(G1)` | no |

**Sizing decides the latency damage, not the entry gate.** The two flat rows keep `43%` and `65%` of their Net at `100 ms`. The two Kelly rows keep `5%` and `-11%`. Both flat rows fail on their own record: drawdown `53%` and `41%` against the `25%` bar (G4), and a chronological tail retention of `39%` (G3) for `#3/4`. The two Kelly rows fail G6 and G1.

**Two identical configurations repeat across blocks, to the micro.** `S4-L01a` `#2/4` is the same setting as `S4-L01b` `#1/5`, and both read `+$15.50` with a worst window of `-$24.79`. `S4-L01a` `#4/4` is the same setting as `S4-L02b` `#5/6`, and both read `-$21.67`. This is a third independent determinism check on the binary.

**This closes the latency arm.** All `19` latency configurations that ran are ineligible. Retention across the arm runs from `-82%` to `65%`. Only the two flat rows clear the `50%` bar, and neither is viable on drawdown or tail stability. The frozen `100 ms` premise of PLAN §4.3, which comes from the `769w` stress at `75%` retention, holds only for flat sizing, and there it fails G4.

## 5. Flag state after nine blocks

| Parent row | State | Variant | Tail bound |
| :--- | :--- | :--- | :--- |
| `S2-01b` `#1/5` | `CLEARED` | `S4-01b-cap100` `#1/5` | inside |
| `S2-01b` `#2/5` | `HOLDS-FLAG` | `cap` keeps `45% (-13…103)`, `lat` keeps `8% (-60…76)`. No variant is eligible, and the tox arm has no variant for this row | — |
| `S2-01b` `#3/5` | `CLEARED` | `S4-01b-cap100` `#3/5` | inside |
| `S2-01b` `#4/5` | `CLEARED` | `S4-01b-cap100` `#4/5` | inside |
| `S2-01b` `#5/5` | `CLEARED` | `S4-01b-cap100` `#5/5` | inside |
| `S2-01a` `#2/4` | `CLEARED` | `S4-01a-cap100` `#2/4`, `63% (-5…130)` | inside |
| `S2-01a` `#4/4` | `CLEARED` | `S4-01c-ep08-toxic` `#2/3` (`181% (11…352)`) and `#3/3` (`119% (47…191)`) | breached in both |
| `S2-02b` `#3/6` | `CLEARED` | `S4-02b-cap100` `#3/6` (`54% (-19…128)`) and `S4-02b-tox20000` `#1/4` (`150% (12…288)`) | one inside, one breached |
| `S2-02b` `#4/6` | `CLEARED` | `S4-02b-cap100` `#4/6` (`62% (-42…165)`) and `S4-02b-tox20000` `#2/4` (`218% (-3…439)`) | one inside, one breached |
| `S2-02b` `#5/6` | `CLEARED` | `S4-02b-tox20000` `#3/4` (`181% (11…352)`) | breached |
| `S2-02b` `#6/6` | `CLEARED` | `S4-02b-tox20000` `#4/4` (`236% (7…465)`) | breached |

`10` cleared and `1` holds. All nine summaries now exist, so PLAN §6.3 applies for the first time. No row reads `PENDING` any more.

**The bracket shows how firm each clearance is.** A bracket that holds `100%` says the clearance is a point estimate. The same data cannot separate that variant from its parent.

**`S2-01b` `#2/5` holds its flag.** The only two variants are `cap` at `45%` and `lat` at `8%`, and neither passes the `50%` bar. This is the row the Stage 3 record called out, and the data never cleared it.

**Six of the thirteen supporting rows breach the tail bound.** Five parents are cleared at least in part by such a row, and three of them — `S2-01a` `#4/4`, `S2-02b` `#5/6` and `S2-02b` `#6/6` — are cleared only by such a row. The flag clears on the four conditions of PLAN §6.2, and the worst-window bound is report-only, so the rule is applied as written. The record must not present these clearances as tail-safe. A `HOLDS-FLAG` read for `S2-01a` `#4/4` would need a variant that keeps the worst window inside `-$35.00`, and no Stage 4 variant does.

**No row advances on this read.** The plan asks for a Stage 5 set, not a promotion. Section 8 says what that set needs.

## 6. What this read establishes

- **Verified:** the runner sends the nine pre-registered flag sets, including `-LatencyMs`, and writes `summary.txt` plus a run record per block.
- **Verified:** the report, the tail checker and the dashboard agree on Net, retention, eligibility and flag state for `41` real rows. The log sum matches the summary Net in `41` of `41` rows, with `0` incomplete windows.
- **Verified:** the `$100` cap cuts the `S2-01b` worst window from `-$44.18…-$55.79` to `-$19.83`. The Stage 3 record already held that value for `S2-02a`. The block reproduces it and adds no new evidence.
- **Verified:** the `$100` cap does not hold the `50%` bar at `100 ms`. Net retention is `3–25%`.
- **Verified:** the latency loss is general. All `19` configurations measured at `100 ms` are ineligible. `5` of them read a negative Net. Where the bootstrap was run, the `100 ms` Net sits inside an interval that contains zero.
- **Verified:** at `100 ms` flat sizing keeps `43–65%` of its Net and Kelly `$1000` sizing keeps `-11…8%`. The delay damage follows the sizing, not the entry gate. The two flat rows still fail G4 on drawdown of `53%` and `41%`.
- **Verified:** at `100 ms` the toxic plate keeps `1–26%` of its Net and also halves its worst window, from `-$44.18…-$55.79` to `-$22.63…-$24.79`.
- **Not resolved:** the Net differences between the arms. See §7.
- **Verified:** the `$100` cap leaves a flat row unchanged, to the cent. Its Net and worst window match the parent exactly. The arm only reaches Kelly sizing.
- **Verified:** `S4-01a-cap100` clears the `S2-01a` `#2/4` flag with retention of `63%` and a worst window of `-$19.83`.
- **Verified:** the cap holds in every row of its scope grid. `S4-02b-cap100` reads a worst window of `-$19.72` in its four `$750` and `$1000` rows, and `-$18.56` / `-$15.64` in its two `$500` rows. `#1/6` fails by `$1.06` only because the `$500` bound is `-$17.50`.
- **Verified:** a neighbouring toxic spread does not remove the tail breach. All seven tox rows breach the bound, by `-$4.15` to `-$24.73`. The `S2-01a` `#4/4` parent already breached at `-$39.15` with toxic `off`.
- **Verified:** the toxic spread and the cap pull against each other. On the same grid and the same `$100` cap, toxic `off` reads `+$62.73…+$88.13` with worst window `-$19.72`; toxic `$0.02` reads `+$243.33…+$387.74` with worst window `-$38.56…-$59.73`.
- **Verified:** `9` of `41` rows breach the worst-window bound: `7` tox rows, `1` latency row (`S4-L02b-lat100` `#6/6`), and `1` cap row at the lower `$500` bound.
- **Verified:** flags read `10` cleared and `1` `HOLDS-FLAG` (`S2-01b` `#2/5`). `0` rows stay `PENDING`.
- **Not established:** anything about a regime other than these `903` windows, and any tail-safe clearance. No Stage 4 variant clears a flag and holds the bound at the same time on a row that started outside it.
- **Risk:** `S4-01b-cap100` duplicates four `S2-02a` configurations, and three further rows repeat a row from another block to the cent. Those duplication checks confirm the binary. They add no new evidence.

## 7. Statistical limits

All numbers above come from `903` windows of one market family over `11` days. I tested the same windows in pairs, using the per-window `net_pnl_micro` of each configuration. The brackets in §2–§4 use the same pairing. Each bracket is the interval of the difference, divided by the parent Net.

| Comparison | Net difference | 95% interval | t | Reading |
| :--- | ---: | :--- | ---: | :--- |
| cap `$100` vs `$300`, tox `$0.02` | `-$314.27` | `-$645` to `+$16` | `-1.86` | not resolved |
| tox `$0.05` vs `$0.02`, cap `$100` | `+$77.70` | `-$19` to `+$174` | `+1.58` | not resolved |
| `100 ms` vs `40 ms`, tox `$0.02` | `-$249.73` | `-$396` to `-$104` | `-3.35` | real |

The per-window spread of a paired difference is about `$5.6`, so the standard error of a difference between two blocks is about `$169`. A single Net has a standard error between `$77` and `$237`, depending on the block. Six consequences:

- **The `50%` retention bar is inside the noise.** Retention of `45%` has a 95% interval of about `-13%` to `103%`. The `S2-01b` `#2/5` verdict compares two numbers the data cannot separate.
- **The toxicity ordering is noise.** The `$78` gap between `$0.05` and `$0.02` is carried by `20` windows and is not resolved. There is no measured plateau.
- **The tail is one window.** Every `toxic off` configuration at cap `$100` breaks on the same window at `-$19.83` or `-$19.72`. The loss scales with the stake: about `19%` of the cap at `$100`, and `19%` of `$300` at the parent. So any cap below about `$180` clears the `-$35` bound. The clearance is arithmetic, not a mechanism finding.
- **The toxic gain is the same trade set at higher size.** Toxic `$0.02` adds `50–136%` of Net on the `S4-02b` grid and moves the worst window from `-$19.72` to `-$38.56…-$59.73`. Net and tail grow by the same order. A read that takes the Net gain and ignores the bound takes half of the finding.
- **The brackets in §2–§4 are that same interval, in ratio form.** `S4-02b-cap100` `#3/6` reads `54%` with `-19…128`, and `#4/6` reads `62%` with `-42…165`. Both hold `100%`. The `4`-point margin between them is smaller than the noise, so eligibility must not rank one above the other.
- **The four `S2-02a` clearances are one fact, not four.** They are one sizing change, measured once, on one trade stream, at thresholds that the same data cannot rank. The seven tox clearances rest on two blocks over the same `903` windows, so they are one mechanism, read twice.

### 7.1 Net composition

Read from the per-window `net_pnl_micro` of the same windows, cap `$100`, tox `$0.02`:

| Measure | `40 ms` | `100 ms` |
| :--- | ---: | ---: |
| Windows that trade | `411` of `903` (`46%`) | `451` of `903` (`50%`) |
| Winners / losers | `231` / `180` | `240` / `211` |
| Net of the best `45` windows (`5%`) | `+$431.43` | `+$273.74` |
| Net of the other `858` windows | `-$173.60` | `-$265.64` |
| Net, all `903` | `+$257.83` | `+$8.09` |
| Bootstrap `95%` on Net | `+$72.90` to `+$449.66` | `-$146.94` to `+$162.71` |
| Fees charged | `$0.01` | `$0.00` |
| Settlement component | `-$193.94` | `-$240.43` |

Four readings:

- **The profit lives in `45` windows.** The other `858` windows lose money. The point estimate is positive at `40 ms` and its bootstrap interval excludes zero, but the lower bound is `28%` of the estimate.
- **The cap scales the distribution, it does not reshape it.** Against cap `$300`: Net `x0.45`, per-window spread `x0.41`, settlement `x0.39`. All three move together. Retention of `45%` is a size ratio, not a mechanism result.
- **Latency reshapes it.** Against `40 ms`: Net `x0.03` but spread `x0.79`. The profit collapses while the risk stays. That is a mechanism finding, and it is the strongest result of the stage. At `100 ms` the Net is not different from zero. `S4-L02a-lat100` `#1/4` is the same story: `+$50.48`, bootstrap `-$87.86` to `+$184.99`.
- **Settlement is the largest single cost.** It is `-$193.94` against gross trade profit of `+$451.77`. Fees are effectively zero in this model, so the Net is gross of trading fees. Both points need an audit before any Net is treated as a live return.
- **The scale grid repeats the shape.** At `100 ms` its Net falls to near zero or below, while its per-window spread stays at `55–95%` of the `40 ms` value. The delay removes profit on both the toxic plate and the scale grid. It is a property of the strategy, not of one setting.
- **The delay tax grows with the stake.** The two flat rows keep `43–65%` of their Net at `100 ms`, and their worst window stays at `-$12.39`, the same value as at `40 ms`. The Kelly `$1000` rows keep `-11…8%`. So more size means more of the edge is lost to the delay, and the flat rows give up none of their tail risk.

## 8. Next step

All nine blocks have run and this read is complete. Three items need a decision, not a replay. The paired interval now sits next to every Net-vs-parent figure in §2–§4, so that item is closed:

1. Replace `Retention >= 50%` with an absolute rule. Suggested: `Net > $0`, worst window inside the bound, and a paired interval that excludes zero.
2. Make the worst-window bound a gate, or stop printing it next to `APPROVED`. Today seven rows read `APPROVED` and `FAIL` on the same line.
3. Test the settlement drag before any more parameter work. It costs `43%` of gross trade profit, and no arm in Stage 4 touches it.

No Stage 4 row is a Stage 5 candidate on its own record. The eligible rows that hold the tail bound keep `54–68%` of parent Net, which is a size cut, not a mechanism gain. The rows with the best Net breach the bound. The next test is the settlement drag, then a cap and toxic-spread freeze on fresh windows.

> **[Decision — `2026-12-13`] All three items are closed.** See §9 `A4`. The [Stage 5 pre-registration](../../stage-5/PLAN.md) adopts an absolute rule, makes the worst-window bound a gate (`G7`), and puts the settlement drag first (`G5` back to a gate). Item 1 is not adopted exactly as suggested: the interval is the day-clustered interval on the row's own `Net`, not the parent-relative interval, because a size cut would fail a parent-relative test by construction.

## 9. Amendments

Dated records of a change to a command or a record. `A1`–`A3` change no rule, threshold, gate or pool, and change no number in this file. `A4` records the three decisions taken on `2026-12-13`. They apply from Stage 5 onward and change no Stage 4 value.

### A1 — `2026-12-12` — run command for the tail check

- **What is wrong:** PLAN §9 item 2 reads `py -3 scripts/stage3-tailcheck.py --stage 4`. The script keeps `--dir` at its default of `logs/sweeps/stage-3`. That command reads the Stage 3 summaries and skips every Stage 4 block with `no summary.txt`.
- **Correct command:** `py -3 scripts/stage3-tailcheck.py --stage 4 --dir logs/sweeps/stage-4`.
- **PLAN text:** unchanged. §9 stays as locked `2026-12-12`. This note is the working correction.
- **Effect on readings:** none. Every worst-window value in this file was read with `--dir logs/sweeps/stage-4`. The dashboard builder passes `--dir` itself.
- **Owner action:** none needed. A future pre-registration can put the `--dir` form in the plan text.
- **Resolved `2026-12-12`:** `scripts/stage3-tailcheck.py` now sets `--dir` to `logs/sweeps/stage-4` when `--stage 4` is given and `--dir` is absent. The command in PLAN §9 item 2 works as written. This note stays as the record of why the plan text is not edited.

### A2 — `2026-12-12` — column names for the two retention measures

- **Problem:** the read sheet showed `Retain%` next to `Retain C/R`. `Retain%` was the ratio `Net(variant) / Net(parent)`, over all `903` windows. `Retain C/R` was gate `G3`: chronological-tail retention per window, divided by the random-split median retention. Same word, two measures. `S4-L01a-lat100` `#3/4` shows the clash: Net vs parent `65%`, gate verdict `FAIL(G3)`.
- **Change:** labels only. `Retain%` is now `Net vs parent %`. `Retain C/R` is now `G3 C/R`. The dashboard column `שימור` is now `שימור Net מול הורה`.
- **Numbers:** unchanged. Every value in every table stands as it was. Eligibility still uses the parent ratio (condition 3). Gate `G3` still uses the chronological-tail per-window value.
- **Plan text:** unchanged. `PLAN.md` §6.2 defines both measures. This note records the label change only.

### A3 — `2026-12-12` — paired interval beside every `Net vs parent %`

- **Problem:** `Net vs parent %` is one ratio, so a `54%` clearance next to `62%` reads as a ranking. §7 gives a noise band of about `±$330` for a `$572` parent Net. The ranking is not supported.
- **Change:** every `Net vs parent %` cell now carries its `95%` interval. Method: per-window `Net(variant) - Net(parent)` on the same `903` captures, interval `sum(d) ± t·sd(d)·√n`, divided by the parent Net. `t` uses `902` degrees of freedom.
- **Source:** `py -3 scripts/stage4-paired.py --dir logs/sweeps/stage-4 --parent-dir logs/sweeps/stage-3 --json tournament/stage-4/dashboard/paired.json`.
- **Check:** `S4-L02b-lat100` `#3/6` reads a paired difference of `-$99.06`, the same value as §4.1. `S4-01b-cap100` `#2/5` reads `-$314.27`, the same value as §7.
- **Numbers and thresholds:** unchanged. Every Net, ratio, verdict and eligibility value stands as it was. A row whose parent Net is not positive keeps `—`.
- **Dashboard:** the column `שימור Net מול הורה` shows the same interval, read from `paired.json`.

### A4 — `2026-12-13` — the three Stage 5 decisions

- **What these close:** the three open items in §8. The rules themselves live in [`../../stage-5/PLAN.md`](../../stage-5/PLAN.md) §3. This note records the decision and its effect on this file.
- **Item 1 — retention rule.** The parent-relative `Retention >= 50%` bar is retired from Stage 5 onward. A row now needs the lower bound of its own day-clustered `95%` interval on `Net` above zero, at `40 ms` and at `100 ms`. Reason: §7 puts the `50%` bar inside its own interval (`45%` reads `-13…103%`), and the bar rewards a size cut. Gate `G3` keeps its own `50%` bar; the two measures were never the same one (see `A2`).
- **Item 2 — worst-window bound.** The bound is a gate from Stage 5 onward (`G7`). The value is the one `scripts/stage3-tailcheck.py` already prints: `-$12.50` on Track A, `-3.5%` of the bankroll on Track B. No threshold changed. Stage 4 verdicts stay as published: `G7` is not applied back to them, and `9` Stage 4 rows keep their `APPROVED` reading beside a breached bound.
- **Item 3 — settlement drag.** `G5` returns to a gate with its existing caps (drag `<= 30%`, tail `<= 50%`), and it is measured before any latency replay. On the `7` Stage 5 candidate settings it reads drag `28–61%` and tail `56–85%`, so all `7` fail. The next work is the settlement mechanism (dust trap and pre-expiry book collapse), not parameter tuning.
- **Stage 5 set.** `14` rows advance under `PLAN.md` §6.4. `G7` removes `S2-01a` `#4/4`, `S2-02b` `#5/6` and `S2-02b` `#6/6`, whose only variants breach the bound. `11` rows remain, and they collapse to `7` unique settings, because `V1`, `V3` and `V4` each appear under two or three row names.
- **Effect on this file:** none. No `Net`, ratio, gate, verdict, eligibility value or flag state changes. Every number in §2–§7 stands as read on `2026-12-12`.
