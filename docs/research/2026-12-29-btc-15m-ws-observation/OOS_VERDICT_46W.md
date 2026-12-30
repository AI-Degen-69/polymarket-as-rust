# OOS Verdict: `BTC 15m` `46`-Window Frozen Evaluation (`0 / 3` **`NO_GO`**)

- **Date:** `2026-12-29` (UTC span: `08:15:00Z – 22:15:00Z`, `~14h`, `6/6` capture sessions)
- **Pre-registration:** [PREREG.md](PREREG.md) (frozen before any `data/pristine-15m/` window existed)
- **Pool:** `data/pristine-15m/` (`source_origin = btc-15m-obs-20261229`, **`46`** clean complete `900s` epochs, `2` quarantined for `Disconnected,StaleTimeout`, `10.90 GB` raw auto-cleaned, **`0`** overlap with burned `4w` DEV)
- **Resolutions:** `46 / 46` `gamma_closed` (`0` pending / inferred)
- **Simulation output:** [sim_46w_oos.json](sim_46w_oos.json) (re-run command below)
- **`@mo-money` cross-check:** [mo_money_46w_oos.json](mo_money_46w_oos.json)

---

## 1. Verdict: **`0 / 3` `NO_GO` — Close `BTC 15m` Passive Making**

All three frozen arms lost money at the `0%` maker rebate floor (`40 ms` placement delay, conservative FIFO queue priority, mirror-safe trade deduplication, `reconcile_diff_max = 1.8e-15`). **On the exact same `46` windows, `@mo-money` itself lost `-$1,487.96` (`-6.89%` ROI) and finished red in all `3 / 3` sessions.**

| Arm | Active | Paired (`%`) | Stranded | Merge `$` | Settle `$` | Drag / Merge | Net `$` | ExTop3 | ROI | MaxDD (`Limit`) | `t-stat` | Gates Passed | Verdict |
| --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |
| `fav_maker_75_92` | `29` | `22` (`75.9%`) | `7` | `+$53.39` | `-$96.06` | `179.9%` | **`-$42.67`** | `-$56.05` | `-8.84%` | `$59.74` (`$4.80`) | `-1.08` | `1 / 5` | **`NO_GO`** |
| `mid_swing_30_45` | `44` | `30` (`68.2%`) | `14` | `+$95.43` | `-$121.80` | `127.6%` | **`-$26.37`** | `-$54.37` | `-4.21%` | `$61.17` (`$4.70`) | `-0.67` | `1 / 5` | **`NO_GO`** |
| `cheap_buy_05_24` | `45` | `19` (`42.2%`, `+2` partial) | `24` | `+$74.85` | `-$119.80` | `160.1%` | **`-$44.95`** | `-$78.20` | `-10.35%` | `$55.95` (`$4.70`) | `-1.39` | `1 / 5` | **`NO_GO`** |
| *Ref: `@mo-money`* | *`42`* | *`10` `bal<1`* | *`9` `1-leg`* | *—* | *—* | *—* | ***`-$1,487.96`*** | *`-$2,555.64`* | *`-6.89%`* | *`$1,879.71`* | *`-0.95`* | *—* | *loss* |

Every simulated arm passed only `active_windows >= 20` and failed `net_gt_0`, `ex_top3_gt_0`, `t_ge_1_5`, and `max_dd_le_25pct_peak`. Notably, `cheap_buy_05_24` — which showed `+$3.60` in the `4`-epoch DEV smoke test — finished with the **worst ROI (`-10.35%`) and worst `t-stat` (`-1.39`)** out of sample.

---

## 2. Per-Session Breakdown (`EU` / `US Open` / `US Close`)

| Session (`UTC`, Windows) | `fav_maker_75_92` Net | `mid_swing_30_45` Net | `cheap_buy_05_24` Net | `@mo-money` Net (ROI) |
| --- | ---: | ---: | ---: | ---: |
| `EU` (`08:15–12:30Z`, `16w`) | `+$2.07` (`6/7` paired) | `-$35.95` (`9/16` paired) | `-$37.80` (`5/16` paired) | `-$306.24` (`-5.65%`) |
| `US Open/Mid` (`12:45–17:45Z`, `15w`) | `-$16.54` (`8/11` paired) | `-$11.22` (`9/13` paired) | `-$11.35` (`7/15` paired) | `-$72.17` (`-1.43%`) |
| `US Close` (`18:00–22:15Z`, `15w`) | `-$28.20` (`8/11` paired) | `+$20.80` (`12/15` paired) | `+$4.20` (`7/14` paired) | `-$1,109.55` (`-9.95%`) |
| **Total (`46w`)** | **`-$42.67`** | **`-$26.37`** | **`-$44.95`** | **`-$1,487.96` (`-6.89%`)** |

`@mo-money` closed-position buckets across its `42` active windows (`4` inactive: `1798542000`, `1798544700`, `1798578000`, `1798579800`):
- `2-leg balanced (sum < $1.00)`: `n = 10`, **`+$432.27`**
- `2-leg imbalanced`: `n = 12`, **`+$721.59`**
- `2-leg balanced (sum >= $1.00)`: `n = 11`, **`-$2,065.49`**
- `1-leg stranded`: `n = 9`, **`-$576.33`**

---

## 3. Structural Lesson & Decision

1. **Same failure mode everywhere (`BTC 5m` AND `BTC 15m`):** Passive buy-side makers earn steady pair-merge gains (`+$53` to `+$95` across `46w`), **but adverse-selection stranding destroys `128%–180%` of those gains** at every price band (`< $0.25`, `$0.30–$0.45`, and `$0.75–$0.92`).
   - `fav_maker_75_92` paired `75.9%` of entries (`22/29`), yet `7` stranded `~$0.75` favourites cost `-$96.06` (`worst = -$15.40`, `best = +$4.80`).
   - `mid_swing_30_45` paired `68.2%` (`30/44`), yet `14` stranded legs cost `-$121.80` (`worst = -$9.00`).
   - `cheap_buy_05_24` paired `42.2%` fully (`19/45`, plus `2` partial pairs), leaving `24` stranded legs for `-$119.80` (`worst = -$4.80`).
2. **Decision per [PREREG.md](PREREG.md) §3:** Close `BTC 15m` passive making as **`NO_GO`**. Do **not** invest engineering time porting `lifecycle.rs` to `900s` for these arms.
3. **Note on `46w` scope:** This tests `3` simple single-clip arms across `1` full UTC day (`14h`). While `@mo-money`'s matching `-$1,487.96` (`-6.89%`) loss strengthens the conclusion, note that `mid_swing_30_45` lost least (`-4.21%`) and stayed positive in `US Close` (`+$20.80`) on higher pairing (`12/15`). Reopening `BTC 15m` should require a **genuinely new hypothesis** (not retuning these three bands on this burned `46w` pool).

---

## 4. Quarantined Windows & Reproduction

- Quarantined by `data_clean_gate.py`: `btc-updown-15m-1798551900` and `btc-updown-15m-1798570800` (both `health:Disconnected,StaleTimeout`).
- Reproduce exact simulation:
  ```powershell
  python docs/research/2026-12-29-btc-15m-ws-observation/sim_15m_fifo.py `
    --input data/pristine-15m `
    --out docs/research/2026-12-29-btc-15m-ws-observation/sim_46w_oos.json
  ```
