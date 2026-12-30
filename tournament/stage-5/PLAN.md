# Stage 5 — Delay Envelope (`5 / 20 / 40 / 60 ms`) & Benchmark Comparison: Pre-Registration

- **Status:** `LOCKED` — approved by operator on `2026-12-14` (amended with Benchmark control arm and post-read freeze decision), before any Stage 5 replay. Not run.
- **Pool:** the pinned `903`-window pool, [`../stage-3/inputs/pristine-903w.txt`](../stage-3/inputs/pristine-903w.txt), `SHA-256` `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F` (`11` UTC dates: `2026-11-28` to `2026-12-08`).
- **Virgin OOS protection:** `0` virgin windows (`2026-12-09` onward; `181` verified across `6` UTC dates as of `2026-12-14`) are touched by Stage 5. They remain sealed for Stage 6.
- **Roster:** `13` unique Track B Kelly configurations (`12` unique from Stage 4's `14` eligible rows + operator-approved carry-in of unflagged Stage 3 finalist `46-b` / `63-b`) **plus `2` non-Kelly Benchmark controls** (`DEFAULTS.json` `44-c` + `Flat EP=0.7` `44-a`), organized into `5` blocks (`16` rows per delay level, including `1` intentional determinism cross-check `65-b == 66-c`).
- **Runs:** `15` new blocks (`71`–`85`, `48` configuration runs = `43,344` window replays) across `3` new delay levels (`20 ms` Ireland, `5 ms` London, `60 ms` stress), anchored against Stage 4's verified `40 ms` runs on the same `903w` pool.
- **Freeze decision:** No freeze headcount or winner is locked before reading Stage 5 results. The operator reviews the complete Stage 5 results and benchmark deltas first, then decides who and how many configurations freeze into Stage 6 (before unlocking Stage 6's virgin pool).
- **Binding rule:** no threshold, pool, or block changes after the first Stage 5 `summary.txt` exists.

> **Labels:** **[Decision]** locked rule. **[Verified Fact]** checked against repository state or prior stage records. **[Plan]** execution step not yet run.

---

## 1. What Stage 5 Answers

**[Decision] Primary questions.**
1. Which Track B Kelly configurations stay profitable and maintain positive UTC-day 95% confidence under the verified AWS `eu-west-1` (`Ireland delay 20 ms`) operating point and across the full `5–60 ms` delay range (including `60 ms` bad-network stress)?
2. How much extra dollar value does AWS `eu-west-2` (`London delay 5 ms`, post-KYC/KYB co-location) add over `Ireland delay 20 ms`?
3. How much real risk-adjusted edge do the Kelly + Toxic + Cap candidates deliver **above the `DEFAULTS.json` and `Flat EP=0.7` Benchmarks** on the exact same `903` windows at every delay?

**[Verified Fact] Zero new out-of-sample windows.** Stage 5 replays the exact `903` windows from Stages 3 and 4. Only Stage 6 (`>= 300` virgin pristine windows across `>= 3` UTC dates) provides clean OOS proof.

**[Verified Fact] Delay grounding:**
- **AWS `eu-west-1` paired 5-minute smoke test (`2026-12-14`, `n=100` REST / `~397k` WS):** CLOB WS `11.7 ms` p50 / `16.7 ms` p95 RTT (`~6–8 ms` one-way), CLOB REST `22.2 ms` p50 / `27.2 ms` p95 RTT (`~11–14 ms` one-way), `chrony` clock offset `< 0.02 ms`, `0` Binance WS drops ([docs/operations/aws-eu-west-1-latency-feasibility.md](../../docs/operations/aws-eu-west-1-latency-feasibility.md)). Combined WS-in + sign + REST-out maps to **`20 ms`** (`Ireland delay`).
- **AWS `eu-west-2` (`euw2-az1`, London) official Polymarket docs:** Primary CLOB servers live in `eu-west-2` (`euw2-az1`), with KYC/KYB co-location open to individual traders and market makers (`api-reference/geoblock#server-infrastructure-and-co-location`). Eliminating the `~10–12 ms` Dublin↔London fiber hop maps to **`5 ms`** (`London delay`).
- **Default baseline (`40 ms`):** Already measured on the exact `903w` pool in Stage 4 (`0` extra compute).
- **Upper stress (`60 ms`):** Matches home Israel p95 / congested European routing (`~2.5×` AWS Ireland p95). Stage 4 already proved `100 ms` fails `19/19` Kelly configs (`t = -3.35`), so `100 ms` is retired as a Track B gate.

---

## 2. Candidate Roster & Benchmark Controls (`15` Unique Configs, `16` Rows per Delay)

**[Decision]** Stage 4's `14` eligible rows contain two exact duplicates (`62-b == 63-a` and `65-b == 66-c`), leaving `12` unique configs. Operator approved including **`46-b` (`63-b`)** (`+$257.83`, `6%` MaxDD, `-$19.83` worst window) and adding the **`S5-00-bench` Benchmark block** (`DEFAULTS.json` + `Flat EP=0.7`) at every delay level.

| Grid | Family | Canonical Sources | Parameters (`DEFAULTS` for all others) | Rows | Stage 4 `40 ms` Anchor Net |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `00` (`bench`) | Benchmark (Control) | `44-a` (`62-a`), `44-c` (`DEFAULTS.json`) | `Bankroll=off ($50 flat)`, `EP=0.7, 0.8`, `Tox=off` | `2` | `+$95.54`, `+$76.37` |
| `01b` (`ktoxic`) | A — Cap `$100` | `63-a` (`=62-b`), `46-b` (`63-b`), `63-c`, `63-d`, `63-e` | `Bankroll=large ($1000)`, `EP=0.7`, `c=0.25`, `Cap=$100`, `Tox=off,$0.02,$0.03,$0.04,$0.05`, `AdmitCxl=false` | `5` | `+$180.13..+$257.83` |
| `02b` (`capscale`) | A — Cap `$100` | `64-c`, `64-d` | `Bankroll=$750`, `EP=0.8`, `c=0.25,0.30`, `Cap=$100`, `Tox=off` | `2` | `+$85.96..+$88.13` |
| `01c` (`ep08tox`) | B — Cap `$300` | `65-a`, `65-b`, `65-c` | `Bankroll=large ($1000)`, `EP=0.8`, `c=0.25`, `Cap=$300`, `Tox=off,$0.02,$0.03` | `3` | `+$200.55..+$363.67` |
| `02c` (`toxscale`) | B — Cap `$300` | `66-a`, `66-b`, `66-c` (`=65-b`), `66-d` | `Bankroll=$750,$1000`, `EP=0.8`, `c=0.25,0.30`, `Cap=$300`, `Tox=$0.02` | `4` | `+$243.33..+$387.74` |

`66-c` intentionally duplicates `65-b` inside each delay arm as a deterministic replay cross-check.

---

## 3. Blocks and Run Order (`71`–`85`, `48` Runs)

| Phase | Delay Arm | Canonical Blocks | Source Sweep Directories | Configs | Purpose |
| :--- | :--- | :--- | :--- | ---: | :--- |
| **5A** | `Ireland delay (20 ms)` | `71-ie20-bench`..`75-ie20-toxscale` | `S5-00-bench-lat20`, `S5-01b-lat20`, `S5-02b-lat20`, `S5-01c-lat20`, `S5-02c-lat20` | `16` | Primary AWS `eu-west-1` operating point (available today) |
| **5B** | `London delay (5 ms)` | `76-lon5-bench`..`80-lon5-toxscale` | `S5-00-bench-lat5`, `S5-01b-lat5`, `S5-02b-lat5`, `S5-01c-lat5`, `S5-02c-lat5` | `16` | Co-location `eu-west-2` upper bound; measures exact dollar value of KYC/KYB |
| **5C** | `Stress (60 ms)` | `81-s60-bench`..`85-s60-toxscale` | `S5-00-bench-lat60`, `S5-01b-lat60`, `S5-02b-lat60`, `S5-01c-lat60`, `S5-02c-lat60` | `16` | Upper network-stress guard; confirms no cliff above `40 ms` |

**[Decision] Launcher:** run via `pwsh -NoProfile -File scripts/run-stage5.ps1` (supports `-Phase 5A|5B|5C|all`, `-Block ...`, `-Resume`, `-DryRun`, `-HeartbeatSeconds 5`). Fixed flags on every block: `-InputList tournament/stage-3/inputs/pristine-903w.txt -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild -BinPath target/release/poly-as.exe`.

---

## 4. Pass Conditions (`9` Gates, `AND`)

All `9` conditions must pass at the `0%` rebate floor. `G5` (`Drag/Tail`) and `G7` (`WorstWin`) are report-only diagnostics and never block (`2026-12-14` operator decision). Benchmark rows (`S5-00-bench`) are measured on the same `903w` pool as reference controls.

| Condition ID | Threshold | Scope |
| :--- | :--- | :--- |
| `MIN_SAMPLE_N` | `Sample Size >= 400` | `903w` pool |
| `LOG_SYNC_N` | `Sample Size = 903` and `|Sum(window_end) - NET_0_USD| <= $0.005` | All `4` delays (`5`, `20`, `40`, `60 ms`) |
| `IS_NET_0_USD` | Median `70%` IS Net `> $0` (`200` splits) | `20 ms` (`Ireland delay`) |
| `OOS_NET_0_USD` | Median `30%` OOS Net `> $0` (`200` splits) | `20 ms` (`Ireland delay`) |
| `NET_0_USD` | Total `903w` Net `> $0` | All `4` delays (`5`, `20`, `40`, `60 ms`) |
| `DAY_CI95_LO_USD_W` | Lower `95%` UTC-day bootstrap CI (`10,000` resamples) `> $0/w` | `20 ms` AND `40 ms` |
| `CHRON_RET_PCT` | Chronological tail retention `>= 50%` (given first `70% > $0`) | `20 ms` |
| `MAX_DD_PCT` | Peak-to-trough MaxDD `<= 25%` (given `IS_NET_0_USD > $0`) | `20 ms`, `40 ms`, AND `60 ms` |
| `NBR_PCT` | Passing adjacent configs `>= 60%` (given `>= 1` neighbor) | `20 ms` |

**Report-only diagnostics:** `Drag / Tail` (`G5`), `WorstWin` (`G7`), `Net 3%`, positive UTC days out of `11`, `Net` excluding top `5%` windows, paired `Δ(20 ms − 40 ms)` 95% CI, `Δ(5 ms − 20 ms)` London co-lo dollar lift, and `Δ vs DEFAULTS.json` Benchmark at each delay.

---

## 5. Post-Read Review & Stage 6 Freeze Decision

1. Report all configurations passing all `9` conditions above, along with monotonicity checks (`Net(5 ms)` vs `Net(20 ms)` vs `Net(40 ms)` vs `Net(60 ms)`), risk-adjusted ranking (`DAY_CI95_LO_USD_W(20 ms) / MAX_DD_PCT(20 ms)`), plateau interior status, and comparison against the `DEFAULTS.json` and `Flat EP=0.7` Benchmark rows.
2. **Operator-gated freeze (after reading Stage 5 results):** No freeze headcount or finalist is pre-committed here. After reviewing the completed Stage 5 results, the operator decides which configuration(s) and exact parameter hashes freeze into the Stage 6 pre-registration before touching any virgin Stage 6 windows (`>= 300w` across `>= 3` UTC dates).

---

## 6. Deferred Items

Per operator directive (`2026-12-14`), both the **Linux `aarch64-unknown-linux-gnu` release build** and the **synchronized 24-hour AWS `eu-west-1` latency probe** are deferred until after Stage 6 passes.

---

## 7. Pre-Run Checklist

1. No conflicting `poly-as.exe` process running (`Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"`).
2. `target/release/poly-as.exe` exists and matches current Rust source (record SHA-256).
3. `tournament/stage-3/inputs/pristine-903w.txt` holds `903` rows with SHA-256 `8E75D610…0E1F`.
4. `pwsh -NoProfile -File scripts/run-stage5.ps1 -DryRun` passes with `0` errors.
5. `logs/sweeps/stage-5/` holds no pre-existing block directory (unless resuming with `-Resume`).
