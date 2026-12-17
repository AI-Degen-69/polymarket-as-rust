# Stage 6 — Pre-Registered Clean Virgin OOS (`65-b` & `46-b` Frozen): Pre-Registration

- **Status:** `LOCKED - VIRGIN POOL FROZEN (321w / 9 UTC dates, 2026-12-17)` - frozen and approved by operator on `2026-12-15` (`2026-12-14T22:55Z`, amended pre-run `2026-12-15` before touching any virgin Stage 6 window). Not run.
- **Frozen candidates (`2` Track B Kelly + `1` non-Kelly control):**
  1. **Primary `Cap $300` Track B candidate:** `65-b` (`=66-c`, `S4-01c #2/3`) — Kelly `$1000`, `c = 0.25`, `Cap = $300`, `EP = 0.8`, `Tox = $0.02`.
  2. **Conservative `Cap $100` Track B co-finalist:** `46-b` (`63-b`, `S2-02a #2/4` / `S4-01b #2/5`) — Kelly `$1000`, `c = 0.25`, `Cap = $100`, `EP = 0.7`, `Tox = $0.02`, `AdmitCxl = false`.
  3. **Benchmark control (diagnostic only, never promotes):** `44-c` (`DEFAULTS.json`) — Flat `$50`, `EP = 0.8`, `Tox = off`.
- **Virgin pool requirement (hard floor):** `>= 300` virgin pristine `5m` windows across **`>= 7` distinct UTC dates** (`0` overlap with `pristine-903w.txt` or Stages `1–5`; `0` files from `data/holdout-sealed/`). Equal-size chronological block resampling (`~25w` per block) removes partial-day ratio distortion, so uneven UTC-date lengths no longer bias the bootstrap.
- **Frozen virgin pool (`2026-12-17`):** `tournament/stage-6/inputs/pristine-virgin-oos.txt` — **`321 / 300` virgin pristine windows across `9` UTC dates** (`2026-12-09: 10`, `2026-12-10: 65`, `2026-12-11: 27`, `2026-12-12: 17`, `2026-12-13: 41`, `2026-12-14: 25`, `2026-12-15: 57`, `2026-12-16: 23`, `2026-12-17: 56`), `0` overlap, `SHA-256` `5488B1C75B1B94E9C228F2F1A47AAD95224F4747E91D16F5629B667A5FFA0F44`. Supersedes the `2026-12-15` pre-freeze audit snapshot (`216 / 300` windows across `7` UTC dates).
- **Binary pinned:** `target/release/poly-as.exe`, `SHA-256` `457D8935374F7CB284FC0679600E4FC4E6FF83D95B83D77540920439994AF8EC` (rebuilt from `main` `255fe91` after the CLOB WS handover fixes `#319`/`#320`, the settlement-source audit `#318`, and refactor `C3`; supersedes the Stages `3-5` binary `72135CC8…590A` on `2026-12-17`. If intentionally rebuilt before unlock, record the new SHA-256 and pass full Rust CI before any Stage 6 replay).
- **Binding rule:** Single-shot execution. No parameter change, candidate substitution, window dropping, or threshold relaxation after the first Stage 6 virgin replay starts. **Zero waiver on all `7` amended blocking gates, including `BLOCK_BOOT_POS_PCT >= 60.0%`.**

> **Labels:** **[Decision]** locked rule. **[Verified Fact]** checked against repository state or prior stage records. **[Plan]** execution step not yet run.

---

## 1. Stage 5→6 Transition & Disclosed Waiver

**[Verified Fact — Stage 5 closeout (`2026-12-14`)]** Stage 5 completed `15/15` blocks (`71`–`85`, `48/48` rows, `43,344` window replays, `0` virgin windows touched; [`../stage-5/ledger/results.md`](../stage-5/ledger/results.md)). Under the strict Stage 5 `20 ms DAY_CI95_LO > $0` gate, `0/13` Kelly candidates passed on the `11`-UTC-day `903w` pool.

**[Verified Fact — Stage 5 microstructure & statistical forensics (`2026-12-14`)]** Direct inspection of per-window `JSONL` telemetry (`fills_count`, `markout_1s_bps`, `markout_5s_bps`, `total_merge_gain_micro`, `settlement_pnl_micro`) and `crates/paper-sim/src/fifo_book.rs` established three facts:
1. **Monotonic delay physics holds across all tested configs:** As `--latency-ms` increases (`5 ms → 20 ms → 60 ms`), slow cancels (`PendingCancel`) inflate total fills by `+23%–25%` (`65-b`: `2,662 → 2,811 → 3,301`; `46-b`: `1,933 → 2,085 → 2,389`) while 5-second fill markout decays monotonically from strongly positive to deeply negative (`65-b`: `+14.3 → +4.1 → -18.1 bps`; `46-b`: `+23.1 → +8.7 → -11.0 bps`; `44-c` Benchmark: `+12.9 → +3.1 → -11.9 bps`).
2. **The `40 ms` raw-Net peak is Winner's Curse (`Selection Bias`):** `11/13` Kelly configs (selected across Stages `1–4` at `40 ms`) peaked at `40 ms` and dropped `-27.4%` at `20 ms` / `-27.3%` at `5 ms`, whereas `0/2` unselected Benchmarks (`44-a`, `44-c`) peaked at `40 ms` (`+4.4%` higher at `20 ms` than `40 ms`). On `65-b`, the `40 ms − 5 ms` delta (`+$77.79`) has `paired t = +0.43` (`168` vs. `167` winning windows; `+$4.88` excluding the 5 largest binary-settlement swings).
3. **`0/13` at `20 ms` reflects `N = 11` UTC-day power limits and one partial-day window:** `65-b` achieved `96.9%` positive bootstrap draws at `20 ms` (`P(<=0) = 3.1%` vs. `2.5%` two-sided cutoff; `DAY_CI95_LO = -$0.0129/w`, `-$11.65` total), cleared `DAY_CI95_LO > $0` at `5 ms` (`+$0.0257/w`) and `40 ms` (`+$0.0397/w`), and was the only config with a positive 4-delay average `DAY_CI95_LO` (`+$0.0104/w`). One missed `+$30.54` merge window (`2026-12-08_btc-updown-5m-1796694600`, caught at `5 ms`, `0` fills at `20 ms`) on the 24-window partial day `2026-12-08` accounted for the entire `0.6%` miss. At `65-b`'s empirical daily Sharpe (`0.51–0.58`), `12–15` UTC dates are required for `50%` power and `25–30` UTC dates for `80%` power.

**[Decision — Operator-approved freeze (`2026-12-15`)]** The `-$0.0129/w` Stage 5 `20 ms` boundary miss is explicitly waived to advance **`65-b`** (primary `Cap $300`) and **`46-b`** (conservative `Cap $100`) into Stage 6 clean virgin OOS, where the `903w` selection bias cannot exist and **no gate waiver is permitted**.

### Amendment 1 (`2026-12-15`, Pre-Run — Zero Virgin Windows Touched)

**[Verified Fact — Empirical forensics on `903w` & Stage 6 virgin pool (`2026-12-15`)]** Quantitative inspection of `65-b` and `46-b` established two calculation defects in the original Stage 6 gate:
1. **Uneven UTC-day cluster bootstrap distorts partial days:** Resampling whole UTC dates with equal probability (`1/k`) regardless of window count (`24w..147w`) gives short partial days `6×` higher per-window leverage and shrinks the total window denominator `n` when drawn. On the exact same `903` windows of `65-b` at `20 ms` (zero PnL changed), `11` uneven UTC days (`24w..147w`) gave `DAY_CI95_LO = -$0.0129/w` (`96.9%` positive), whereas `11` equal-size chronological blocks (`~82w` each) gave `+$0.0638/w` (`99.6%` positive). The same `6.5×` imbalance already exists in Stage 6 virgin captures (`2026-12-09: 10w` vs. `2026-12-10: 65w`).
2. **Two-sided `95% CI > $0` is mathematically miscalibrated for `N_pool = 300w`:** Per-window autocorrelation on `65-b` is non-positive (`lag 1..6`: `-0.03` to `-0.07`), while per-window standard deviation is `$6.32/w` vs. mean `+$0.31/w` (`46-b`: `sd = $3.15/w`, mean `+$0.21/w`). Across `3` disjoint chronological `301w` slices of `903w` at `20 ms`, two-sided `95% CI > $0` fails `0/3` slices for `65-b` (even on a `+$213.58` slice) and `0/3` slices for `46-b`, whereas **`BLOCK_BOOT_POS_PCT >= 60.0%`** (`P(pooled_mean > $0) >= 60.0%` on `~25w` equal chronological blocks) passes `6/6` winning `301w` slices while rejecting negative-mean and weak/noise-dominated runs (zero-edge symmetric sequences average `~50%`; single-block concentration is audited separately via positive-blocks fraction and top-block share diagnostics).

**[Decision — Stage 6 Amendment 1 (`2026-12-15`)]** Before any Stage 6 replay runs:
- Replace uneven UTC-day cluster resampling in the Stage 6 blocking gate with **equal-size chronological block bootstrap**: sort the `N_pool` windows chronologically, set `K = max(12, round(N_pool / 25))` and `base, rem = divmod(N_pool, K)` so the first `rem` blocks hold `base + 1` windows and the remaining `K - rem` blocks hold `base` windows (`0` windows dropped). For each of `10,000` draws (`random.Random(20261129 + 1)`), sample `K` block indices uniformly with replacement (`rng.randrange(K)`) and compute the **pooled per-window mean**: `pooled_mean = sum(block_sum) / sum(block_len)`.
- Set the Stage 6 blocking bootstrap gate to **`BLOCK_BOOT_POS_PCT >= 60.0%`** (`(draws with pooled_mean > $0) / 10,000 >= 60.0%`, **NO WAIVER**), and retain both **`BLOCK_CI95_LO_USD_W`** (`[Lo, Hi]` of `pooled_mean`) and legacy **`DAY_CI95_LO_USD_W`** as report-only diagnostics.
- Lower the Stage 6 UTC-date floor from `>= 12` to **`>= 7` distinct UTC dates** (while keeping `>= 300` virgin windows and `0` overlap). Formal `95% CI > $0` confirmation moves to cumulative **Stage 7 Live Paper** (`$0` real money; `canary-live` stays hard-gated off in `crates/cli/src/exec_cmd.rs`).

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

## 4. Virgin Pool & Collection Protocol (`>= 300w`, `>= 7` UTC Dates)

**[Decision] Pool lock before execution:**
1. Continue collecting `5m` captures into `data/pristine/` via `scripts/data_record_raw.py --export-pristine` until the virgin set (files in `data/pristine/manifest.json` absent from `tournament/stage-3/inputs/pristine-903w.txt`) holds **`>= 300` complete windows across `>= 7` distinct UTC dates**.
2. Operational tip: `~24–36` clean windows (`2–3` sessions × `12` windows) per day helps accumulate `>= 300w` quickly, though equal-size chronological block resampling (`~25w` per block) prevents partial-day distortion even when daily window counts vary.
3. Run `python scripts/data_guard.py --verify-pristine` and `python scripts/data_verify_gates.py` (must exit `0`).
4. Export the frozen virgin manifest into `tournament/stage-6/inputs/pristine-virgin-oos.txt`, confirm `0` slug overlap with `tournament/stage-3/inputs/pristine-903w.txt` and `0` files from `data/holdout-sealed/`, and commit the frozen pool list + SHA-256 **before** running the first Stage 6 replay.

---

## 5. Pass Conditions (`7` Blocking Gates, `AND`, Zero Waiver)

Evaluated independently for each frozen candidate (`65-b`, `46-b`) at the **`0%` rebate floor** on the **Primary `Ireland delay (20 ms)` arm** (and identically on `London delay (5 ms)` for conditional co-location qualification).

| Condition ID | Threshold | Scope |
| :--- | :--- | :--- |
| `VIRGIN_POOL_OK` | `N_pool >= 300` virgin windows, `UTC Dates >= 7`, `0` overlap with Stages `1–5` and `data/holdout-sealed/` | Frozen Stage 6 pool |
| `LOG_SYNC_N` | `Sample Size == N_pool` (`0` incomplete) AND `|Sum(window_end) - NET_0_USD| <= $0.005` | Evaluated delay arm |
| `EXEC_INTEGRITY` | `flatten_failures == 0` AND `reconciliation_diff_micro == 0` across all `N_pool` windows | Evaluated delay arm |
| `NET_0_USD` | Total virgin OOS Net at `0%` rebate `> $0` | Evaluated delay arm |
| `BLOCK_BOOT_POS_PCT` | Equal-size chronological block bootstrap (`K = max(12, round(N_pool / 25))`, first `rem` blocks take `base + 1` windows, rest take `base`, `10,000` draws with `seed = 20261129 + 1`, `pooled_mean = sum(block_sum) / sum(block_len)`): **`(draws with pooled_mean > $0) / 10,000 >= 60.0%`** | Evaluated delay arm (**NO WAIVER**) |
| `MAX_DD_PCT` | Peak-to-trough MaxDD `<= 25%` | Evaluated delay arm |
| `BEATS_BENCH_NET` | Candidate `NET_0_USD > 44-c (DEFAULTS.json) NET_0_USD` on identical virgin windows | Evaluated delay arm |

**Report-only diagnostics (non-blocking):** `BLOCK_CI95_LO_USD_W` / `[Lo, Hi]` (95% two-sided equal-block bootstrap CI), legacy `DAY_CI95_LO_USD_W` (UTC-day cluster bootstrap), `Markout 1s / 5s (bps)`, `fills_count`, `Merge$` vs. `Settle$`, `WorstWin` (`G7` retired `2026-12-14`), `Drag / Tail` (`G5` retired `2026-12-14`), `Net 3%`, `Win%`, positive blocks/days fraction, paired `Δ(cand − DEFAULTS)` 95% CI, paired `Δ(5 ms − 20 ms)` London lift, and `65-b` vs. `46-b` risk-adjusted comparison (`BLOCK_BOOT_POS_PCT` & `BLOCK_CI95_LO / MAX_DD_PCT`).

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
