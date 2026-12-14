# Stage 6 — Pre-Registered Clean Virgin OOS (`65-b` & `46-b` Frozen): Pre-Registration

- **Status:** `LOCKED — COLLECTING VIRGIN DATA` — frozen and approved by operator on `2026-12-15` (`2026-12-14T22:55Z`) before touching any virgin Stage 6 window. Not run.
- **Frozen candidates (`2` Track B Kelly + `1` non-Kelly control):**
  1. **Primary `Cap $300` Track B candidate:** `65-b` (`=66-c`, `S4-01c #2/3`) — Kelly `$1000`, `c = 0.25`, `Cap = $300`, `EP = 0.8`, `Tox = $0.02`.
  2. **Conservative `Cap $100` Track B co-finalist:** `46-b` (`63-b`, `S2-02a #2/4` / `S4-01b #2/5`) — Kelly `$1000`, `c = 0.25`, `Cap = $100`, `EP = 0.7`, `Tox = $0.02`, `AdmitCxl = false`.
  3. **Benchmark control (diagnostic only, never promotes):** `44-c` (`DEFAULTS.json`) — Flat `$50`, `EP = 0.8`, `Tox = off`.
- **Virgin pool requirement (hard floor):** `>= 300` virgin pristine `5m` windows across **`>= 12` distinct UTC dates** (`0` overlap with `pristine-903w.txt` or Stages `1–5`; `0` files from `data/holdout-sealed/`). Recommended balance: `~24–36` clean windows per new UTC date to prevent partial-day distortion in the unweighted UTC-day cluster bootstrap.
- **Live virgin inventory (`2026-12-14T22:55Z` audit snapshot):** **`181 / 300` virgin pristine windows across `6` UTC dates** (`2026-12-09: 10`, `2026-12-10: 65`, `2026-12-11: 27`, `2026-12-12: 17`, `2026-12-13: 41`, `2026-12-14: 21`). Remaining before unlock: **`>= 119` virgin windows across `>= 6` additional UTC dates** (`2026-12-15` onward).
- **Binary pinned:** `target/release/poly-as.exe`, `SHA-256` `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A` (identical to Stages `3–5`; if intentionally rebuilt before unlock, record the new SHA-256 and pass full Rust CI before any Stage 6 replay).
- **Binding rule:** Single-shot execution. No parameter change, candidate substitution, day dropping, or threshold relaxation after the first Stage 6 virgin replay starts. **Zero waiver on `DAY_CI95_LO_USD_W > $0/w`.**

> **Labels:** **[Decision]** locked rule. **[Verified Fact]** checked against repository state or prior stage records. **[Plan]** execution step not yet run.

---

## 1. Stage 5→6 Transition & Disclosed Waiver

**[Verified Fact — Stage 5 closeout (`2026-12-14`)]** Stage 5 completed `15/15` blocks (`71`–`85`, `48/48` rows, `43,344` window replays, `0` virgin windows touched; [`../stage-5/ledger/results.md`](../stage-5/ledger/results.md)). Under the strict Stage 5 `20 ms DAY_CI95_LO > $0` gate, `0/13` Kelly candidates passed on the `11`-UTC-day `903w` pool.

**[Verified Fact — Stage 5 microstructure & statistical forensics (`2026-12-14`)]** Direct inspection of per-window `JSONL` telemetry (`fills_count`, `markout_1s_bps`, `markout_5s_bps`, `total_merge_gain_micro`, `settlement_pnl_micro`) and `crates/paper-sim/src/fifo_book.rs` established three facts:
1. **Monotonic delay physics holds across all tested configs:** As `--latency-ms` increases (`5 ms → 20 ms → 60 ms`), slow cancels (`PendingCancel`) inflate total fills by `+23%–25%` (`65-b`: `2,662 → 2,811 → 3,301`; `46-b`: `1,933 → 2,085 → 2,389`) while 5-second fill markout decays monotonically from strongly positive to deeply negative (`65-b`: `+14.3 → +4.1 → -18.1 bps`; `46-b`: `+23.1 → +8.7 → -11.0 bps`; `44-c` Benchmark: `+12.9 → +3.1 → -11.9 bps`).
2. **The `40 ms` raw-Net peak is Winner's Curse (`Selection Bias`):** `11/13` Kelly configs (selected across Stages `1–4` at `40 ms`) peaked at `40 ms` and dropped `-27.4%` at `20 ms` / `-27.3%` at `5 ms`, whereas `0/2` unselected Benchmarks (`44-a`, `44-c`) peaked at `40 ms` (`+4.4%` higher at `20 ms` than `40 ms`). On `65-b`, the `40 ms − 5 ms` delta (`+$77.79`) has `paired t = +0.43` (`168` vs. `167` winning windows; `+$4.88` excluding the 5 largest binary-settlement swings).
3. **`0/13` at `20 ms` reflects `N = 11` UTC-day power limits and one partial-day window:** `65-b` achieved `96.9%` positive bootstrap draws at `20 ms` (`P(<=0) = 3.1%` vs. `2.5%` two-sided cutoff; `DAY_CI95_LO = -$0.0129/w`, `-$11.65` total), cleared `DAY_CI95_LO > $0` at `5 ms` (`+$0.0257/w`) and `40 ms` (`+$0.0397/w`), and was the only config with a positive 4-delay average `DAY_CI95_LO` (`+$0.0104/w`). One missed `+$30.54` merge window (`2026-12-08_btc-updown-5m-1796694600`, caught at `5 ms`, `0` fills at `20 ms`) on the 24-window partial day `2026-12-08` accounted for the entire `0.6%` miss. At `65-b`'s empirical daily Sharpe (`0.51–0.58`), `12–15` UTC dates are required for `50%` power and `25–30` UTC dates for `80%` power.

**[Decision — Operator-approved freeze (`2026-12-15`)]** The `-$0.0129/w` Stage 5 `20 ms` boundary miss is explicitly waived to advance **`65-b`** (primary `Cap $300`) and **`46-b`** (conservative `Cap $100`) into Stage 6 clean virgin OOS, where the `903w` selection bias cannot exist and **no gate waiver is permitted**. Because Stage 5 proved `N = 11` days is underpowered, the Stage 6 UTC-date floor is raised from `>= 3` to **`>= 12` distinct UTC dates** (`>= 300` virgin windows).

---

## 2. Frozen Candidate Specification (`3` Configs, Immutable)

All parameters not explicitly listed take `DEFAULTS.json` (`VMax=$50` overridden when Kelly is active, `BaseSize=20 sh`, `MaxPair=$0.98`, `Gamma=0.12`, `VarProb=true`, `QueueDecay=conservative`).

| Role | Canonical ID | Lineage | Exact Parameter Vector | Exact `sweep-params.ps1` Flags |
| :--- | :--- | :--- | :--- | :--- |
| **Primary Candidate (`Cap $300`)** | **`65-b`** (`=66-c`) | `S4-01c #2/3` (`74-b` / `79-b` / `84-b`) | `Bankroll=large ($1000)`, `c=0.25`, `Cap=$300`, `EP=0.8`, `Tox=$0.02`, `AdmitCxl=false` | `-Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.8 -ToxicEntrySpreads 20000 -QueueDecay conservative -G5ReportOnly` |
| **Conservative Co-Finalist (`Cap $100`)** | **`46-b`** (`63-b`) | `S2-02a #2/4` / `S4-01b #2/5` (`72-b` / `77-b` / `82-b`) | `Bankroll=large ($1000)`, `c=0.25`, `Cap=$100`, `EP=0.7`, `Tox=$0.02`, `AdmitCxl=false` | `-Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 -ToxicEntrySpreads 20000 -AdmitCancelOrders false -KellyHardCap 100 -QueueDecay conservative -G5ReportOnly` |
| **Benchmark Control (Diagnostic only)** | **`44-c`** | `DEFAULTS.json` (`71-b` / `76-b` / `81-b`) | `Bankroll=off ($50 flat)`, `c=off`, `Cap=$300`, `EP=0.8`, `Tox=off` | `-Bankrolls off -MaxEntryProbs 0.8 -QueueDecay conservative -G5ReportOnly` |

---

## 3. Canonical Stage 6 Blocks (`86`–`89`, `2` Delay Arms)

`40 ms` and `100 ms` are retired from Stage 6 blocking gates (`100 ms` failed `19/19` Kelly configs in Stage 4; live server latency is verified at `~20 ms` AWS `eu-west-1` and `~5 ms` AWS `eu-west-2` co-location).

| Canonical Block | Source Directory | Delay Arm | Configs (`NN-letter`) | Role |
| :--- | :--- | :--- | :--- | :--- |
| **`86-oos-ie20-cand`** | `S6-01-cand-lat20` | `Ireland delay (20 ms)` | `86-a` (`65-b`), `86-b` (`46-b`) | **Primary gated arm** (AWS `eu-west-1`, deployable today) |
| **`87-oos-ie20-bench`** | `S6-00-bench-lat20` | `Ireland delay (20 ms)` | `87-a` (`44-c` `DEFAULTS.json`) | Primary virgin OOS Benchmark control (`20 ms`) |
| **`88-oos-lon5-cand`** | `S6-01-cand-lat5` | `London delay (5 ms)` | `88-a` (`65-b`), `88-b` (`46-b`) | **Co-location arm** (AWS `eu-west-2` post-KYC/KYB) |
| **`89-oos-lon5-bench`** | `S6-00-bench-lat5` | `London delay (5 ms)` | `89-a` (`44-c` `DEFAULTS.json`) | Co-location Benchmark control (`5 ms`) |

Fixed flags on every Stage 6 block: `-InputList tournament/stage-6/inputs/pristine-virgin-oos.txt -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild -BinPath target/release/poly-as.exe`.

---

## 4. Virgin Pool & Collection Protocol (`>= 300w`, `>= 12` UTC Dates)

**[Decision] Pool lock before execution:**
1. Continue collecting `5m` captures into `data/pristine/` via `scripts/data_record_raw.py --export-pristine` until the virgin set (files in `data/pristine/manifest.json` absent from `tournament/stage-3/inputs/pristine-903w.txt`) holds **`>= 300` complete windows across `>= 12` distinct UTC dates**.
2. Aim for **`~24–36` clean windows (`2–3` sessions × `12` windows) per new UTC date** (`2026-12-15`..`2026-12-20`) so no tiny partial day skews the unweighted day bootstrap.
3. Run `python scripts/data_guard.py --verify-pristine` and `python scripts/data_verify_gates.py` (must exit `0`).
4. Export the frozen virgin manifest into `tournament/stage-6/inputs/pristine-virgin-oos.txt`, confirm `0` slug overlap with `tournament/stage-3/inputs/pristine-903w.txt` and `0` files from `data/holdout-sealed/`, and commit the frozen pool list + SHA-256 **before** running the first Stage 6 replay.

---

## 5. Pass Conditions (`7` Blocking Gates, `AND`, Zero Waiver)

Evaluated independently for each frozen candidate (`65-b`, `46-b`) at the **`0%` rebate floor** on the **Primary `Ireland delay (20 ms)` arm** (and identically on `London delay (5 ms)` for conditional co-location qualification).

| Condition ID | Threshold | Scope |
| :--- | :--- | :--- |
| `VIRGIN_POOL_OK` | `N_pool >= 300` virgin windows, `UTC Dates >= 12`, `0` overlap with Stages `1–5` and `data/holdout-sealed/` | Frozen Stage 6 pool |
| `LOG_SYNC_N` | `Sample Size == N_pool` (`0` incomplete) AND `|Sum(window_end) - NET_0_USD| <= $0.005` | Evaluated delay arm |
| `EXEC_INTEGRITY` | `flatten_failures == 0` AND `reconciliation_diff_micro == 0` across all `N_pool` windows | Evaluated delay arm |
| `NET_0_USD` | Total virgin OOS Net at `0%` rebate `> $0` | Evaluated delay arm |
| `DAY_CI95_LO_USD_W` | Lower `95%` UTC-day cluster bootstrap CI (`10,000` resamples, `seed = 20261129`, matching `scripts/exp_window_verdict.py`) **`> $0/w`** | Evaluated delay arm (**NO WAIVER**) |
| `MAX_DD_PCT` | Peak-to-trough MaxDD `<= 25%` | Evaluated delay arm |
| `BEATS_BENCH_NET` | Candidate `NET_0_USD > 44-c (DEFAULTS.json) NET_0_USD` on identical virgin windows | Evaluated delay arm |

**Report-only diagnostics (non-blocking):** `Markout 1s / 5s (bps)`, `fills_count`, `Merge$` vs. `Settle$`, `WorstWin` (`G7` retired `2026-12-14`), `Drag / Tail` (`G5` retired `2026-12-14`), `Net 3%`, `Win%`, positive UTC days fraction, `P(bootstrap <= 0)`, paired `Δ(cand − DEFAULTS)` 95% CI, paired `Δ(5 ms − 20 ms)` London lift, and `65-b` vs. `46-b` risk-adjusted comparison (`DAY_CI95_LO / MAX_DD_PCT`).

---

## 6. Decision Matrix (Post-Read)

| Outcome | Action |
| :--- | :--- |
| **Both `65-b` and `46-b` pass all `7` gates at `20 ms`** | **Stage 6 PASS (`GO` to Stage 7).** Unlock Linux ARM64 build + 24-hour AWS `eu-west-1` probe. Operator selects lead Track B candidate (`65-b` `Cap $300` vs. `46-b` `Cap $100`) or staged ramp (`46-b` → `65-b`). |
| **Exactly one passes all `7` gates at `20 ms`** | **Stage 6 PASS (`GO` to Stage 7)** for the passing candidate alone. |
| **Neither passes `20 ms`, but `>= 1` passes all `7` gates at `5 ms`** | **`NO_GO` for AWS Ireland (`20 ms`); conditional `GO` for AWS London `eu-west-2` co-location only** (requires Polymarket KYC/KYB approval + London probe before Stage 7). |
| **Both fail at `20 ms` and `5 ms`** | **Stage 6 `NO_GO`.** Do not advance to Stage 7, do not lift `canary-live`, and do not unlock `data/holdout-sealed/`. Return to strategy research. |

---

## 7. Deferred Until After Stage 6 Passes

1. **Linux `aarch64-unknown-linux-gnu` release build** of `poly-as`.
2. **Synchronized 24-hour AWS `eu-west-1` latency probe** (and `eu-west-2` if London co-location is pursued).
3. **Stage 7 live paper & signed relayer audit** (`canary-live` stays hard-gated off in `crates/cli/src/exec_cmd.rs`).
