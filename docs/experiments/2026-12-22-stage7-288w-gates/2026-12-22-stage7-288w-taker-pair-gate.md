# Stage 7 `288w` BTC 5m Taker & Hybrid Pair-Accumulation Offline Gate

- **Date:** `2026-12-22` (UTC)
- **Status:** Pre-registered read-only kill-test (seen data; **not** virgin out-of-sample confirmation, **not** production approval)
- **Branch:** `docs/288w-taker-pair-gate`
- **Evaluator script:** `docs/research/2026-12-22-5m-maker-edge-verification/run_288w_taker_pair_gate.py`
- **Unit tests:** `docs/research/2026-12-22-5m-maker-edge-verification/test_run_288w_taker_pair_gate.py`
- **JSON output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_taker_gate_results.json`
- **Origin:** Follows [REPORT.md](../../research/2026-12-22-5m-maker-edge-verification/REPORT.md) §11–§12 (rejection of passive full-range maker ladder; `dangerously-skip-permissions` post-NEX taker + hybrid profile; `0x6e9deb` directional and `JimJab93` unprofitable small pair-collector checks).

---

## Part 1: Locked Pre-Registration

Locked and committed **before** executing the evaluator against the `288w` capture. No parameter, threshold, latency, or gate rule may be edited after reading `288w` results.

### 1.1 Dataset (Seen Kill-Test, NOT Virgin OOS)

- **Raw stream:** `data/raw/stage7-attempt3/20-12_02-28-24Z_24h1m37s_288w.jsonl.gz`
  - Complete windows: `288` (`2026-12-20T02:30Z..2026-12-21T02:30Z`, post-NEX `99.86%` `1¢` spread regime).
  - Compressed `SHA-256`: `15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668`.
- **Settlement ground truth:** `winning_outcome` per `market_slug` (`288/288`) extracted from `logs/experiments/2026-12-21_1c-gate-study/s7-s1-288w/ctrl_46b_spr2c/ctrl_46b_spr2c.jsonl` (`window_end` events).

### 1.2 Market and Execution Model

- **Taker fee formula:** `fee_usd = shares * 0.05 * price * (1.0 - price)`.
- **Maker fee:** `0.0`.
- **Primary blocking rebate rate:** `0%` maker rebate and `0%` taker rebate.
  - Report-only diagnostic also prints `25%` Platinum taker-rebate sensitivity (`net_pnl + 0.25 * total_taker_fees`).
- **Latency grid (one-way order submission and cancel delay `L`):** `0, 50, 100, 150, 250 ms`.
  - Primary blocking latency: **`150 ms`** (must also stay positive at `100 ms`).
- **Minimum order size:** `5` shares (Polymarket `orderMinSize = 5`).
- **Fixed clip size:** `10` shares. Order triggers only when displayed ask size at trigger is `>= 5` shares and capped clip is `>= 5` shares.
- **Trading window per 300s epoch:** `t_rel in [5s, 270s]`, where `t_rel = (ts_unix_ms - epoch_ms) / 1000.0`. Force-cancel all pending and resting orders at `expiry_ms = epoch_ms + 300_000`.
- **Inventory guardrails per window:**
  - `max_imbalance = 30.0` shares (`|q_up - q_dn| <= 30.0`).
  - `max_pairs = 200.0` shares (`min(q_up, q_dn) <= 200.0`).
  - Per-side trigger cooldown: `2,000 ms`.
- **Settlement accounting:** Hold all accumulated `Up`/`Down` shares to resolution (`0` splits, `0` merges, `0` sells):
  - `payout = q_up` if `winner == "Up"` else `q_dn`.
  - `net_pnl = payout - total_buy_cost - total_taker_fees`.

### 1.3 Diagnostic `D0` (Non-Tradable Book Upper Bound)

Computed across all `poly_book` snapshots when both `Up` and `Down` books have non-empty asks:
- Share of snapshots with `best_ask(Up) + best_ask(Down) < 1.00`, `< 0.975`, and `< 0.981`.
- Median, min, and `p10` instantaneous `best_ask(Up) + best_ask(Down)`.
- Per-window intrawindow oracle `min_t(best_ask(Up)) + min_t(best_ask(Down))` over `t_rel in [5s, 270s]`: median, mean, and fraction `< 0.975` / `< 1.00`.

### 1.4 Four Pre-Registered Strategy Arms (`2` Entry Triggers × `2` Execution Modes)

Define effective taker cost per share: `eff_cost(p) = p + 0.05 * p * (1.0 - p)`.

Per window, track `q_up`, `q_dn`, `buy_cost_up`, `buy_cost_dn`, `fees_up`, `fees_dn`. When `q_opp > q_side`, define:
`avg_eff_opp = (buy_cost_opp + fees_opp) / q_opp`.

- **Pairing Rule (shared across all 4 arms; evaluated first when `q_opp > q_side` and `min(q_up, q_dn) < 200`):**
  - Trigger BUY `side` with `p_limit = best_ask(side)` whenever `avg_eff_opp + eff_cost(best_ask(side)) <= 0.995` (locks in `>= 0.5¢/pair` net after full taker fees).
  - Clip: `min(10.0, q_opp - q_side, 200.0 - min(q_up, q_dn))`.
- **Opening Rule 1 — `Dip` (Arms `A1`, `B1`):**
  - When `q_side - q_opp < 30.0` and `min(q_up, q_dn) < 200.0`: maintain rolling 30-second high of `best_ask(side)` (`high30s_ask`, updated on `poly_book` and `poly_bba`).
  - Trigger BUY `side` with `p_limit = best_ask(side)` if `0.15 <= best_ask(side) <= 0.70` AND `best_ask(side) <= high30s_ask(side) - 0.03`.
  - Clip: `min(10.0, 30.0 - (q_side - q_opp))`.
- **Opening Rule 2 — `Under-48c Balanced` (Arms `A2`, `B2`):**
  - When `abs(q_up - q_dn) < 1e-6` and `min(q_up, q_dn) < 200.0`: trigger BUY `side` with `p_limit = best_ask(side)` if `0.15 <= best_ask(side) <= 0.48` (choose the cheaper side if both qualify; tie-break `Up`).
  - Clip: `min(10.0, 30.0)`.
- **Execution Mode A — `100% Pure Taker FAK` (`A1`, `A2`):**
  - Trigger at `t_trig` schedules arrival at `t_exec = t_trig + L`.
  - At the first event with `ts_unix_ms >= t_exec` (within the same window, before `expiry_ms`), walk the current ask ladder of `side` ascending while `ask_px <= p_limit`, filling up to `clip_remaining`. Charge `fee = fill_sh * 0.05 * ask_px * (1 - ask_px)` per level. Cancel any unfilled remainder immediately (`FAK`).
- **Execution Mode B — `Hybrid GTC Cross-or-Rest` (`B1`, `B2`, Conservative FIFO):**
  - Same arrival at `t_exec = t_trig + L` and same walk-the-book taker cross (`ask_px <= p_limit`).
  - If `remaining >= 5.0` shares after immediate cross AND no resting order is currently open on `side`: rest `remaining` as a passive BUY maker order at `p_limit` (`0%` fee), initialized with `volume_ahead = displayed_bid_size_at(p_limit)` from the latest `poly_book` snapshot:
    - No snapshot yet -> `queue_depth_state = "Missing"` (refuses all fills).
    - `p_limit < min_bid_px` in latest snapshot -> `queue_depth_state = "Incomplete"` (strict trade-through only).
    - Otherwise -> `Known` (`volume_ahead > 0`) or `Zero` (`volume_ahead == 0`).
  - Conservative FIFO matches `crates/paper-sim/src/fifo_book.rs`: book depth drops never reduce `volume_ahead`. Only `poly_trade` events with `outcome == side` and `trade.side == "Sell"` can fill a resting BUY order:
    - `trade_price < p_limit`: strict trade-through fills `min(remaining, trade_size)`, sets `volume_ahead = 0`.
    - `trade_price == p_limit` and `queue_depth_state in ("Known", "Zero")`: depletes `volume_ahead`, fills `min(remaining, max(0, trade_size - prev_vol_ahead))`.
  - Auto-cancel resting order after `15,000 ms` resting age with cancel delay `L` (order remains fillable while `PendingCancel` until `cancel_requested_ms + L`). Force-cancel at window expiry.

### 1.5 Pre-Registered Blocking PASS/FAIL Criteria (`L = 150 ms`, `0%` Rebate)

All 6 criteria must pass for a given arm:

1. `windows_complete == 288`, `active_windows >= 100`, `total_fills >= 1,000`.
2. `Net PnL > $0.00` at `150 ms` (`0%` rebate, after taker fees and real settlement).
3. `Net PnL (ExTop5 windows) > $0.00` at `150 ms`.
4. `Net PnL > $0.00` at **both** `100 ms` and `150 ms`.
5. `MaxDD <= $100.00` AND `worst_single_window >= -$30.00`.
6. Accounting reconciliation: `abs(net_pnl - (settlement_payout - total_buy_cost - total_taker_fees)) < $0.0001`.

**Overall Gate Verdict:**
- `0 / 4` arms passing -> **`NO_GO` (KILL)**. Do not build taker pair-accumulation production code.
- `>= 1 / 4` arms passing -> **`CONDITIONAL_GO_TO_OOS`**. Seen-data pass only; unlocks a future virgin OOS pre-registration, not production code.

---

## Part 2: Execution Results & Verdict

- **Verdict:** **`NO_GO` (KILL) — `0 / 4` arms passed** at `L = 150 ms`, `0%` rebate.
- **Run integrity:** `288 / 288` complete windows (`slug_exact_match: true`), `1,866,727` matched event lines (`poly_book`, `poly_trade`, `poly_bba`, `market_discovered`), runtime `383.84s`.
- **Accounting reconciliation:** `max_window_recon_diff_usd = 0.0` across all `20 / 20` cells (`accounting_diff_usd <= 5.5e-12`).
- **Raw output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_taker_gate_results.json`.

### 2.1 Diagnostic `D0` — Book Upper Bound (`s7-s1-288w`)

| Metric | Value |
| --- | ---: |
| Populated two-sided `poly_book` snapshots | `848,877` |
| Instantaneous `best_ask(Up) + best_ask(Down)` min / `p10` / median | `$0.95` / `$1.01` / `$1.01` |
| Instantaneous ask sum `< $1.00` | `54` (`0.0064%`) |
| Instantaneous ask sum `< $0.981` (Platinum `25%` break-even) | `24` (`0.0028%`) |
| Instantaneous ask sum `< $0.975` (`0%` rebate break-even) | `9` (`0.0011%`) |
| Per-window oracle `min_t(Up) + min_t(Down)` median / mean (`t in [5s, 270s]`) | `$0.361` / `$0.3713` |
| Windows with oracle dip sum `< $0.975` / `< $1.00` | `288 / 288` (`100.0%`) |

**Reading:** Instantaneous cross-book taker arbitrage does not exist in `1¢` post-NEX books (`0.0011%` of snapshots below `$0.975`). Intrawindow price swings are large enough that every single window has an oracle pair sum far below par, so profitability depends entirely on avoiding adverse selection on the unpaired opening leg.

### 2.2 Full `4 Arms × 5 Latencies` Matrix (`0%` Rebate Primary)

| Arm | `L` (ms) | Active | Fills | Maker % | Avg Pair Cost | Payout (`$`) | Buy Cost (`$`) | Fees (`$`) | Gross Pre-Fee (`$`) | Net `0%` (`$`) | ExTop5 (`$`) | MaxDD (`$`) | Worst Win (`$`) | `25%` Rebate Net (`$`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A1_dip_fak` | 0 | 287 | 10,338 | 0.0% | 0.9934 | 49,320.70 | 50,212.83 | 1,193.72 | -892.13 | **-2,085.85** | -2,161.03 | 2,086.99 | -28.77 | -1,787.42 |
| `A1_dip_fak` | 50 | 287 | 10,024 | 0.0% | 0.9935 | 47,933.95 | 48,914.67 | 1,163.36 | -980.72 | **-2,144.08** | -2,227.62 | 2,144.08 | -27.88 | -1,853.24 |
| `A1_dip_fak` | 100 | 287 | 9,962 | 0.0% | 0.9923 | 47,567.69 | 48,651.25 | 1,158.44 | -1,083.56 | **-2,241.99** | -2,314.00 | 2,241.99 | -27.38 | -1,952.39 |
| `A1_dip_fak` | **150** | 287 | 9,899 | 0.0% | 0.9910 | 47,320.06 | 48,364.38 | 1,151.92 | -1,044.32 | **-2,196.25** | -2,265.46 | 2,196.25 | -26.48 | -1,908.27 |
| `A1_dip_fak` | 250 | 287 | 9,786 | 0.0% | 0.9886 | 46,806.35 | 47,741.30 | 1,138.46 | -934.95 | **-2,073.42** | -2,145.17 | 2,073.42 | -25.17 | -1,788.80 |
| `A2_bal48_fak` | 0 | 287 | 3,246 | 0.0% | 0.9481 | 14,741.24 | 14,972.64 | 386.98 | -231.40 | **-618.38** | -676.67 | 618.73 | -9.48 | -521.63 |
| `A2_bal48_fak` | 50 | 287 | 3,128 | 0.0% | 0.9417 | 14,218.45 | 14,437.32 | 375.39 | -218.87 | **-594.25** | -661.58 | 594.25 | -8.41 | -500.41 |
| `A2_bal48_fak` | 100 | 287 | 3,184 | 0.0% | 0.9388 | 14,478.06 | 14,663.58 | 382.51 | -185.53 | **-568.03** | -639.36 | 568.03 | -7.66 | -472.41 |
| `A2_bal48_fak` | **150** | 287 | 3,147 | 0.0% | 0.9358 | 14,347.62 | 14,500.92 | 378.90 | -153.30 | **-532.20** | -604.65 | 532.20 | -7.61 | -437.48 |
| `A2_bal48_fak` | 250 | 287 | 3,144 | 0.0% | 0.9310 | 14,323.49 | 14,436.30 | 378.54 | -112.81 | **-491.35** | -569.94 | 492.22 | -8.26 | -396.71 |
| `B1_dip_gtc` | 0 | 287 | 10,766 | 4.9% | 0.9941 | 49,485.24 | 50,425.60 | 1,181.56 | -940.36 | **-2,121.92** | -2,189.18 | 2,121.92 | -28.77 | -1,826.53 |
| `B1_dip_gtc` | 50 | 287 | 11,214 | 12.5% | 0.9957 | 48,617.52 | 49,740.78 | 1,134.10 | -1,123.27 | **-2,257.36** | -2,334.65 | 2,261.09 | -27.88 | -1,973.84 |
| `B1_dip_gtc` | 100 | 287 | 11,260 | 13.6% | 0.9945 | 48,363.70 | 49,522.34 | 1,126.36 | -1,158.65 | **-2,285.01** | -2,362.35 | 2,285.01 | -27.38 | -2,003.42 |
| `B1_dip_gtc` | **150** | 287 | 11,350 | 15.0% | 0.9937 | 48,123.73 | 49,255.91 | 1,117.36 | -1,132.19 | **-2,249.54** | -2,316.53 | 2,249.54 | -30.47 | -1,970.20 |
| `B1_dip_gtc` | 250 | 287 | 11,450 | 16.8% | 0.9920 | 47,637.77 | 48,818.65 | 1,102.88 | -1,180.88 | **-2,283.76** | -2,350.39 | 2,283.76 | -26.73 | -2,008.04 |
| `B2_bal48_gtc` | 0 | 287 | 3,266 | 4.3% | 0.9484 | 14,355.85 | 14,598.11 | 373.83 | -242.26 | **-616.09** | -679.06 | 621.53 | -9.48 | -522.63 |
| `B2_bal48_gtc` | 50 | 287 | 3,193 | 9.0% | 0.9434 | 13,577.65 | 13,818.95 | 347.40 | -241.29 | **-588.69** | -652.69 | 590.09 | -9.34 | -501.84 |
| `B2_bal48_gtc` | 100 | 287 | 3,299 | 11.0% | 0.9405 | 13,806.24 | 13,979.03 | 350.92 | -172.79 | **-523.71** | -593.83 | 527.25 | -8.87 | -435.98 |
| `B2_bal48_gtc` | **150** | 287 | 3,301 | 12.1% | 0.9383 | 13,709.87 | 13,876.65 | 347.64 | -166.78 | **-514.42** | -591.90 | 514.42 | -8.87 | -427.51 |
| `B2_bal48_gtc` | 250 | 287 | 3,297 | 15.5% | 0.9349 | 13,309.87 | 13,454.99 | 333.80 | -145.12 | **-478.91** | -561.17 | 479.49 | -8.87 | -395.47 |

### 2.3 Blocking Gate Matrix (`L = 150 ms`, `0%` Rebate)

| Criterion | `A1_dip_fak` | `A2_bal48_fak` | `B1_dip_gtc` | `B2_bal48_gtc` |
| --- | :---: | :---: | :---: | :---: |
| `c1` Coverage (`288w`, `>=100` active, `>=1,000` fills) | PASS | PASS | PASS | PASS |
| `c2` Net PnL `> $0` at `150 ms` | FAIL (`-$2,196.25`) | FAIL (`-$532.20`) | FAIL (`-$2,249.54`) | FAIL (`-$514.42`) |
| `c3` ExTop5 `> $0` at `150 ms` | FAIL (`-$2,265.46`) | FAIL (`-$604.65`) | FAIL (`-$2,316.53`) | FAIL (`-$591.90`) |
| `c4` Net PnL `> $0` at `100 ms` AND `150 ms` | FAIL | FAIL | FAIL | FAIL |
| `c5` `MaxDD <= $100` AND worst window `>= -$30` | FAIL | FAIL | FAIL | FAIL |
| `c6` Accounting reconciled (`< $0.0001`) | PASS | PASS | PASS | PASS |
| **Overall Arm Result** | **FAIL** | **FAIL** | **FAIL** | **FAIL** |

### 2.4 Why Every Arm Lost (Mechanism Diagnosis)

1. **Unpaired adverse selection dominates even before fees:** All `20 / 20` cells are deeply negative **gross before fees** (`-$112.81` to `-$1,180.88`). In `A2_bal48_fak @ 150 ms`, average pair cost across matched windows looked attractive (`$0.9358`), yet total payout (`$14,347.62`) still fell `$153.30` below buy cost (`$14,500.92`) before `$378.90` in fees. Unpaired opening legs that bought the losing side below `$0.48` failed to find a fee-profitable hedge and settled to `$0`.
2. **Zero latency does not rescue the mechanism:** Even at `0 ms` latency, `A1..B2` lose `-$616.09` to `-$2,121.92`.
3. **Conservative FIFO maker fills do not rescue it:** Resting unfilled remainders (`B1`/`B2`) achieved `12.1%–15.0%` maker fills at `150 ms`, saving only `$14.34–$52.40` in fees. In `B1_dip_gtc`, adverse selection on resting fills made Net PnL worse than `A1_dip_fak` (`-$2,249.54` vs `-$2,196.25`).
4. **Rebates do not rescue it:** Even assuming a `25%` Platinum taker rebate (unavailable below `$1M` 30-day weighted volume), the best cell at `150 ms` (`B2_bal48_gtc`) still loses **`-$427.51`** (`-$1.48/w`).
5. **Scope caveat:** This falsifies the four simple price-rule pair-accumulation hypotheses (`dip` and `<=0.48`, `FAK` and hybrid `GTC`) on the `288w` post-NEX `1¢` capture. It does not prove that no predictive/fair-value signal (e.g., Binance lead-lag or order-flow imbalance) could generate positive taker expectancy, and it does not test other market intervals (`BTC 15m`).

### 2.5 Decision

**`NO_GO` (KILL)** for simple dual-side taker/hybrid pair accumulation on BTC `5m` post-NEX `1¢` books. Do not implement production code for this mechanism and do not open a virgin OOS run for these four arms.
