# Stage 7 `288w` BTC 5m Taker & Hybrid Pair-Accumulation Offline Gate

- **Date:** `2026-12-22` (UTC)
- **Status:** Pre-registered read-only kill-test (seen data; **not** virgin out-of-sample confirmation, **not** production approval)
- **Branch:** `docs/288w-taker-pair-gate`
- **Evaluator script:** `docs/research/2026-12-22-5m-maker-edge-verification/run_288w_taker_pair_gate.py`
- **Unit tests:** `docs/research/2026-12-22-5m-maker-edge-verification/test_run_288w_taker_pair_gate.py`
- **JSON output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_taker_gate_results.json`
- **Origin:** Follows [REPORT.md](../research/2026-12-22-5m-maker-edge-verification/REPORT.md) §11–§12 (rejection of passive full-range maker ladder; `dangerously-skip-permissions` post-NEX taker + hybrid profile; `0x6e9deb` directional and `JimJab93` unprofitable small pair-collector checks).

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

*Pending replay execution.*
