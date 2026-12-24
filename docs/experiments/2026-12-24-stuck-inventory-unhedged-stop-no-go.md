# Stuck Inventory & Unhedged Stop-Loss — `NO_GO` Closeout (2026-12-24)

**Status:** `NO_GO` — closed. Experimental worktree `.worktrees/exp-unhedged-stop` and branch `exp/unhedged-stop-loss` deleted; `main` and `DEFAULTS.json` unchanged.

## 1. Hypothesis

Stuck-inventory blowups on `g0p25_l2e40` (such as `-$19.78` on `46sh Down @ $0.43` when `Up` never offered within `MaxCrossTickLoss=$0.08`) might be mitigated by:
1. **Exp 1 (sizing / cross-cap / trigger):** smaller slice (`slice_010`), Leg-1 caps (`leg1_cap_10`, `leg1_cap_08`), disabling `MaxCrossTickLoss` (`xtick_off`), or lowering tier-1 trigger (`t1trig_65`).
2. **Exp 2 (unhedged stop-loss / max-hold flatten):** forced flatten when unhedged mark-to-market loss exceeds a cent threshold (`sl_12c`, `sl_15c`, `sl_18c`, `sl_22c`), unhedged hold time exceeds a limit (`hold_60s`, `hold_90s`), or both (`sl15_h60`, `sl18_h60`).

## 2. Setup & Pinned Artifacts

- **Base:** `g0p25_l2e40` (`20 ms` wire, `100 ms` NEX taker, `conservative` FIFO, `0%` rebate).
- **DEV pool (`432w`):** `Dec 19` + `Dec 20 H1` post-NEX BTC `5m`.
- **Cold OOS pool (`840w`):** `Dec 18` + `Dec 20 H2` + `Dec 21` + `Dec 22` + `24w` native `Dec 23`.
- **Pinned JSONs:**
  - [2026-12-24-inv-exp1-dev-432w.json](2026-12-24-inv-exp1-dev-432w.json) (`SHA-256: 1A093F5E3875523A3B14AF3EB5F56C33075E67380FE1137141AB5AD7750BC531`)
  - [2026-12-24-inv-exp2-dev-432w.json](2026-12-24-inv-exp2-dev-432w.json) (`SHA-256: B9B9578A6124381B1D1AD7F3857FE7832020B51F123D7A7CD67D2A1CB44B7EAD`)
  - [2026-12-24-inv-oos-840w.json](2026-12-24-inv-oos-840w.json) (`SHA-256: D17B4EA074FD6460D2ED9CE360720030CE5AB41804B709E518F3AF4D2191BECD`)
- All runs had `errs = 0` and `max_rec_diff = 0.0`.

## 3. Results

### 3.1 DEV (`432w`)

| Arm | Net | t-stat | MaxDD | Worst | ROI% | Fills | FlExec | Stranded sh |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| `base` | `+$11.28` | `+1.31` | `$5.43` | `-$5.37` | `+3.88%` | `38` | `0` | `13.95` |
| `slice_010` | `-$0.16` | `-0.02` | `$5.75` | `-$5.37` | `-0.11%` | `33` | `0` | `13.95` |
| `leg1_cap_10` | `+$0.15` | `+0.02` | `$5.43` | `-$5.37` | `+0.13%` | `29` | `0` | `8.95` |
| `leg1_cap_08` | `-$0.92` | `-0.15` | `$5.43` | `-$5.37` | `-0.85%` | `29` | `0` | `8.95` |
| `xtick_off` / `t1trig_65` | `+$11.68` | `+1.37` | `$5.48` | `-$5.37` | `+3.96%` | `40` | `0` | `8.95` |
| `sl_15c` / `sl15_h60` | `+$15.05` | `+2.21` | `$2.56` | `-$1.45` | `+5.00%` | `38` | `3` | `0.00` |
| `sl_18c` | `+$15.09` | `+2.17` | `$2.22` | `-$2.16` | `+5.02%` | `38` | `2` | `0.00` |
| `hold_60s` | `+$13.29` | `+1.73` | `$3.89` | `-$3.83` | `+4.39%` | `38` | `2` | `0.00` |

### 3.2 Cold OOS (`840w`)

| Arm | Net | t-stat | MaxDD | Worst | ROI% | Maker | Flat | Settle |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| `base` | `+$4.28` | `+0.14` | `$20.81` | `-$19.78` | `+0.57%` | `+$4.77` | `$0.00` | `-$40.98` |
| `xtick_off` | `-$5.35` | `-0.18` | `$24.96` | `-$19.78` | `-0.64%` | `-$21.66` | `$0.00` | `-$25.35` |
| `sl_18c` | `-$4.67` | `-0.20` | `$26.27` | `-$12.06` | `-0.54%` | `+$3.24` | `-$48.61` | `+$5.09` |
| `hold_60s` | `-$4.10` | `-0.15` | `$24.76` | `-$19.34` | `-0.47%` | `+$4.99` | `-$50.02` | `+$5.09` |
| `sl18_h60` | `-$5.87` | `-0.24` | `$27.18` | `-$12.06` | `-0.67%` | `+$3.24` | `-$49.46` | `+$5.09` |

## 4. Conclusion

`NO_GO`. DEV gains (`+$15.09` on `sl_18c`) did not generalize to cold OOS: every OOS arm lost money (`-$4.10` to `-$5.87` vs `+$4.28` `base`) and increased `MaxDD` (`$24.76–$27.18` vs `$20.81`). Forced flattening realized `-$48.61` to `-$50.02` in flatten losses, and disabling `MaxCrossTickLoss` (`xtick_off`) bled `-$21.66` in maker losses. Do not reopen unhedged stop-loss, max-hold flatten, or `xtick_off` on `g0p25_l2e40`.
