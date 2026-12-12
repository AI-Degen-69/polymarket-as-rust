# Stage 5 — Candidate Freeze and Dual-Track `Twin 2` Latency

- **Status:** [`LOCKED`](PLAN.md) — pre-registered `2026-12-12`, run started after pre-flight.
- **Pool:** `903` pristine windows, [../stage-3/inputs/pristine-903w.txt](../stage-3/inputs/pristine-903w.txt). No new windows. The `Dec 09–11` captures stay reserved for Stage 6.
- **Set:** the `14` Stage 4 advancing rows, reduced to `9` unique configurations.
- **Design:** every configuration replays at `40 / 100 / 250 ms` wire delay. `6` blocks, `27` rows.
- **Gate:** `F0`–`F6` in [PLAN.md](PLAN.md) §5. `100 ms` Net `> $0`, retention `>= 50%`, a paired interval that excludes zero, `MaxDD <= 25%`, and `G6` neighbours. `250 ms` is reported.
- **Outcome:** `FREEZE` one Track B candidate, or `NO-FREEZE`. Track A freezes nothing.

## Files

| Path | Content |
| :--- | :--- |
| [`PLAN.md`](PLAN.md) | Locked pre-registration: set, commands, gates, freeze rule, deviations |
| `ledger/pre-run-record.md` | Commit, binary hash, pool hash, plan hash, checklist |
| `ledger/results.md` | Read sheet and freeze decision |
| `dashboard/` | Result page in the Stage 3 style |
| `inputs/` | Empty. The pool is the Stage 3 list |

## Owner notes

Stage 4 left no candidate: all `19` latency cells read ineligible at `100 ms`. Stage 5 therefore tests the advancing set, not one chosen row. A `NO-FREEZE` result is expected if the Stage 4 latency loss holds. It is a real result and it blocks Stage 6.
