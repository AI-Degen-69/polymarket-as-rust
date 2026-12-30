# Stage 7 `288w` Binance BTC Spot → Polymarket BTC `5m` Lead-Lag Diagnostic & Taker Gate

- **Date:** `2026-12-22` (UTC)
- **Status:** Pre-registered read-only kill-test (seen data; **not** virgin out-of-sample confirmation, **not** production approval)
- **Branch:** `docs/288w-binance-lead-lag-gate`
- **Evaluator script:** `docs/research/2026-12-22-5m-maker-edge-verification/run_288w_binance_lead_lag.py`
- **Unit tests:** `docs/research/2026-12-22-5m-maker-edge-verification/test_run_288w_binance_lead_lag.py`
- **JSON output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_binance_lead_lag_results.json`
- **Origin:** Follows closure of passive full-range maker ladder ([REPORT.md](../../research/2026-12-22-5m-maker-edge-verification/REPORT.md) §11) and simple dual-side taker/hybrid pair accumulation ([2026-12-22-stage7-288w-taker-pair-gate.md](2026-12-22-stage7-288w-taker-pair-gate.md), PR `#357`, `NO_GO`).

---

## Part 1: Locked Pre-Registration

Locked and committed **before** executing the evaluator against the `288w` capture. No parameter, threshold, latency, or gate rule may be edited after reading `288w` results.

### 1.1 Dataset and Observer Geometry (Seen Kill-Test, NOT Virgin OOS)

- **Raw stream:** `data/raw/stage7-attempt3/20-12_02-28-24Z_24h1m37s_288w.jsonl.gz`
  - Complete windows: `288` (`2026-12-20T02:30Z..2026-12-21T02:30Z`, post-NEX `99.86%` `1¢` spread regime).
  - Compressed `SHA-256`: `15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668`.
- **Settlement ground truth:** `winning_outcome` per `market_slug` (`288/288`) extracted from `logs/experiments/2026-12-21_1c-gate-study/s7-s1-288w/ctrl_46b_spr2c/ctrl_46b_spr2c.jsonl`.
- **Observer geometry (spot-checked on first `200k` lines):** Recorded on AWS `eu-west-1` (Dublin).
  - Binance `AggTrade` arrival lag (`rx - exch_ts`): median `+106 ms`.
  - Polymarket `BestBidAsk` arrival lag (`rx - exch_ts`): median `+12 ms`.
  - Structural wire-latency disadvantage on Binance relative to Polymarket from Dublin: `~94 ms` (full-capture medians recorded by `D1`).

### 1.2 Market and Execution Contract

- **Taker fee formula:** `fee_usd = shares * 0.05 * price * (1.0 - price)` on every taker buy and every taker sell exit.
- **Primary blocking rebate rate:** `0%` taker rebate.
  - Report-only diagnostic also reports `25%` Platinum taker-rebate sensitivity (`net_pnl + 0.25 * total_fees`).
- **Latency grid (one-way order submission delay `L` after Dublin `ts_unix_ms`):** `0, 50, 100, 150, 250 ms`.
  - Primary blocking latency: **`150 ms`** (must also stay positive at `100 ms`).
- **Clip size:** `10.0` shares (`orderMinSize = 5.0`; order triggers only when displayed top ask size is `>= 5.0` shares).
- **Trading window per 300s epoch:** `t_rel in [5s, 285s]` (`t_rel = (ts_unix_ms - epoch_ms) / 1000.0`).
- **Per-window exposure cap:** max `20` entries (`200` shares max) per window; global trigger cooldown `2,000 ms`.

### 1.3 Diagnostic `D1` — Microstructure Lead-Lag Curve (Non-Trading)

- Maintain Binance spot mid from `BookTicker` (`(bid_e8 + ask_e8) / 2e8`) and `AggTrade` (`price_e8 / 1e8`), with a rolling `1,000 ms` lookback deque `(ts_ms, spot_px)`.
- Trigger a `D1` impulse whenever `abs(ret_1000ms) >= theta` for `theta in {5, 10, 15, 25} bps` (with `2,000 ms` refractory cooldown per threshold while `poly_up_mid in [0.15, 0.85]` and `t_rel in [5s, 280s]`).
- At each impulse (`sign = +1` if `ret > 0` else `-1`):
  - **Pre-arrival Polymarket move (Dublin `rx` clock):** `sign * (poly_up_mid(t_rx) - poly_up_mid(t_rx - d))` for `d in {100, 250, 500} ms`. Positive values indicate Polymarket **already moved** before Binance arrived in Dublin.
  - **Post-arrival Polymarket move (Dublin `rx` clock):** `sign * (poly_up_mid(t_rx + h) - poly_up_mid(t_rx))` for `h in {50, 100, 150, 250, 500, 1000, 2000, 5000} ms`.
  - **Net tradable residual after delay `L` (`0, 50, 100, 150, 250 ms`):**
    - To `+2,000 ms` mid: `dir_mid(t_rx + 2000) - best_ask_dir(t_rx + L) - taker_fee_per_sh(best_ask_dir(t_rx + L))`.
    - To settlement: `dir_settlement - best_ask_dir(t_rx + L) - taker_fee_per_sh(best_ask_dir(t_rx + L))`.
- **Exchange-time cross-check (`D1_exch`):** On `AggTrade`-triggered `>= 10 bps` impulses (`exch_ts_ms` rolling `1,000 ms` return), measure signed `poly_up_mid` change relative to `AggTrade.exch_ts_ms` using authentic `poly_bba.exch_ts_ms` at horizons `{-100, +50, +100, +150, +250, +500, +1000} ms`. This separates global exchange lead-lag from Dublin wire lag.

### 1.4 Four Pre-Registered Executable Taker-Sniping Arms (`L1`–`L4`)

Signal: Binance `1,000 ms` return `ret = (spot_now - spot_1s_ago) / spot_1s_ago`, direction `Up` if `ret > 0` else `Down`, gated by `0.15 <= best_ask(dir) <= 0.85`, `displayed_top_ask_size(dir) >= 5.0`, `t_rel in [5s, 285s]`, `2,000 ms` cooldown, max `20` entries per window.

| Arm | Threshold | Entry Order (`FAK`) | Exit |
| --- | ---: | --- | --- |
| `L1_imp10_stale_hold` | `>= 10 bps` | BUY `10` sh at `p_limit = best_ask` | Hold to settlement |
| `L2_imp20_stale_hold` | `>= 20 bps` | BUY `10` sh at `p_limit = best_ask` | Hold to settlement |
| `L3_imp15_tol1c_hold` | `>= 15 bps` | BUY `10` sh at `p_limit = min(0.99, best_ask + 0.01)` | Hold to settlement |
| `L4_imp15_stale_exit5s` | `>= 15 bps` | BUY `10` sh at `p_limit = best_ask` | Taker SELL `5,000 ms` after fill (arriving `+L`), else hold to settlement |

Arrival execution walks the displayed ask ladder ascending while `ask_px <= p_limit` (or bid ladder descending for `L4` exit), charging exact taker fee per level. Unfilled entry remainder cancels immediately (`FAK`).

### 1.5 Pre-Registered Blocking PASS/FAIL Criteria (`L = 150 ms`, `0%` Rebate)

All 6 criteria must pass for a given arm:

1. `windows_complete == 288`, `active_windows >= 50`, `total_fills >= 200`.
2. `Net PnL > $0.00` at `150 ms` (`0%` rebate, after fees and real settlement/exits).
3. `Net PnL (ExTop5 windows) > $0.00` at `150 ms`.
4. `Net PnL > $0.00` at **both** `100 ms` and `150 ms`.
5. `MaxDD <= $150.00` AND `worst_single_window >= -$40.00`.
6. Accounting reconciliation: `abs(net_pnl - (total_proceeds - total_buy_cost - total_fees)) < $0.0001` across all latencies (`total_proceeds = sell_proceeds + settlement_payout`).

**Overall Gate Verdict:**
- `0 / 4` arms passing -> **`NO_GO` (KILL)**.
- `>= 1 / 4` arms passing -> **`CONDITIONAL_GO_TO_OOS`** (seen-data pass only; unlocks future virgin capture OOS pre-registration, not production code).

---

## Part 2: Execution Results & Verdict

- **Pre-registered gate verdict:** **`NO_GO` (`0 / 4` arms passed)** at `L = 150 ms`, `0%` rebate. Every arm failed `c1_coverage` (`1–4` fills across `288` windows) because `10–20 bps` impulses were rare and `0¢–1¢` chase tolerance missed `75%–93%` of repricings during `150 ms`.
- **Diagnostic `D1` signal finding (hypothesis-generating on seen `288w` data, NOT validation):** Unlike every passive maker and pair-accumulation test so far, `D1` measured a **large, fee-positive post-arrival Polymarket mid drift** at `L = 150 ms` (`+2.69¢/sh` mean to `+2s` mid at `5 bps`, `n=133`; `+7.63¢/sh` at `10 bps`, `n=27`; `+13.19¢/sh` at `15 bps`, `n=11`).
- **Run integrity:** `288 / 288` complete windows (`slug_exact_match: true`), `2,610,011` parsed events, `11,757,010` qty-only `BookTicker` ticks skipped via byte dedup, runtime `271.2s`.
- **Accounting reconciliation:** `max_window_recon_diff_usd = 0.0` across all `20 / 20` cells (`accounting_diff_usd <= 1.5e-14`).
- **Raw output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_binance_lead_lag_results.json`.

### 2.1 Feed Latency Geometry (Full `288w` Capture, `rx - exch_ts`)

| Feed | Samples (`n`) | `p50` (ms) | `p90` (ms) | Min (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Binance `AggTrade` | `1,006,607` | `105` | `108` | `100` | `320` |
| Polymarket `BestBidAsk` | `348,348` | `11` | `26` | `6` | `1,542` |

Dublin (`eu-west-1`) sees Binance **`~94 ms` later** than Polymarket relative to each exchange's timestamp.

### 2.2 Diagnostic `D1` — Dublin `rx`-Clock Lead-Lag Curve (Cents, Mean / Median)

| `θ` (bps) | `n` | `-500ms` | `-250ms` | `-100ms` | `+50ms` | `+100ms` | `+150ms` | `+250ms` | `+500ms` | `+1000ms` | `+2000ms` | `+5000ms` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `5` | `133` | `+4.14` / `+2.0` | `+3.12` / `+1.0` | `+2.20` / `0.0` | `+1.56` / `+0.5` | `+4.00` / `+2.0` | `+5.81` / `+3.0` | `+7.83` / `+5.0` | `+9.15` / `+5.0` | `+9.65` / `+5.0` | `+10.02` / `+5.5` | `+9.77` / `+7.0` |
| `10` | `27` | `+7.28` / `+2.0` | `+6.62` / `+1.0` | `+4.99` / `0.0` | `+4.33` / `+2.0` | `+6.91` / `+4.0` | `+10.11` / `+8.0` | `+13.81` / `+9.0` | `+16.24` / `+12.0` | `+17.91` / `+17.0` | `+19.49` / `+15.0` | `+17.55` / `+11.0` |
| `15` | `11` | `+16.29` / `+16.0` | `+16.01` / `+15.0` | `+10.92` / `+8.0` | `+3.68` / `+1.0` | `+5.50` / `+3.0` | `+7.82` / `+5.0` | `+13.41` / `+8.5` | `+15.32` / `+12.0` | `+18.86` / `+16.0` | `+23.08` / `+16.0` | `+20.40` / `+16.0` |
| `25` | `2` | `+5.50` / `+5.5` | `+5.50` / `+5.5` | `+5.50` / `+5.5` | `+11.50` / `+11.5` | `+16.25` / `+16.3` | `+20.75` / `+20.8` | `+33.00` / `+33.0` | `+37.25` / `+37.3` | `+47.00` / `+47.0` | `+61.00` / `+61.0` | `+63.50` / `+63.5` |

### 2.3 Net Tradable Residual After Entry Taker Fee (Cents/Share, Mean / Median)

Measured from `best_ask_dir(t_rx + L)` minus `taker_fee(1, best_ask_dir(t_rx + L))` (`0%` rebate):

| `θ` (bps) | `n` | Horizon | `L = 0 ms` | `L = 50 ms` | `L = 100 ms` | `L = 150 ms` | `L = 250 ms` |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `5` | `133` | `+2s` mid | `+8.43` / `+4.31` | `+7.06` / `+3.29` | `+4.36` / `+1.59` | **`+2.69` / `+0.59`** | `+0.69` / `-0.74` |
| `5` | `133` | Settlement | `+4.58` / `+18.23` | `+3.22` / `+16.29` | `+0.52` / `+14.36` | **`-1.15` / `+14.36`** | `-3.15` / `+13.40` |
| `10` | `27` | `+2s` mid | `+17.95` / `+13.36` | `+13.70` / `+9.01` | `+10.78` / `+8.30` | **`+7.63` / `+3.54`** | `+4.03` / `+2.26` |
| `10` | `27` | Settlement | `+25.93` / `+31.89` | `+21.69` / `+25.04` | `+18.77` / `+23.09` | **`+15.61` / `+22.11`** | `+12.02` / `+18.23` |
| `15` | `11` | `+2s` mid | `+21.52` / `+14.59` | `+17.66` / `+11.56` | `+15.19` / `+11.56` | **`+13.19` / `+11.56`** | `+7.64` / `+7.31` |
| `15` | `11` | Settlement | `+19.21` / `+23.09` | `+15.36` / `+22.11` | `+12.89` / `+21.14` | **`+10.88` / `+20.17`** | `+5.34` / `+16.29` |
| `25` | `2` | `+2s` mid | `+59.23` | `+47.98` | `+39.32` | `+37.30` | `+25.29` |
| `25` | `2` | Settlement | `+80.23` | `+68.98` | `+60.32` | `+58.30` | `+46.29` |

*(Note: `+2s` mid residuals do **not** deduct exit spread/exit taker fee; settlement residuals do **not** require an exit fee.)*

### 2.4 Diagnostic `D1_exch` — Exchange-Time Cross-Check (`AggTrade` `>= 10 bps`, `n = 28`)

| `-100ms` (`n=22`) | `+50ms` | `+100ms` | `+150ms` | `+250ms` | `+500ms` | `+1000ms` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `+2.79` / `0.0` | `+7.93` / `+3.5` | `+9.05` / `+4.8` | `+13.43` / `+9.5` | `+18.77` / `+16.3` | `+20.90` / `+16.3` | `+20.60` / `+15.3` |

Even on the exchange clock (`exch_ts_ms`), Polymarket repricing is **not** instantaneous — it unfolds over `50–500 ms` (`+7.9¢` at `+50 ms` to `+20.9¢` at `+500 ms`).

### 2.5 Full `4 Arms × 5 Latencies` Execution Table (`0%` Rebate Primary)

| Arm | `L` (ms) | Active | Trig | Entry Fills | Fill % | Exit Fills | Gross Pre-Fee (`$`) | Fees (`$`) | Net `0%` (`$`) | ExTop5 (`$`) | MaxDD (`$`) | Worst Win (`$`) | `25%` Rebate (`$`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `L1_imp10_stale_hold` | 0 | 23 | 28 | 28 | 100.0% | 0 | +69.70 | 2.65 | +67.05 | +20.27 | 6.01 | -6.01 | +67.71 |
| `L1_imp10_stale_hold` | 50 | 9 | 28 | 11 | 39.3% | 0 | +17.47 | 0.89 | +16.58 | -4.53 | 7.60 | -6.01 | +16.80 |
| `L1_imp10_stale_hold` | 100 | 6 | 28 | 6 | 21.4% | 0 | +8.34 | 0.39 | +7.95 | -4.26 | 4.26 | -2.70 | +8.05 |
| `L1_imp10_stale_hold` | **150** | 2 | 28 | 2 | 7.1% | 0 | -4.10 | 0.16 | **-4.26** | -4.26 | 4.26 | -2.70 | -4.22 |
| `L1_imp10_stale_hold` | 250 | 1 | 28 | 1 | 3.6% | 0 | -1.50 | 0.06 | -1.56 | -1.56 | 1.56 | -1.56 | -1.55 |
| `L2_imp20_stale_hold` | 0 | 4 | 4 | 4 | 100.0% | 0 | +15.43 | 0.34 | +15.09 | -2.70 | 2.70 | -2.70 | +15.17 |
| `L2_imp20_stale_hold` | 50 | 2 | 4 | 2 | 50.0% | 0 | -0.10 | 0.19 | -0.29 | -2.70 | 2.70 | -2.70 | -0.24 |
| `L2_imp20_stale_hold` | 100 | 1 | 4 | 1 | 25.0% | 0 | -2.60 | 0.10 | -2.70 | -2.70 | 2.70 | -2.70 | -2.67 |
| `L2_imp20_stale_hold` | **150** | 1 | 4 | 1 | 25.0% | 0 | -2.60 | 0.10 | **-2.70** | -2.70 | 2.70 | -2.70 | -2.67 |
| `L2_imp20_stale_hold` | 250 | 0 | 4 | 0 | 0.0% | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| `L3_imp15_tol1c_hold` | 0 | 10 | 10 | 10 | 100.0% | 0 | +25.29 | 0.96 | +24.33 | -3.66 | 3.61 | -3.61 | +24.57 |
| `L3_imp15_tol1c_hold` | 50 | 5 | 10 | 5 | 50.0% | 0 | +15.10 | 0.49 | +14.61 | -2.70 | 2.70 | -2.70 | +14.73 |
| `L3_imp15_tol1c_hold` | 100 | 3 | 10 | 3 | 30.0% | 0 | +0.84 | 0.21 | +0.62 | -2.70 | 2.70 | -2.70 | +0.68 |
| `L3_imp15_tol1c_hold` | **150** | 2 | 10 | 2 | 20.0% | 0 | -0.13 | 0.19 | **-0.32** | -2.70 | 2.70 | -2.70 | -0.28 |
| `L3_imp15_tol1c_hold` | 250 | 1 | 10 | 1 | 10.0% | 0 | +2.40 | 0.09 | +2.31 | 0.00 | 0.00 | 0.00 | +2.33 |
| `L4_imp15_stale_exit5s` | 0 | 10 | 10 | 10 | 100.0% | 10 | +21.88 | 1.79 | +20.10 | +2.94 | 0.05 | -0.05 | +20.54 |
| `L4_imp15_stale_exit5s` | 50 | 3 | 10 | 3 | 30.0% | 3 | +3.80 | 0.58 | +3.22 | 0.00 | 0.00 | 0.00 | +3.37 |
| `L4_imp15_stale_exit5s` | 100 | 3 | 10 | 3 | 30.0% | 3 | +2.04 | 0.39 | +1.65 | 0.00 | 0.00 | 0.00 | +1.75 |
| `L4_imp15_stale_exit5s` | **150** | 2 | 10 | 2 | 20.0% | 2 | +1.16 | 0.30 | **+0.87** | 0.00 | 0.00 | 0.00 | +0.94 |
| `L4_imp15_stale_exit5s` | 250 | 0 | 10 | 0 | 0.0% | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |

### 2.6 Blocking Gate Matrix (`L = 150 ms`, `0%` Rebate)

| Criterion | `L1_imp10_stale_hold` | `L2_imp20_stale_hold` | `L3_imp15_tol1c_hold` | `L4_imp15_stale_exit5s` |
| --- | :---: | :---: | :---: | :---: |
| `c1` Coverage (`288w`, `>=50` active, `>=200` fills) | FAIL (`2` / `2`) | FAIL (`1` / `1`) | FAIL (`2` / `2`) | FAIL (`2` / `4`) |
| `c2` Net PnL `> $0` at `150 ms` | FAIL (`-$4.26`) | FAIL (`-$2.70`) | FAIL (`-$0.32`) | PASS (`+$0.87`) |
| `c3` ExTop5 `> $0` at `150 ms` | FAIL (`-$4.26`) | FAIL (`-$2.70`) | FAIL (`-$2.70`) | FAIL (`$0.00`) |
| `c4` Net PnL `> $0` at `100 ms` AND `150 ms` | FAIL | FAIL | FAIL | PASS |
| `c5` `MaxDD <= $150` AND worst window `>= -$40` | PASS | PASS | PASS | PASS |
| `c6` Accounting reconciled (`< $0.0001`) | PASS | PASS | PASS | PASS |
| **Overall Arm Result** | **FAIL** | **FAIL** | **FAIL** | **FAIL** |

### 2.7 Interpretation and Critical Caveats

1. **Why the pre-registered arms failed (`NO_GO` stands):** `10–20 bps` 1-second Binance moves occurred only `4–28` times in `24h` (`288w`), and tight `0¢–1¢` chase limits missed `75%–93%` of arrivals at `150 ms` because the ask repriced `+4¢` to `+10¢` during transit — creating adverse selection in the `1–2` fills that *did* stay stale (`L1 @ 150 ms` lost `-$4.26`).
2. **Why `D1` matters (the first genuinely positive post-NEX signal):** Even from Dublin (`+94 ms` Binance lag), Polymarket keeps drifting in the impulse direction for `500–2,000 ms` after arrival (`+10.0¢` at `5 bps`, `+19.5¢` at `10 bps`). Unlike `0¢` stale-ask chasing, `D1` tracks `best_ask(t_rx + L)` **without** cancelling when it moved slightly — leaving `+2.69¢/sh` (`5 bps`, `+2s` mid) and `+7.63¢/sh` (`10 bps`, `+2s` mid) **after entry fee** at `L = 150 ms`.
3. **Important caveats — do NOT overclaim:**
   - **Small sample / seen data:** Only `27` impulses at `10 bps` and `133` at `5 bps` inside one `24h` capture (`288w`).
   - **Pre-arrival leakage exists:** Mean `-100 ms` pre-arrival move is `+2.20¢` (`5 bps`), `+4.99¢` (`10 bps`), `+10.92¢` (`15 bps`), confirming faster traders already reprice part of the move before Dublin sees Binance.
   - **Settlement vs `+2s` exit divergence at `5 bps`:** Mean net residual at `150 ms` for `5 bps` is **`+2.69¢/sh`** to `+2s` mid (before exit fee/spread) but **`-1.15¢/sh`** to settlement (median `+14.36¢`). That strongly favors short-horizon exits or higher impulse thresholds over blind holds.
   - **Not validated for production or live capital:** Next valid step is a **fresh pre-registration** testing wider chase tolerances (`+3¢/+5¢/+8¢` or marketable `FAK`) and lower thresholds (`3–5 bps`, with `2s/5s` exits deducting full entry+exit taker fees), followed by validation on a **new unseen capture**.
