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

### A2 — `2026-12-13` — `F4` rule text and the interval unit

- **What PLAN §5.1 says:** `F4` tests a paired `95%` interval of `Net(100) - Net(40)` that excludes zero. The interval uses `t` with `902` degrees of freedom.
- **Why that text cannot stand:** `F2` requires `Net(100) > 0` and `F3` requires retention `>= 50%`. With both, `Net(100) - Net(40)` is always negative. So the text can only pass when the loss is large and certain. It fails a cell that keeps its Net. The rule rewards latency damage.
- **What the code ran:** [`scripts/stage5-report.py`](../../../scripts/stage5-report.py) resamples the `903` per-window `net_pnl_micro` values of the `100 ms` row `10,000` times. It uses seed `20261212`. `F4` passes when the `2.5%` quantile is above `0`.
- **Ruling:** `F4` means "the `100 ms` Net has a bootstrap lower bound above `0`". The code is correct. The PLAN text is superseded on this point. The gate keeps its name, its place and its purpose. No gate is added, removed or relaxed.
- **Second defect:** the bootstrap treats the windows as independent. `903` five-minute windows over `11` UTC days are not independent. The correct unit is the UTC day. A future stage must resample the `11` days, not the `903` windows. A window-level interval is too narrow, so it passes too easily. Stage 6 already uses `Day CI95`.
- **Effect on the read:** none. All `9` cells read a lower bound of `-0.10` to `-0.20`. `F4` passes `0/9`. `F3` fails `9/9`. The freeze result stays `NO-FREEZE`. The pool, the blocks and `F0`–`F6` do not change.
- **Plan text:** unchanged. Its `SHA-256` `72929AFF…439C5` stands. A new pre-registration is needed before anyone applies `F4` to a new decision.

## Notes

- The `988w` roadmap pool is not used. The `2026-12-09` to `2026-12-11` windows stay out of the read (PLAN §2). See amendment A1: the reason is the per-window pairing, not a saved reserve.
- No build runs. The Stage 4 binary is reused (`-SkipBuild`). The active capture owns the release profile.
- Replay writes only to `logs/sweeps/stage-5/`. Capture files and `data/pristine/` are read-only in this run.
