# Stage 3 results — read of `2026-12-11`

- **Status:** `COMPLETE`. All seven blocks ran. All `26` rows scored.
- **Plan:** [`PLAN.md`](../PLAN.md), locked `2026-12-11`, unchanged after the read (`SHA-256` `B15A1AB2…0285`).
- **Pool:** [`inputs/pristine-903w.txt`](../inputs/pristine-903w.txt), unchanged after the read (`SHA-256` `8E75D610…0E1F`).
- **Binary:** `target/release/poly-as.exe`, `SHA-256` `72135CC8…590A`, mtime `2026-12-10T03:34:41+02:00`. No Rust commit landed between the binary build and the run.
- **Commands:** the seven commands of `PLAN.md` §5, `-Workers 12`, about `2 h 54 min` of wall clock (`10,409 s` of block time).

## 1. Input integrity

Each claim below was checked against the files under `logs/sweeps/stage-3/`.

| Check | Result |
| :--- | :--- |
| Seven block directories | `7` of `7` |
| Captures per block | `903` in every block |
| Pool windows present in every block | `903` of `903`, `0` missing, `0` extra |
| Windows per configuration row | `903`, `0` incomplete (`window_end.complete = false`) |
| Config set per block versus Stage 2 gatefix | identical stems in all `7` blocks, `26` configs in total |
| Empty log files | `0` |
| `sweep-run-record.json` `input_list` | `tournament/stage-3/inputs/pristine-903w.txt` in all `7` blocks |
| `sweep-run-record.json` `windows` | `903` in all `7` blocks |
| Sum of `net_pnl_micro` over the `window_end` rows | matches the row Net in `26` of `26` rows (`scripts/stage3-tailcheck.py`: `rows=26 sum_ok=26 void=0`) |
| `G5` report-only | active. Approved rows carry drag `29–62%` and tail drag `56–87%`, so `G5` did not gate |

Two values are not recorded in the run files: the `-G5ReportOnly` flag itself and the wall-clock start. The `G5` reading above is indirect evidence that the flag applied.

## 2. Read sheet

`py -3 scripts/stage3-report.py`: `rows=26 approved=15 blocks absent=0 windows!=903=0`.

The report lists `15` approved rows. Track A has `0`. Track B has `15`. The top row is `S2-01b` `#2/5` at `+$572.09`.

## 3. Tail check

`py -3 scripts/stage3-tailcheck.py` reads every complete `window_end` row, sums the net, and compares the worst single window with the track bound.

| Row | Track | Net `0%` | Worst window | Bound | Tail |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `S2-01b` `#2/5` | B | `+572.09` | `-55.79` | `-35.00` | FAIL |
| `S2-01b` `#3/5` | B | `+326.33` | `-47.19` | `-35.00` | FAIL |
| `S2-01a` `#2/4` | B | `+321.14` | `-45.04` | `-35.00` | FAIL |
| `S2-01b` `#1/5` | B | `+321.14` | `-45.04` | `-35.00` | FAIL |
| `S2-01b` `#4/5` | B | `+314.44` | `-45.04` | `-35.00` | FAIL |
| `S2-01b` `#5/5` | B | `+299.11` | `-44.18` | `-35.00` | FAIL |
| `S2-02a` `#2/4` | B | `+257.83` | `-19.83` | `-35.00` | PASS |
| `S2-02a` `#3/4` | B | `+220.11` | `-19.83` | `-35.00` | PASS |
| `S2-02a` `#4/4` | B | `+215.23` | `-19.83` | `-35.00` | PASS |
| `S2-01a` `#4/4` | B | `+200.55` | `-39.15` | `-35.00` | FAIL |
| `S2-02b` `#5/6` | B | `+200.55` | `-39.15` | `-35.00` | FAIL |
| `S2-02b` `#6/6` | B | `+164.36` | `-40.60` | `-35.00` | FAIL |
| `S2-02b` `#3/6` | B | `+162.24` | `-34.80` | `-26.25` | FAIL |
| `S2-02b` `#4/6` | B | `+139.40` | `-31.61` | `-26.25` | FAIL |
| `S2-02a` `#1/4` | B | `+201.60` | `-19.83` | `-35.00` | PASS |

Track A rows `S2-04a` `#1/2` (`-6.24`) and `#2/2` (`-7.65`) clear the `-$12.50` bound. Both fail `G4`, so step 1 of `PLAN.md` §6.3 removes them first.

Reserve and diagnostic rows take no bound and read `n/a`.

## 4. Selection per `PLAN.md` §6.3

1. **Drop non-`APPROVED`.** `15` of `26` rows stay.
2. **Drop tail failures.** `11` rows fail the track bound. `4` stay, all in Track B.
3. **Rank by Net `0%`.** The four Nets differ, so no tie-break applies.

| Rank | Row | Net `0%` | ROI | MaxDD | Worst window |
| ---: | :--- | ---: | ---: | ---: | ---: |
| 1 | `S2-02a` `#2/4` | `+$257.83` | `4.04%` | `6%` | `-$19.83` |
| 2 | `S2-02a` `#3/4` | `+$220.11` | `3.60%` | `8%` | `-$19.83` |
| 3 | `S2-02a` `#4/4` | `+$215.23` | `3.49%` | `9%` | `-$19.83` |
| 4 | `S2-02a` `#1/4` | `+$201.60` | `3.26%` | `7%` | `-$19.83` |

## 5. Finalists

| Track | Finalist | Setting | Net `0%` | MaxDD | Worst window | Bound |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| A | **none** | No canary row passed `G4` | — | — | — | `-$12.50` |
| B | **`S2-02a` `#2/4`** | Kelly, EP `0.7`, bankroll `$1000`, `c = 0.25`, toxic spread `$0.02`, max entry `$0.65`, entry cutoff `120 s` | `+$257.83` | `6%` | `-$19.83` | `-$35.00` |

Track A records `none` under §6.3 step 6. `S2-04a` `#1/2` reads MaxDD `33%` and `#2/2` reads `38%`. Both exceed the `25%` gate. The reserve was not promoted and no gate was relaxed.

## 6. What this read establishes, and what it does not

- **Verified:** the highest-Net Kelly rows are the least robust. `S2-01b` `#2/5` earns `+$572.09` but loses `$55.79` in its worst window, `$20.79` past the bound. `S2-01a` `#2/4` and `S2-01b` `#1/5` are the same configuration, and they read the same Net and the same worst window, which confirms deterministic replay.
- **Verified:** `S2-02a` `#2/4`–`#4/4` share one worst window at `-$19.83` and stay inside `$35.00`. That is `1.98%` of bankroll.
- **Not established:** forward profitability. All `903` windows were previously seen by closed campaigns. This pool supplies `0` new out-of-sample windows.
- **Risk:** `S2-02a` has `4` configurations and only `1` toxic-spread value differs from the neighbours. The `$0.02` row ranks first, `$0.04` third, and `off` fourth. The plateau is shallow, so the ranking rests on a small spread.

## 7. Amendment — 2026-12-11 (retroactive, operator directive)

§6.3 steps 2 and 4 are superseded (see [PLAN.md](../PLAN.md) amendment banner). The worst-window tail bound no longer disqualifies any configuration at any stage, and no one-finalist-per-track cap applies at this stage. The read above (§§1–6) stays published unchanged as the historical record. Re-reading the same `903`-window logs under the amended rule:

| Pool after amendment | Count | Rows |
| --- | ---: | :--- |
| Approved, unflagged | `4` | `S2-02a` `#1/4`–`#4/4` (worst window `-$19.83`, inside the former bound) |
| Approved, `TAIL-REVIEW` flag | `11` | `S2-01b` `#1/5`, `#2/5`, `#3/5`, `#4/5`, `#5/5`; `S2-01a` `#2/4`, `#4/4`; `S2-02b` `#3/6`, `#4/6`, `#5/6`, `#6/6` |
| Track A | `0` | Both canary rows still fail `G4` (MaxDD `33%` / `38%`) and do not advance |

All `15` approved rows advance to Stage 4. The `11` flagged rows carry a mandatory Stage 4 mechanism review (sizing-cap variant, neighbouring toxic spread, `100ms` replay); a flagged configuration is not a live candidate until that review clears a fixed variant. Net ranking is report-only: the top Net overall is the flagged `S2-01b` `#2/5` at `+$572.09` (worst window `-$55.79`). Single-candidate freeze applies only before Stage 6, by the pre-registered freeze rule (100ms pass, then plateau centre, then tail/MaxDD tie-breaks), not by Net argmax.
