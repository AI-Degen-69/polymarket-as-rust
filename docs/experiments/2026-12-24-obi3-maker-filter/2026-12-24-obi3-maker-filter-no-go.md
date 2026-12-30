# OBI3 Maker Pull/Skew Filter — `NO_GO` (2026-12-24)

**Status:** `NO_GO` for both OBI3 maker-pull (`admit-cancel`) and OBI3 bid-skew (`skew`). Experimental code was never committed to `main`; the uncommitted diff and the temporary branch `exp/obi3-maker-filter` were deleted on 2026-12-24. `main` (`4a004e9`), `DEFAULTS.json`, and `target/release/poly-as.exe` are unchanged.  
**Scope:** Rust replay (`poly-as.exe`) of OBI3 top-3 L2 order-book imbalance as a passive maker entry filter on post-NEX BTC `5m` data: `1,272` windows (`432w` DEV + `840w` cold OOS), `20 ms` wire delay, `100 ms` NEX taker delay, `conservative` FIFO queue decay, `0%` rebate, `0` errors, `reconcile_diff = $0.000000` everywhere.  
**Candidates tested:** `g0p25_l2e40` (primary) and `46-b` (`gamma = 0.12`, control on DEV).

## 1. Arms and Pinned Inputs

The experimental binary was built from the uncommitted `exp/obi3-maker-filter` working diff on `4a004e9` in `temp/target-obi3-exp`; that directory was deleted during cleanup and its binary hash was not recorded. The evaluator script and `blowup_1797768300.jsonl` live outside git in the agent scratch directory.

- **Base flags:** `g0p25_l2e40` (`gamma 0.25`, `max-entry-price 0.60`, `min-spread-ticks 1`, `max-cross-tick-loss-micro 80000`, `max-combined-bid-micro 980000`, `entry-cutoff-secs 120`, toxic spread `20000`, flow window `5000 ms`, Leg-2 profit-cross mode `on-crosses-book` min edge `40000`, `kelly-slice-alpha 0.2`) and `46-b` (`gamma 0.12`, `max-entry-price 0.65`, rest identical). Base arms match [2026-12-24-post-nex-1272w-g0p25-l2e40.md](../2026-12-24-post-nex-1272w/2026-12-24-post-nex-1272w-g0p25-l2e40.md).
- **Arms:** `base` (`--exp-entry-toxic-mode admit`), `pull_60_ac` (`admit-cancel`, `--exp-entry-toxic-obi3-bps 6000`), `pull_70_ac` (`7000`), `pull_80_ac` (`8000`), `pull_60_admit` (`admit`, `6000`, DEV only), `skew_1t_60` (`--exp-obi3-skew-ticks 1`, threshold `6000`), `skew_2t_60` (`2` ticks, `6000`), `skew_1t_70` (`1` tick, `7000`).
- **Pinned DEV JSON (`g0p25_l2e40`):** [2026-12-24-obi3-dev-g0p25.json](2026-12-24-obi3-dev-g0p25.json) SHA-256 `A5560161D921775AD359B20F6FFDDD5BCA8F1253244DEFACB2E7A81915CAA03C`.
- **Pinned OOS JSON (`g0p25_l2e40`):** [2026-12-24-obi3-oos-g0p25.json](2026-12-24-obi3-oos-g0p25.json) SHA-256 `35886F33FD93B95C09CCDB0F7A69078390639057F819A761FC41B04B5C54FCDA`.
- **Pinned DEV JSON (`46-b`):** [2026-12-24-obi3-dev-46b.json](2026-12-24-obi3-dev-46b.json) SHA-256 `FC60B34D3F7EF5C94C6FEB10B1266E5E50B914EC06FA685D3EFE009EE531AD43`. All three JSONs were copied byte-for-byte from the scratch run outputs.
- **Blowup trace:** `blowup_1797768300.jsonl` (outside git) SHA-256 `045B375F5B8B9F25302CB1DE51582856018F49470BD7ECD7251DD3A27BC29A4E`.

## 2. Results — `g0p25_l2e40`

| Arm | Split | Net (`$`) | `t-stat` | `MaxDD` | `Worst` | Fills | `ROI%` | `PCross` | `Settle` | `M1 / M5 (bps)` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base` | DEV `432w` | `+$11.26` | `+1.31` | `$5.43` | `-$5.37` | `38` | `+3.87%` | `+$22.36` | `-$7.02` | `-83 / -149` |
| `pull_60_ac` | DEV `432w` | `+$2.81` | `+0.90` | `$0.30` | `-$0.30` | `6` | `+6.73%` | `+$3.60` | `-$0.01` | `-142 / -775` |
| `skew_1t_60` | DEV `432w` | `+$3.72` | `+1.17` | `$0.30` | `-$0.30` | `13` | `+6.68%` | `+$4.65` | `+$0.04` | `-88 / -404` |
| `skew_2t_60` | DEV `432w` | `+$2.81` | `+0.90` | `$0.30` | `-$0.30` | `6` | `+6.73%` | `+$3.60` | `-$0.01` | `-142 / -775` |
| **`skew_1t_70`** | **DEV `432w`** | **`+$3.82`** | **`+1.20`** | **`$0.30`** | **`-$0.30`** | **`13`** | **`+6.87%`** | **`+$4.75`** | **`+$0.04`** | **`-88 / -404`** |
| `base` | Cold OOS `840w` | `+$4.28` | `+0.14` | `$20.81` | `-$19.78` | `175` | `+0.57%` | `+$47.67` | `-$40.98` | `-93 / -47` |
| `pull_60_ac` | Cold OOS `840w` | `-$6.57` | `-0.32` | `$20.81` | `-$19.78` | `41` | `-4.07%` | `+$9.76` | `-$14.94` | `-201 / -211` |
| `skew_1t_70` | Cold OOS `840w` | `+$7.36` | `+0.34` | `$20.81` | `-$19.78` | `89` | `+2.29%` | `+$24.09` | `-$14.71` | `-135 / -131` |
| `base` | **Total `1,272w`** | **`+$15.55`** | **`+0.49`** | **`$20.81`** | **`-$19.78`** | **`213`** | **`+1.49%`** | **`+$70.03`** | **`-$48.00`** | — |
| `pull_60_ac` | **Total `1,272w`** | **`-$3.76`** | **`-0.18`** | **`$20.81`** | **`-$19.78`** | **`47`** | **`-1.85%`** | **`+$13.36`** | **`-$14.95`** | — |
| `skew_1t_70` | **Total `1,272w`** | **`+$11.18`** | **`+0.51`** | **`$20.81`** | **`-$19.78`** | **`102`** | **`+2.97%`** | **`+$28.84`** | **`-$14.67`** | — |

Paired delta vs `base` over `1,272w`:

- `pull_60_ac`: `-$19.31` (`paired_t = -0.80`; improved `28` windows, hurt `60`).
- `skew_1t_70`: `-$4.37` (`paired_t = -0.19`; improved `43` windows, hurt `43`). OOS only: `+$3.08` (`paired_t = +0.14`, noise).

Exploratory DEV arms without retained JSON (`run_obi3_replay.py` log only): `pull_70_ac` `+$3.05` (`t=+0.97`, `7` fills, `ROI +6.57%`, `M1/M5 -64/-593`), `pull_80_ac` `+$3.05` (`9` fills, `M1/M5 -61/-694`), `pull_60_admit` `+$4.52` (`t=+0.29`, `76` fills, `ROI +0.91%`, `DD $10.08`, `Settle -$22.19`, `M1/M5 -64/-103`). Both pull thresholds converge to the same reduced fill set as `pull_60_ac`.

## 3. Results — `46-b` (DEV `432w`, `gamma = 0.12`)

| Arm | Net (`$`) | `t-stat` | `MaxDD` | `Worst` | Fills | `ROI%` | `M1 / M5 (bps)` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base` | `-$64.67` | `-0.76` | `$95.14` | `-$19.80` | `230` | `-5.36%` | `-63 / -111` |
| `pull_60_ac` | `-$35.17` | `-0.71` | `$41.71` | `-$19.80` | `75` | `-7.82%` | `-85 / -121` |
| `skew_1t_60` | `-$45.38` | `-0.75` | `$79.85` | `-$19.80` | `114` | `-7.76%` | `-55 / -64` |
| `skew_1t_70` | `-$30.90` | `-0.51` | `$76.13` | `-$19.80` | `122` | `-5.12%` | `-75 / -72` |

No arm rescues `46-b`. `pull_60_ac` worsens both `ROI` (`-7.82%`) and markout.

## 4. Findings

1. **Why `pull_60_ac` fails:** A passive bid fills mostly when sellers clear the bid, so `obi3 < -0.6` occurs on both profitable and losing fills. Pulling on `obi3` removed `78%` of fills (`47` vs `213`) and most `PCross` profit (`+$13.36` vs `+$70.03`), and worsened markout to `-201 / -211 bps`.
2. **Why `skew_1t_70` is better than pull but still `NO_GO`:** A `-1¢` skew at `obi3 < -0.7` cut `Settle` losses by `69%` (`-$14.67` vs `-$48.00`) and doubled `ROI` (`+2.97%` vs `+1.49%`). It also cut `PCross` profit by `59%` (`+$28.84` vs `+$70.03`), lost `-$4.37` against `base`, and did not reduce `MaxDD` (`$20.81`, worst `-$19.78`).
3. **Blowup root cause is not entry selection:** In window `1797768300` (`Dec 20 H2`), the fill was `46sh` `Down @ $0.43` (`net = -$19.78`, `settlement_pnl = -$19.78`). The summary shows `markout_1s_bps = 0.0` and `markout_5s_bps = +200.0` (`2` samples each). The position lost because `max_cross_tick_loss = $0.08` blocked the flatten path: `flatten_unavailable_ticks = 150`, `flatten_attempts = 0`, `flattens_executed = 0`. No `250 ms` entry filter can prevent a loss that occurs three minutes after a normal fill.

## 5. Decision and Next Step

`NO_GO` for OBI3 maker pull and skew. Delete the experimental code and branch; do not merge `--exp-entry-toxic-obi3-bps`, `--exp-obi3-skew-ticks`, or `--exp-obi3-skew-threshold-bps` into `main`.

Next hypothesis: stuck-inventory management and the `flatten` loss cap on `g0p25_l2e40` (`max_cross_tick_loss`). Test in DEV whether smaller `kelly-slice` sizing or a relaxed flatten cap removes the `-$19.78` tails without hurting `PCross`.

## 6. Open Caveats

- `pull_70_ac`, `pull_80_ac`, and `pull_60_admit` DEV results exist only in the scratch run log (no pinned JSON).
- The experimental binary and evaluator script are not pinned in git; base-parity checks against the `1,272w` report are the cross-check.
- Ledger entry is drafted `pending`; a fresh-context reviewer pass is required before any verdict change.
