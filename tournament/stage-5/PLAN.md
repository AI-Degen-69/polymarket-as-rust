# Stage 5 — Candidate Freeze & Delay Envelope (`5 / 20 / 40 / 60 ms`): Pre-Registration

- **Status:** `LOCKED` — approved by operator on `2026-12-14`, before any Stage 5 replay. Not run.
- **Pool:** the pinned `903`-window pool, [`../stage-3/inputs/pristine-903w.txt`](../stage-3/inputs/pristine-903w.txt), `SHA-256` `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F` (`11` UTC dates: `2026-11-28` to `2026-12-08`).
- **Virgin OOS protection:** `0` virgin windows (`2026-12-09` onward; `171` verified across `6` UTC dates as of `2026-12-14`) are touched by Stage 5. They remain sealed for Stage 6.
- **Roster:** `13` unique Track B Kelly configurations (`12` unique from Stage 4's `14` eligible rows + operator-approved carry-in of unflagged Stage 3 finalist `46-b` / `63-b`), organized into `4` contiguous parameter grids (`14` rows per delay level, including `1` intentional determinism cross-check `65-b == 66-c`).
- **Runs:** `12` new blocks (`71`–`82`, `42` configuration runs) across `3` new delay levels (`20 ms` Ireland, `5 ms` London, `60 ms` stress), anchored against Stage 4's verified `40 ms` runs on the same `903w` pool.
- **Binding rule:** no threshold, pool, block, or freeze selection rule changes after the first Stage 5 `summary.txt` exists.

> **Labels:** **[Decision]** locked rule. **[Verified Fact]** checked against repository state or prior stage records. **[Plan]** execution step not yet run.

---

## 1. What Stage 5 Answers

**[Decision] Primary question.** Which Track B Kelly configuration delivers the strongest risk-adjusted daily edge under the verified AWS `eu-west-1` (`Ireland delay 20 ms`) operating point, stays profitable across the full `5–60 ms` delay envelope (including `60 ms` bad-network stress), and shows how much extra dollar value AWS `eu-west-2` (`London delay 5 ms`, post-KYC/KYB co-location) adds before freezing one candidate for Stage 6 virgin OOS?

**[Verified Fact] Zero new out-of-sample windows.** Stage 5 replays the exact `903` windows from Stages 3 and 4. It establishes delay-envelope robustness and freezes parameters; only Stage 6 (`>= 300` virgin pristine windows across `>= 3` UTC dates) provides clean OOS proof.

**[Verified Fact] Delay grounding:**
- **AWS `eu-west-1` paired 5-minute smoke test (`2026-12-14`, `n=100` REST / `~397k` WS):** CLOB WS `11.7 ms` p50 / `16.7 ms` p95 RTT (`~6–8 ms` one-way), CLOB REST `22.2 ms` p50 / `27.2 ms` p95 RTT (`~11–14 ms` one-way), `chrony` clock offset `< 0.02 ms`, `0` Binance WS drops ([docs/aws-eu-west-1-latency-feasibility.md](../../docs/aws-eu-west-1-latency-feasibility.md)). Combined WS-in + sign + REST-out maps to **`20 ms`** (`Ireland delay`).
- **AWS `eu-west-2` (`euw2-az1`, London) official Polymarket docs:** Primary CLOB servers live in `eu-west-2` (`euw2-az1`), with KYC/KYB co-location open to individual traders and market makers (`api-reference/geoblock#server-infrastructure-and-co-location`). Eliminating the `~10–12 ms` Dublin↔London fiber hop maps to **`5 ms`** (`London delay`).
- **Default baseline (`40 ms`):** Already measured on the exact `903w` pool in Stage 4 (`0` extra compute).
- **Upper stress (`60 ms`):** Matches home Israel p95 / congested European routing (`~2.5×` AWS Ireland p95). Stage 4 already proved `100 ms` fails `19/19` Kelly configs (`t = -3.35`), so `100 ms` is retired as a Track B gate.

---

## 2. Candidate Roster (`13` Unique Configs, `14` Grid Rows per Delay)

**[Decision]** Stage 4's `14` eligible rows contain two exact duplicates (`62-b == 63-a` and `65-b == 66-c`), leaving `12` unique configs. Operator approved including **`46-b` (`63-b`)**, the unflagged Stage 3 Track B finalist (`+$257.83`, `6%` MaxDD, `-$19.83` worst window), which missed Stage 4 eligibility solely under the now-retired `PARENT_RET_PCT >= 50%` rule.

| Grid | Family | Canonical Sources | Parameters (`DEFAULTS` for all others) | Rows | Stage 4 `40 ms` Anchor Net |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `01b` (`ktoxic`) | A — Cap `$100` | `63-a` (`=62-b`), `46-b` (`63-b`), `63-c`, `63-d`, `63-e` | `Bankroll=large ($1000)`, `EP=0.7`, `c=0.25`, `Cap=$100`, `Tox=off,$0.02,$0.03,$0.04,$0.05`, `AdmitCxl=false` | `5` | `+$180.13..+$257.83` |
| `02b` (`capscale`) | A — Cap `$100` | `64-c`, `64-d` | `Bankroll=$750`, `EP=0.8`, `c=0.25,0.30`, `Cap=$100`, `Tox=off` | `2` | `+$85.96..+$88.13` |
| `01c` (`ep08tox`) | B — Cap `$300` | `65-a`, `65-b`, `65-c` | `Bankroll=large ($1000)`, `EP=0.8`, `c=0.25`, `Cap=$300`, `Tox=off,$0.02,$0.03` | `3` | `+$200.55..+$363.67` |
| `02c` (`toxscale`) | B — Cap `$300` | `66-a`, `66-b`, `66-c` (`=65-b`), `66-d` | `Bankroll=$750,$1000`, `EP=0.8`, `c=0.25,0.30`, `Cap=$300`, `Tox=$0.02` | `4` | `+$243.33..+$387.74` |

`66-c` intentionally duplicates `65-b` inside each delay arm as a deterministic replay cross-check.

---

## 3. Blocks and Run Order (`71`–`82`, `42` Runs)

| Phase | Delay Arm | Canonical Blocks | Source Sweep Directories | Configs | Purpose |
| :--- | :--- | :--- | :--- | ---: | :--- |
| **5A** | `Ireland delay (20 ms)` | `71-ie20-ktoxic`..`74-ie20-toxscale` | `S5-01b-lat20`, `S5-02b-lat20`, `S5-01c-lat20`, `S5-02c-lat20` | `14` | Primary AWS `eu-west-1` operating point (available today) |
| **5B** | `London delay (5 ms)` | `75-lon5-ktoxic`..`78-lon5-toxscale` | `S5-01b-lat5`, `S5-02b-lat5`, `S5-01c-lat5`, `S5-02c-lat5` | `14` | Co-location `eu-west-2` upper bound; measures exact dollar value of KYC/KYB |
| **5C** | `Stress (60 ms)` | `79-s60-ktoxic`..`82-s60-toxscale` | `S5-01b-lat60`, `S5-02b-lat60`, `S5-01c-lat60`, `S5-02c-lat60` | `14` | Upper network-stress guard; confirms no cliff above `40 ms` |

**[Decision] Launcher:** run via `pwsh -NoProfile -File scripts/run-stage5.ps1` (supports `-Phase 5A|5B|5C|all`, `-Block ...`, `-Resume`, `-DryRun`). Fixed flags on every block: `-InputList tournament/stage-3/inputs/pristine-903w.txt -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild -BinPath target/release/poly-as.exe`.

---

## 4. Pass Conditions (`9` Gates, `AND`)

All `9` conditions must pass at the `0%` rebate floor. `G5` (`Drag/Tail`) and `G7` (`WorstWin`) are report-only diagnostics and never block (`2026-12-14` operator decision).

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

**Report-only diagnostics:** `Drag / Tail` (`G5`), `WorstWin` (`G7`), `Net 3%`, positive UTC days out of `11`, `Net` excluding top `5%` windows, paired `Δ(20 ms − 40 ms)` 95% CI, and `Δ(5 ms − 20 ms)` London co-lo dollar lift.

---

## 5. Freeze Rule for Stage 6

1. Retain only configurations passing all `9` conditions above.
2. **Monotonicity sanity check:** flag any candidate where `Net(5 ms) < Net(20 ms)` by more than `1 SE` or `Net(20 ms) < Net(40 ms)` for investigation before freeze.
3. **Selection score (risk-adjusted plateau center, not raw Net argmax):** rank passing configurations by `DAY_CI95_LO_USD_W(20 ms) / MAX_DD_PCT(20 ms)`, with tie-breaks on plateau interior (passing neighbors on both sides) then lowest `60 ms` degradation.
4. **Single-candidate freeze:** freeze **one** Track B configuration (full CLI flags + parameter hash) for Stage 6 virgin OOS (`>= 300` virgin pristine windows across `>= 3` UTC dates). Stage 6 will evaluate `DAY_CI95_LO_USD_W > $0/w` at `20 ms` and `40 ms` (with `5 ms` and `60 ms` reported as context).

---

## 6. Deferred Items

Per operator directive (`2026-12-14`), both the **Linux `aarch64-unknown-linux-gnu` release build** and the **synchronized 24-hour AWS `eu-west-1` latency probe** are deferred until after Stage 6 passes.

---

## 7. Pre-Run Checklist

1. Working tree clean on `main` after Stage 5 PR merge.
2. No conflicting `poly-as.exe` process running (`Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"`).
3. `target/release/poly-as.exe` exists and matches current Rust source (record SHA-256).
4. `tournament/stage-3/inputs/pristine-903w.txt` holds `903` rows with SHA-256 `8E75D610…0E1F`.
5. `pwsh -NoProfile -File scripts/run-stage5.ps1 -DryRun` passes with `0` errors.
6. `logs/sweeps/stage-5/` holds no pre-existing block directory (unless resuming with `-Resume`).
