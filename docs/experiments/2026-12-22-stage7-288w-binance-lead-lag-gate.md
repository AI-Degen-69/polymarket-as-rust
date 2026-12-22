# Stage 7 `288w` Binance BTC Spot → Polymarket BTC `5m` Lead-Lag Diagnostic & Taker Gate

- **Date:** `2026-12-22` (UTC)
- **Status:** Pre-registered read-only kill-test (seen data; **not** virgin out-of-sample confirmation, **not** production approval)
- **Branch:** `docs/288w-binance-lead-lag-gate`
- **Evaluator script:** `docs/research/2026-12-22-5m-maker-edge-verification/run_288w_binance_lead_lag.py`
- **Unit tests:** `docs/research/2026-12-22-5m-maker-edge-verification/test_run_288w_binance_lead_lag.py`
- **JSON output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_binance_lead_lag_results.json`
- **Origin:** Follows closure of passive full-range maker ladder ([REPORT.md](../research/2026-12-22-5m-maker-edge-verification/REPORT.md) §11) and simple dual-side taker/hybrid pair accumulation ([2026-12-22-stage7-288w-taker-pair-gate.md](2026-12-22-stage7-288w-taker-pair-gate.md), PR `#357`, `NO_GO`).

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

*Pending replay execution.*
