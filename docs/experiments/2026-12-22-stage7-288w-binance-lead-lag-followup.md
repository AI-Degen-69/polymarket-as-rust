# Stage 7 `288w` Binance Lead-Lag Follow-Up Gate: Chase + Full Round-Trip Exit

- **Date:** `2026-12-22` (UTC)
- **Status:** Pre-registered read-only follow-up kill-test on **seen** `288w` data. Not virgin out-of-sample confirmation, not production approval.
- **Branch:** `docs/288w-binance-lead-lag-followup`
- **Evaluator script:** `docs/research/2026-12-22-5m-maker-edge-verification/run_288w_binance_lead_lag_followup.py`
- **Unit tests:** `docs/research/2026-12-22-5m-maker-edge-verification/test_run_288w_binance_lead_lag_followup.py`
- **JSON output:** `docs/research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_binance_lead_lag_followup_results.json`
- **Origin:** Follow-up to [PR #358](2026-12-22-stage7-288w-binance-lead-lag-gate.md). The pre-registered `L1-L4` stale-ask gate was `NO_GO` (`0/4`), but diagnostic `D1` measured a positive post-arrival drift after entry fee (`+2.69c/sh` at `5 bps`, `+7.63c/sh` at `10 bps`, `+2s` mid, `L = 150 ms`). This gate tests whether that residual survives realistic chase fills and full entry+exit taker fees.

---

## Part 1: Locked Pre-Registration

Locked and committed **before** executing the follow-up evaluator against `288w`. No parameter, threshold, arm, or gate rule may be edited after reading follow-up results.

### 1.1 Dataset and Why This Is Still Seen Data

- **Raw stream:** `data/raw/stage7-attempt3/20-12_02-28-24Z_24h1m37s_288w.jsonl.gz`
  - Complete windows: `288` (`2026-12-20T02:30Z..2026-12-21T02:30Z`, post-NEX `99.86%` `1c` spread regime).
  - Compressed `SHA-256`: `15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668`.
- **Settlement ground truth:** `winning_outcome` per `market_slug` (`288/288`) from `logs/experiments/2026-12-21_1c-gate-study/s7-s1-288w/ctrl_46b_spr2c/ctrl_46b_spr2c.jsonl`.
- **Seen-data caveat:** `D1` already inspected this capture. Only `133` impulses at `5 bps` and `27` at `10 bps` were observed in `D1` (cooldown `2,000 ms`, `poly_up_mid in [0.15, 0.85]`, `t_rel in [5s, 280s]`). This follow-up can only kill or refine the hypothesis. A pass requires a new unseen capture before any production code or live capital.

### 1.2 Market and Execution Contract

- **Taker fee:** `fee_usd = shares * 0.05 * price * (1.0 - price)` on every taker buy entry and every taker sell exit.
- **Maker fee:** `0.0` (no maker orders in this gate).
- **Primary blocking rebate rate:** `0%` taker rebate. Report-only diagnostic: `25%` rebate sensitivity (`net_pnl + 0.25 * total_fees`).
- **Latency grid (one-way delay after Dublin capture `ts_unix_ms`):** `0, 50, 100, 150, 250 ms`. Primary blocking latency: `150 ms`. Must also stay positive at `100 ms`.
- **Clip size:** `10.0` shares, FAK (unfilled remainder cancels immediately at arrival).
- **Window:** `t_rel in [5s, 285s]`; force-cancel pending orders at `expiry_ms = epoch_ms + 300_000`.
- **Caps:** max `20` entries per window, global trigger cooldown `2,000 ms`.
- **Signal:** Binance rolling `1,000 ms` return `ret_bps` from received `BookTicker` mid or `AggTrade` price (same feed path as `D1`). Direction `Up` if `ret_bps > 0`, else `Down`. Trigger only when `abs(ret_bps) >= theta`, `0.15 <= best_ask(dir) <= 0.85`, displayed top ask size `>= 5.0` shares, and within the window/cooldown caps.
- **Entry order:** At trigger, `p_limit = min(0.99, round(best_ask(dir) + chase_tol, 6))`. On the first stream event with `ts >= t_trig + L`, walk the ask ladder ascending while `ask_px <= p_limit`, filling up to `10` shares. Charge entry taker fee per fill. Cancel any unfilled remainder.
- **Exit order:** For arms with an exit delay `E`, after an entry fill at arrival time `ts_fill`, schedule a taker SELL of those filled shares at `t_exit = ts_fill + E + L` if `t_exit < expiry_ms`. On the first event with `ts >= t_exit`, walk the bid ladder descending (no price limit), filling available displayed size, and charge exit taker fee per fill. Any shares not sold before expiry (including exits scheduled at or after expiry) are held to settlement.
- **Settlement:** `payout = q_up` if `winner == "Up"` else `q_dn`; `net_pnl = payout + sell_proceeds - buy_cost - fees`.
- **Accounting invariant:** per-window and aggregate `net_pnl == payout + sell_proceeds - buy_cost - fees`; reconciliation diff `< $1e-6` per window and `< $1e-4` per cell.

### 1.3 Eight Pre-Registered Arms

| Arm | `theta` (bps) | Chase tolerance | Exit |
| --- | ---: | ---: | --- |
| `R1_imp5_chase3_exit2s` | `5` | `+3c` | taker sell `+2s` after fill |
| `R2_imp5_chase5_exit2s` | `5` | `+5c` | taker sell `+2s` after fill |
| `R3_imp5_chase5_exit5s` | `5` | `+5c` | taker sell `+5s` after fill |
| `R4_imp10_chase3_exit2s` | `10` | `+3c` | taker sell `+2s` after fill |
| `R5_imp10_chase5_exit2s` | `10` | `+5c` | taker sell `+2s` after fill |
| `R6_imp10_chase5_exit5s` | `10` | `+5c` | taker sell `+5s` after fill |
| `R7_imp10_chase8_hold` | `10` | `+8c` | hold to settlement |
| `R8_imp5_chase5_hold` | `5` | `+5c` | hold to settlement |

### 1.4 Blocking PASS/FAIL Criteria (`L = 150 ms`, `0%` Rebate)

All 6 criteria must pass for an arm:

1. `c1_coverage`: `windows_complete == 288`, `active_windows >= 10`, `entry_fills >= 20`, and `entry_fill_rate_pct >= 50.0` at `150 ms`.
2. `c2_net_positive_150ms`: `net_pnl_usd > 0.0` at `150 ms`.
3. `c3_ex_top5_positive_150ms`: `net_pnl_ex_top5_usd > 0.0` at `150 ms`.
4. `c4_net_positive_100_and_150ms`: `net_pnl_usd > 0.0` at both `100 ms` and `150 ms`.
5. `c5_tail_and_dd_150ms`: `max_dd_usd <= $100.00` and `worst_window_usd >= -$40.00` at `150 ms`.
6. `c6_accounting_reconciled`: `accounting_diff_usd < $0.0001` in every latency cell.

**Overall Follow-Up Verdict:**
- `0 / 8` passing -> **`NO_GO` (KILL)**. Do not pursue this lead-lag path further without a new independent rationale.
- `>= 1 / 8` passing -> **`CONDITIONAL_GO_TO_FRESH_CAPTURE`**. Seen-data pass only. Requires a new unseen capture OOS pre-registration before any strategy code or live capital.

Report-only diagnostics (not blocking): `250 ms` net PnL, net per entry share, profitable-window count, and `25%` rebate sensitivity.

---

## Part 2: Results

Executed `2026-12-22` against the `288w` capture after pre-registration commit `8e41ab4`.

### 2.1 Coverage and Accounting

- Windows matched: `288 / 288` (`slug_exact_match = true`).
- Runtime: `379.83 s`. Parsed event lines: `2,610,011`; dedup-skipped `BookTicker` lines: `11,757,010`.
- Reconciliation: `max_window_recon_diff_usd = 0.0` across all `40` cells (`8` arms x `5` latencies); `max accounting_diff_usd = 8.53e-14`.
- Triggers are identical across arms of the same threshold: `134` at `5 bps`, `28` at `10 bps`.

### 2.2 Gate Results at `L = 150 ms`, `0%` Rebate (Blocking)

| Arm | Triggers | Entry fills (%) | Avg entry | Fees (`$`) | Net (`$`) | ExTop5 (`$`) | MaxDD (`$`) | Worst window (`$`) | Failed criteria |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `R1_imp5_chase3_exit2s` | `134` | `72` (`53.7%`) | `0.5446` | `14.46` | **`-10.36`** | `-18.06` | `14.12` | `-2.34` | `c2`, `c3`, `c4` |
| `R2_imp5_chase5_exit2s` | `134` | `85` (`63.4%`) | `0.5522` | `16.94` | **`-9.44`** | `-18.32` | `14.47` | `-2.34` | `c2`, `c3`, `c4` |
| `R3_imp5_chase5_exit5s` | `134` | `85` (`63.4%`) | `0.5522` | `17.01` | **`-13.06`** | `-20.30` | `13.85` | `-2.72` | `c2`, `c3`, `c4` |
| `R4_imp10_chase3_exit2s` | `28` | `9` (`32.1%`) | `0.5789` | `1.38` | **`-0.58`** | `-2.04` | `2.04` | `-1.10` | `c1`, `c2`, `c3`, `c4` |
| `R5_imp10_chase5_exit2s` | `28` | `11` (`39.3%`) | `0.5873` | `1.80` | **`+1.30`** | `-2.14` | `2.14` | `-1.10` | `c1`, `c3` |
| `R6_imp10_chase5_exit5s` | `28` | `11` (`39.3%`) | `0.5873` | `1.80` | **`+0.20`** | `-3.17` | `3.14` | `-1.68` | `c1`, `c3` |
| `R7_imp10_chase8_hold` | `28` | `17` (`60.7%`) | `0.5906` | `1.54` | **`+8.06`** | `-10.05` | `11.08` | `-6.11` | `c1`, `c3` |
| `R8_imp5_chase5_hold` | `134` | `85` (`63.4%`) | `0.5522` | `8.53` | **`-65.13`** | `-105.85` | `71.07` | `-28.86` | `c2`, `c3`, `c4` |

- **Verdict: `NO_GO` (`0 / 8` arms passed).**
- `c1_coverage` failed for all `10 bps` arms: `R4–R6` filled fewer than `20` entries (`9–11`) and at `< 50%` fill rate (`32.1%–39.3%`); `R7` filled `17` entries (`< 20`). All three `5 bps` chase+exit arms passed `c1` (`53.7%–63.4%`) and still failed `c2/c3/c4`.
- Every arm has **negative `exTop5` at `150 ms`** (`-$2.04` to `-$105.85`); the positive `150 ms` nets for `R5`, `R6`, and `R7` rest on a few windows and fail `c3` (and `c1`).

### 2.3 Latency Sensitivity (Net PnL, `$`, `0%` Rebate)

| Arm | `0 ms` | `100 ms` | `150 ms` | `250 ms` |
| --- | ---: | ---: | ---: | ---: |
| `R1_imp5_chase3_exit2s` | `+90.77` | `-0.37` | `-10.36` | `-19.48` |
| `R2_imp5_chase5_exit2s` | `+90.77` | `+8.88` | `-9.44` | `-17.19` |
| `R3_imp5_chase5_exit5s` | `+86.76` | `-1.44` | `-13.06` | `-15.77` |
| `R4_imp10_chase3_exit2s` | `+44.10` | `+2.69` | `-0.58` | `-1.69` |
| `R5_imp10_chase5_exit2s` | `+44.10` | `+9.28` | `+1.30` | `+0.82` |
| `R6_imp10_chase5_exit5s` | `+39.47` | `+3.43` | `+0.20` | `-0.60` |
| `R7_imp10_chase8_hold` | `+68.22` | `+25.25` | `+8.06` | `+8.57` |
| `R8_imp5_chase5_hold` | `+57.83` | `-59.53` | `-65.13` | `-65.32` |

- At `150 ms` with a `25%` rebate, `R5`/`R6`/`R7` stay small-positive (`+$1.75`/`+$0.65`/`+$8.44`) and the rest stay negative (`-$8.81` to `-$63.00`); coverage and `exTop5` still fail.
- At `0 ms`, chase+exit arms are strongly positive (`+$39` to `+$91`), but the edge decays monotonically with latency and is gone by `100–150 ms`. Average entry price rises from `~0.50` at `0 ms` to `0.53–0.59` at `150 ms` as the ask runs away.

### 2.4 Interpretation and Limitations

- The `D1` `+2s` mid drift does not convert into executable round-trip profit at Dublin `150 ms` latency: chasing pays the moved ask, exiting at the bid pays the spread, and both legs pay taker fees.
- Holding to settlement is worse (`R8` `-$65.13`, max DD `$71.07` at `150 ms`), so the residual is not a settlement edge either.
- Seen data on `288w`, small trigger count (`28` at `10 bps`), no per-fill queue or partial-book realism beyond displayed size, and one-way latency applied equally to entries and exits.
- **Follow-up closed. `NO_GO` kills the Binance spot lead-lag chase/exit path on `5m` in the `1c` regime.** Do not spend a fresh capture on this mechanism unless a new independent rationale appears (for example, a materially faster feed path that changes the `94 ms` Binance lag or a different signal family).
