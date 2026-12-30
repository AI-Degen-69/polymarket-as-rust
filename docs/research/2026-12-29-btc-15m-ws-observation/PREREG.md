# Pre-Registration: `BTC 15m` `48`-Epoch Passive Maker & Swing-Pairing Test

- **Frozen:** `2026-12-29` (UTC, **before** any `data/pristine-15m/` window from `btc-15m-obs-20261229` is inspected)
- **Prior discovery data (burned for OOS):** `logs/research/2026-12-29-btc-15m-ws-observation/btc-15m-4w.jsonl` (`4` epochs, `00:30Z–01:30Z UTC`, `2026-12-29`, [REPORT.md](REPORT.md))
- **OOS target pool:** `data/pristine-15m/` (`source-origin = btc-15m-obs-20261229`, `6 × 8 = 48` requested epochs, minimum **`40`** clean complete `900s` windows required, `0` overlap with `btc-15m-4w.jsonl`)
- **Simulator:** [sim_15m_fifo.py](sim_15m_fifo.py) (stdlib Python only, zero Rust edits, zero live capital)

## 1. Execution & Accounting Assumptions

- **Maker rebate floor:** **`0%`** (small-operator baseline below `$200K` 30-day weighted maker volume).
- **Taker fees:** `$0.00` (all three arms are passive post-only `BUY` makers; no taker orders, no `SELL` stop-loss).
- **Wire placement delay:** **`40 ms`**. A new order submitted at `ts_ms` activates at `ts_ms + 40 ms`. If the level traded through before activation, it is re-anchored passively to `min(target_px, best_bid)` (never crosses as taker).
- **Conservative FIFO queue priority:** Upon activation at price `p`, `queue_ahead` initializes to the **full visible L2 bid depth** at `p`.
- **Mirror-safe queue drain:** A passive `BUY` on token `X` at limit `p` is drained by `LastTrade(X, Sell, px <= p)` or `LastTrade(opp(X), Buy, px >= 1 − p)`. Mirrored prints matching within `|Δts| <= 50 ms`, `|Δsize| <= 1e-4`, and `|p1 + p2 − 1.0| <= 0.011` are deduplicated so one match never drains the queue twice.
- **Fill mechanics:**
  - `px == p` (exact level): subtract trade size from `queue_ahead` first; any overflow fills our order at limit `p` up to remaining order size.
  - `px < p` (strictly through our bid): fill remaining order size at limit `p`.
- **Settlement & merge:** Once both legs fill (`paired_sh = min(up_sh, dn_sh)`), `MERGE` immediately (`gain = (1.00 − p_up − p_dn) * paired_sh`). Any unpaired shares hold to official Gamma settlement (`1.00` winner / `0.00` loser).
- **Cashflow identity (per window):** `abs(net_pnl − (merge_gain + settle_pnl)) < 1e-6` (`reconcile_diff == 0`).

## 2. Three Frozen Arms (`20 sh` Fixed Clip, Max `1` Leg-1 Entry per Epoch)

No parameter tuning is permitted after `data/pristine-15m/` begins accumulating.

| Arm ID | Hypothesis | Leg-1 Side & Entry Band | Active Window (`t` from start) | Leg-2 Opposite-Side Target (after Leg-1 fills at `p1`) |
| --- | --- | --- | :---: | --- |
| `fav_maker_75_92` | Favourites (`> $0.75`) earned positive direct (`+1.03¢`) & synthetic (`+2.30¢`) 60s markout on `4w` DEV; matches `@mo-money` `1798506900` | Passive `BUY` at `best_bid` when `0.75 <= best_bid <= 0.92` | `[60s, 720s]` | `min(opp_best_bid, floor_cent(1.00 − p1 − 0.04))` if `>= 0.01` |
| `mid_swing_30_45` | Mid-band passive entry + delayed swing pairing captured `sum = 0.508` (`+$492.66`) on `@mo-money` `1798505100` | Passive `BUY` on both `Up` and `Down` at `best_bid` when `0.30 <= best_bid <= 0.45` | `[30s, 600s]` | `min(opp_best_bid, floor_cent(1.00 − p1 − 0.06))` if `>= 0.01` |
| `cheap_buy_05_24` | Refutation control: tests whether buying `< $0.25` underdogs loses as §4.1 predicts (`-1.33¢ / -2.22¢` 60s) | Passive `BUY` on both `Up` and `Down` at `best_bid` when `0.05 <= best_bid <= 0.24` | `[30s, 720s]` | `min(opp_best_bid, floor_cent(1.00 − p1 − 0.06))` if `>= 0.01` |

*Order lifecycle note:* When an arm's Leg-1 order is resting and `best_bid` leaves the entry band (or moves away from our resting price? **No cancel-chase**: cancel only if `t` exits the active window or `best_bid` moves outside the band — keeps queue priority intact while inside the band!). Once **any** Leg-1 fill occurs (`> 0 sh`, wait until full `20 sh` or cancel partial? Cancel opposite Leg-1 immediately on first fill, allow current Leg-1 to finish filling up to `20 sh` while quoting Leg-2 for the filled quantity — **simpler frozen rule:** track exact `filled_sh_leg1` and quote Leg-2 for `filled_sh_leg1` while cancelling the opposite Leg-1 quote).

## 3. Screening GO / NO-GO Gate (`0%` Rebate Primary)

An arm clears screening **only** if **all five** conditions pass on `data/pristine-15m/` (`>= 40` clean complete windows):

1. `Net PnL > $0.00`
2. `ExTop3 Net PnL > $0.00` (remove the 3 highest-PnL windows)
3. `active_windows >= 20` (windows with `> 0` filled shares)
4. `t-stat >= +1.5` across active windows
5. `MaxDD <= 25%` of peak concurrent/max single-window capital committed (`$20 * max(p)` clip)

- **If `0 / 3` arms pass:** Close `BTC 15m` passive making (`NO_GO`). Do not modify `lifecycle.rs`.
- **If `>= 1` arm passes:** It earns a **fresh** multi-day validation pre-registration and `900s` lifecycle design review — still **not** live capital approval.
