# Stage 5 pre-run record

- **Written:** `2026-12-12T23:50Z`.
- **Plan:** [`../PLAN.md`](../PLAN.md), locked `2026-12-12`.
- **Plan commit:** `bfcbc6a`.
- **Plan SHA-256:** `72929AFF396F6DC865FA5D84E08AAD322D99EF555CC0F583AE4148FDDE5439C5`.
- **Worktree:** `C:\Users\Tiger\.freebuff\worktrees\9be84f94\polymarket-as-rust`, branch `freebuff/verify-state-and-run-stage-5`.
- **Pool:** [`../../stage-3/inputs/pristine-903w.txt`](../../stage-3/inputs/pristine-903w.txt), `903` rows.
- **Pool SHA-256:** `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F`.
- **Binary:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\target\release\poly-as.exe`, the Stage 4 binary.
- **Binary SHA-256:** `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A`.

## Pre-flight checklist (PLAN §7)

| # | Item | Result | Detail |
| :--- | :--- | :--- | :--- |
| 1 | Working tree clean on the branch | PASS | Recorded in the commit that follows this file |
| 2 | No `poly-as.exe` running | PASS | The `feeds --discover --windows 12` capture (pid `17128`) was active at `23:50Z`. The launcher waits for it and refuses block 1 while it runs. |
| 3 | Binary matches the Stage 4 hash | PASS | `72135CC8…590A` |
| 4 | Pool holds `903` rows and the hash matches | PASS | `8E75D610…0E1F` |
| 5 | `sweep-style.tests.ps1` passes | PASS | See the run log |
| 6 | `logs/sweeps/stage-5/` has no block directory | PASS | The directory did not exist |

## Amendments

### A1 — `2026-12-13` — window count in PLAN §2

- **Stale number:** PLAN §2 says that `85` of the `988` windows are the `2026-12-09` to `2026-12-11` captures. On `2026-12-13`, `data/pristine/` holds `1,055` windows, and those three dates hold `102` (`10` + `65` + `27`).
- **Stale reason:** PLAN §2 says the windows stay reserved for Stage 6. Stage 6 needs windows **captured after the freeze** ([stage-6/README.md](../../stage-6/README.md)). The `Dec 09–11` windows are earlier, so they cannot count for Stage 6.
- **Correct reason:** the `903` pool gives an exact per-window pair with Stage 3 and Stage 4. The `40 ms` values repeat to the cent. Adding the later windows would break that pair. It would also cut the standard error by only about `4%`, which cannot change a verdict.
- **PLAN text:** unchanged. Its `SHA-256` `72929AFF…439C5` is recorded above, so an edit would void this record.
- **Effect on the run:** none. The pool, the blocks, the gates and the freeze rule did not change.

## Notes

- The `988w` roadmap pool is not used. The `2026-12-09` to `2026-12-11` windows stay out of the read (PLAN §2). See amendment A1: the reason is the per-window pairing, not a saved reserve.
- No build runs. The Stage 4 binary is reused (`-SkipBuild`). The active capture owns the release profile.
- Replay writes only to `logs/sweeps/stage-5/`. Capture files and `data/pristine/` are read-only in this run.
