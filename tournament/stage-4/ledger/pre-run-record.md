# Stage 4 pre-run record

- **Written:** `2026-12-12`, before command 1.
- **Status:** `COMPLETE` — `9` of `9` blocks ran on `2026-12-12`, one at a time. `41` of `41` configurations scored. Read: [results.md](results.md).
- **Plan:** [`PLAN.md`](../PLAN.md).

## Inputs

Fill this table from `pwsh -NoProfile -File scripts/run-stage4.ps1 -DryRun` and from the first log header.

| Item | Value |
| :--- | :--- |
| Repository commit | `36c57f6` (`main`, the checkout that holds `data/pristine/`) |
| Plan SHA-256 | `DBE1017DD766C340B5020AEF857D34F8D19D273FB482361ED4B3D99CB0FFA115` |
| Pool | [`../stage-3/inputs/pristine-903w.txt`](../../stage-3/inputs/pristine-903w.txt), `903` rows, `11` UTC dates |
| Pool SHA-256 | `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F` |
| Release binary | `target/release/poly-as.exe` |
| Binary SHA-256 | `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A` |
| Run start (UTC) | `2026-12-12T00:45:46Z` |

## Blocks

Nine blocks, run one at a time, `-G5ReportOnly` on each.

| # | Block | Arm | Rows |
| ---: | :--- | :--- | ---: |
| 1 | `S4-01a-cap100` | cap `$100` | `4` |
| 2 | `S4-01b-cap100` | cap `$100` | `5` |
| 3 | `S4-02b-cap100` | cap `$100` | `6` |
| 4 | `S4-01c-ep08-toxic` | tox neighbour | `3` |
| 5 | `S4-02b-tox20000` | tox neighbour | `4` |
| 6 | `S4-L01a-lat100` | `100 ms` | `4` |
| 7 | `S4-L01b-lat100` | `100 ms` | `5` |
| 8 | `S4-L02a-lat100` | `100 ms` | `4` |
| 9 | `S4-L02b-lat100` | `100 ms` | `6` |
| | **Total** | | **`41`** |

## Pre-run checklist

| # | Item | Result |
| ---: | :--- | :--- |
| 1 | Working tree clean | `PENDING` |
| 2 | No `poly-as.exe` process running | `PENDING` |
| 3 | Release binary matches the current Rust source | `PENDING` |
| 4 | Pool has `903` rows and the pinned hash | `PENDING` |
| 5 | `scripts/sweep-style.tests.ps1` passes | `PENDING` |
| 6 | `logs/sweeps/stage-4/` empty | `PENDING` |
| 7 | Nine blocks, each with `-G5ReportOnly` | `PENDING` |

## Result slots

Fill these after the read. Keep the raw `summary.txt` files local.

| Block | Windows | Approved | Eligible | Notes |
| :--- | ---: | ---: | ---: | :--- |
| `S4-01a-cap100` | `903` | `2` | `1` | Cap does not touch the flat rows. `#2/4` clears `S2-01a` `#2/4` at `63%` retention |
| `S4-01b-cap100` | `903` | `5` | `4` | cap `$100` cuts the worst window to `-$19.83` |
| `S4-02b-cap100` | `903` | `4` | `2` | `#3/6` `54%` and `#4/6` `62%` clear `S2-02b`. `#1/6` fails `G6` at `50%` neighbours and breaches its `$500` bound by `$1.06`, `#2/6` fails `G2` |
| `S4-01c-ep08-toxic` | `903` | `3` | `3` | All three eligible and all three breach the tail bound, `-$39.15` to `-$51.90`. `#2/3` (`$0.02`) reads `+$363.67`, the parent row twice over |
| `S4-02b-tox20000` | `903` | `4` | `4` | Net `150–236%` of parent, best `+$387.74`. All four breach the tail bound, `-$38.56` to `-$59.73` |
| `S4-L01a-lat100` | `903` | `0` | `0` | Flat rows keep `43–65%` of Net, Kelly rows `-11…8%`. All `4` fail a gate |
| `S4-L01b-lat100` | `903` | `2` | `0` | `100 ms` keeps `1–26%` of Net, and halves the worst window to `-$22.63…-$24.79` |
| `S4-L02a-lat100` | `903` | `2` | `0` | `100 ms` keeps only `3–25%` of Net |
| `S4-L02b-lat100` | `903` | `0` | `0` | `100 ms` turns `4` of `6` grid rows negative. `#6/6` breaches the tail bound |

| Decision | Value |
| :--- | :--- |
| Flags cleared | `10`: `S2-01b` `#1/5`, `#3/5`, `#4/5`, `#5/5`; `S2-01a` `#2/4`; `S2-01a` `#4/4`; `S2-02b` `#3/6`–`#6/6`. See results.md §5 |
| Flags holding | `1`: `S2-01b` `#2/5`. `cap` keeps `45%` and `lat` keeps `8%`, so no variant is eligible. `0` rows stay `PENDING` |
| Tail bound | `9` of `41` rows breach it: `7` tox rows, `S4-L02b-lat100` `#6/6`, and `S4-02b-cap100` `#1/6` against the lower `$500` bound |
| Latency arm | closed. `19` of `19` rows at `100 ms` are ineligible |
| Stage 5 set | not decided. No row is a candidate on its own record |
