# Stage 5 — Candidate Freeze and Dual-Track `Twin 2` Latency

- **Status:** [`LOCKED`](PLAN.md) — pre-registered `2026-12-12`. Read complete `2026-12-13`: `NO-FREEZE`.
- **Pool:** `903` pristine windows, [../stage-3/inputs/pristine-903w.txt](../stage-3/inputs/pristine-903w.txt). No new windows. The read keeps the same windows as Stage 3 and Stage 4, so the paired `40 ms` values match to the cent.
- **Set:** the `14` Stage 4 advancing rows, reduced to `9` unique configurations.
- **Design:** every configuration replays at `40 / 100 / 250 ms` wire delay. `6` blocks, `27` rows.
- **Gate:** `F0`–`F6` in [PLAN.md](PLAN.md) §5, with `F4` read as amendment `A2` in the [pre-run record](ledger/pre-run-record.md). `100 ms` Net `> $0`, retention `>= 50%`, a bootstrap lower bound of the `100 ms` Net above zero, `MaxDD <= 25%`, and `G6` neighbours. `250 ms` is reported.
- **Outcome:** `FREEZE` one Track B candidate, or `NO-FREEZE`. Track A freezes nothing.

## Files

| Path | Content |
| :--- | :--- |
| [`PLAN.md`](PLAN.md) | Locked pre-registration: set, commands, gates, freeze rule, deviations |
| `ledger/pre-run-record.md` | Commit, binary hash, pool hash, plan hash, checklist |
| `ledger/results.md` | Read sheet and freeze decision |
| `ledger/post-read-tests.md` | Day-level retest and settlement drag |
| `dashboard/` | Result page in the Stage 3 style |
| `inputs/` | Empty. The pool is the Stage 3 list |

## Window count (`2026-12-13`)

`data/pristine/` holds `1,055` windows over `16` UTC dates. The Stage 5 pool holds the first `903` (`Nov 28–Dec 08`). `Dec 09–11` now holds `102` windows (`10` + `65` + `27`), not the `85` in PLAN §2. That text stays as written, because its hash is recorded. The amendment in [`ledger/pre-run-record.md`](ledger/pre-run-record.md) §A1 records the new count.

Those `102` windows cannot serve Stage 6 in any case. Stage 6 needs windows **captured after the freeze**, and these were captured before it. So the reason to keep them out of Stage 5 is the exact per-window pairing with Stage 3, not a saved reserve.

## Cell ids

This page, the read sheet and [PLAN.md](PLAN.md) §3 use the same ids `C1–C9`. An earlier read sheet numbered the cells by `100 ms` Net rank. That is fixed. The ids now follow plan order.

## Owner notes

Stage 4 left no candidate: all `19` latency cells read ineligible at `100 ms`. Stage 5 therefore tests the advancing set, not one chosen row. A `NO-FREEZE` result is expected if the Stage 4 latency loss holds. It is a real result and it blocks Stage 6.
