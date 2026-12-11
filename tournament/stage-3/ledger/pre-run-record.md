# Stage 3 pre-run record

- **Written:** `2026-12-11`, before command 1.
- **Read date:** `2026-12-11`. All seven blocks finished at `06:58` local time.
- **Status:** `COMPLETE`. Results and finalists: [results.md](results.md).

## Inputs

| Item | Value |
| :--- | :--- |
| Repository commit | `47f0e35` (`main`, after PR #227 and PR #228) |
| Plan | [`PLAN.md`](../PLAN.md), locked `2026-12-11` |
| Pool | [`inputs/pristine-903w.txt`](../inputs/pristine-903w.txt), `903` rows, `11` UTC dates |
| Pool SHA-256 | `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F` |
| Plan SHA-256 | `B15A1AB2C44EEA6EE95B08DBA0CA61187FDD3DFF792FAA0779C2F6EC8BFC0285` |
| Release binary | `target/release/poly-as.exe` |
| Binary SHA-256 | `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A` |
| Binary time | `2026-12-10T03:34:41+02:00` |
| Last Rust source change | `b417328 2026-12-10T02:10:16+02:00 fix(kelly): reject a probe floor above the warmup prior` |
| Cargo check | `cargo build --release -p cli --bin poly-as` reported `Finished` in `0.48 s` and did not relink. The binary matches the current Rust source. |

The dashboard prints the same two hashes. If either value changes before command 1, this record is superseded.

## Blocks

Seven commands, run one at a time, `-G5ReportOnly` on each.

| # | Block | Rows | Track mix |
| ---: | :--- | ---: | :--- |
| 1 | `S2-01a-anchor-and-kelly-prob` | `4` | `2` B, `2` A reserve |
| 2 | `S2-01b-kelly-ep07-toxic-plateau` | `5` | B |
| 3 | `S2-02a-kelly-ep07-cap100` | `4` | B |
| 4 | `S2-02b-kelly-scale-grid` | `6` | B |
| 5 | `S2-04a-small-safe-canary` | `2` | A |
| 6 | `S2-04d-leg1-const-notional` | `4` | diagnostic |
| 7 | `S2-05d-maxpair-970k` | `1` | A reserve |
| | **Total** | **`26`** | |

## Pre-run checklist

| # | Item | Result `2026-12-11` |
| ---: | :--- | :--- |
| 1 | Working tree clean, branch level with `origin/main` | PASS |
| 2 | No `poly-as.exe` process running | PASS |
| 3 | Release binary matches the current Rust source | PASS, cargo reported up to date |
| 4 | Pool has `903` rows, every path resolves | PASS, `0` missing |
| 5 | Manifest reports `978` windows | PASS |
| 6 | `logs/sweeps/stage-3/` empty | PASS |
| 7 | Seven commands, each with `-G5ReportOnly` | PASS, `7` of `7` |

## Tail check

PLAN.md section 6.3 reads the worst window from the run, not from the summary. Run:

```powershell
py -3 scripts/stage3-tailcheck.py
```

It sums `net_pnl_micro` over the complete `window_end` rows of each row, prints the sum beside the row Net, and marks a row `VOID` on a mismatch, an incomplete window or an unreadable log. Rows in both tracks get a tail verdict against `-$12.50` (A) or `-3.5%` of bankroll (B).

Tested on `logs/sweeps/stage2-gatefix` (`2026-12-11`): `26` rows, `26` sums matched, `0` void. The worst window of `S2-04a` `#1/2` read `-$6.24`, the same value `PLAN.md` §2 records from Stage 2.

## Result slots

Fill these after the read. Keep the raw `summary.txt` files local.

| Block | Windows | Approved | Notes |
| :--- | ---: | ---: | :--- |
| `S2-01a` | `903` | `2` | `#2/4` and `#4/4` approved, both fail the tail bound (`-$45.04`, `-$39.15`) |
| `S2-01b` | `903` | `5` | all `5` approved, all `5` fail the tail bound |
| `S2-02a` | `903` | `4` | all `4` approved and inside the bound. Worst window `-$19.83` |
| `S2-02b` | `903` | `4` | `#3/6`–`#6/6` approved, all `4` fail the tail bound |
| `S2-04a` | `903` | `0` | both rows fail `G4` (MaxDD `33%`, `38%`) |
| `S2-04d` | `903` | `0` | diagnostic rows, all fail `G4` |
| `S2-05d` | `903` | `0` | reserve row, fails `G4` |

| Decision | Value |
| :--- | :--- |
| Track A finalist | **none**. No canary row passed `G4` |
| Track B finalist | **`S2-02a` `#2/4`**: `+$257.83`, MaxDD `6%`, worst window `-$19.83` |
| Outcome note | `15` of `26` rows approved. `11` of those fail the tail bound. `4` survive |
