# Experiment Spec: Dust Tolerance (`|q| < 1sh`) + `$8` Leg-1 Notional Cap Ablation

**Status:** Completed — protocol stage 1 `NO_GO` (`0/3` arms passed all 5 gates; protocol stage 2 OOS & Holdout untouched; `DEFAULTS.json` unchanged).  
**Baseline:** `cand_b_admit_cancel` (`--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel`) — the control arm.  
**Visual Explainer:** [dust-tolerance-and-leg1-cap-experiment.html](../../explanations/dust-tolerance-and-leg1-cap-experiment.html)  
**Visual Results Report:** [dust-tolerance-and-leg1-cap-results.html](../../explanations/dust-tolerance-and-leg1-cap-results.html)  
**Identity:** `arm0_control` = `cand_b_admit_cancel` = `Config #6/9` @ `$0.65`, the control arm of every family in this directory. `arm_b_cap_8usd` returns as the `$8` arm of [leg1-constant-notional-sizing-prereg.md](leg1-constant-notional-sizing-prereg.md).

---

## 1. Forensic Problem Summary (`Nov 28–30`, `276` Verified Windows)

- `cand_b_admit_cancel` earned `+$11.68` net (`+$84.12` profitable fills, `-$36.13` non-stranded losses, `-$36.31` across `7` stranded `>= 5sh` windows).
- **`4/7` stranded windows (`-$26.56 / -$36.31`, `73.1%`) had early `0.01sh` dust fills:**
  - `btc-updown-5m-1796060700` (`-$12.39`): `Down 0.01sh @ $0.38` → `Up 20.00sh @ $0.62` (`156` non-flat ticks with `spread >= 3c & flow > 0`).
  - `btc-updown-5m-1796080200` (`-$6.88`): `Down 0.01sh @ $0.51` → `Down 19.00sh @ $0.48` (`73` non-flat wide-spread toxic ticks).
  - `btc-updown-5m-1796077200` (`-$4.14`): `Down 0.01sh` × 3 → `Up 15.00sh @ $0.40` (`49` non-flat wide-spread toxic ticks).
  - `btc-updown-5m-1796010900` (`-$3.15`): `Up 0.01sh` × 2 → `Up 19.00sh @ $0.21` (`15` non-flat wide-spread toxic ticks).
- **Leg-1 risk asymmetry (`20sh` fixed):** `v_max = $15` never binds on `20sh` below `$0.75`, so dollar risk ranges `3.25×` from `$4.00` (`@ $0.20`) to `$13.00` (`@ $0.65`).
- **Critical caveat:** At the exact millisecond of fatal order submit, all `7/7` stranded windows had `spread <= 2c`, so causal L2 replay is required to test whether keeping `cand_b` active during earlier `spread >= 3c` ticks rescues or shifts fills.

---

## 2. Controlled 4-Arm Design

All arms run via `poly-as lifecycle --source replay` with `POLY_*` and engine override env vars stripped:

| Arm | Extra CLI Flags (on top of `--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel`) | Hypothesis Tested |
| :--- | :--- | :--- |
| `arm0_control` | *(none)* | Frozen `cand_b_admit_cancel` baseline |
| `arm_a_dust_1sh` | `--exp-entry-toxic-flat-tol-micro 1000000` | Treating `\|q_up - q_dn\| < 1.0sh` as flat keeps `cand_b` active after `0.01sh` dust |
| `arm_b_cap_8usd` | `--exp-leg1-max-notional-micro 8000000` | Capping fresh Leg-1 entries (and non-hedge `< 1sh` opposite entries) at `$8.00` cuts tail blowups while keeping `20sh` at `<= $0.40` and leaving real Leg-2 hedges (`>= 1sh`) uncapped |
| `arm_ab_combined` | `--exp-entry-toxic-flat-tol-micro 1000000 --exp-leg1-max-notional-micro 8000000` | Tests additivity vs interaction between both fixes |

---

## 3. Data Firewall & 2-Stage Protocol

1. **Protocol stage 1 — Exploration & Arm Selection (`517w`):**
   - `Nov 28–30` (`276` pristine windows cross-checked against `docs/forward-testing/verdict-512w/windows_paired.csv` so no `Dec 01` UTC boundary window leaks in).
   - `Dev-21` (`21` raw captures, `241` windows via `data_guard.py`).
2. **Protocol stage 2 — Single-Shot Walk-Forward OOS (`236w`):**
   - `Dec 01–02` in `data/pristine/` (`utc_date in {"2026-12-01", "2026-12-02"}`).
   - Run **once** on `arm0_control` vs the single winning stage-1 arm (`--confirm-single-shot`). Never retune thresholds on `Dec 01–02`.
3. **Sealed Lockbox (Strictly Untouched):**
   - `Dec 03+` in `data/pristine/` and all files in `data/holdout-sealed/`.

---

## 4. Pre-Registered Decision Rule

### Protocol stage 1 pass gate (`ADVANCE_TO_OOS` — all 5 required)
1. **Net Improvement (`dNet`):** `dNet >= +$5.00` on `Nov 28–30` **and** `dNet >= $0.00` on `Dev-21`.
2. **Outlier Robustness (`Trim-2`):** `dNet > $0.00` on `Nov 28–30` after removing the top `2` winning windows.
3. **Merge Engine Retention:** `Maker Merge Gain >= 90%` of `arm0_control` (measured from `WindowEndEvent.merge_gain_micro`).
4. **Tail & Stranded Reduction:** `worst_window >= arm0_control.worst_window` (not worse than `-$12.39`), stranded (`>= 5sh`) loss decreases or stays `<= control`, and expiry drag does not worsen.
5. **Execution Hygiene:** `fees_micro == 0`, `MO1s` does not degrade by more than `5 bps`, and `residual_dust_shares` does not rise by more than `+10%`.

### Protocol stage 2 final verdict on `Dec 01–02`
- **`GO` (`PROMOTE CANDIDATE`):** `dNet > $0.00` on `Dec 01–02`, `Merge Gain >= 90%`, `t-stat` (`mean / sd`) improves, and `worst_window >= control.worst_window`.
- **`NO_GO` (`REJECT`):** `dNet < $0.00` on `Dec 01–02`, or `Merge Gain < 90%`, or `worst_window` degrades.
- **`HOLD` (`UNDETERMINED`):** `dNet >= $0.00` with `sd` reduced by `>= 10%` and `Merge Gain >= 90%`, but small dollar delta — accumulate more pristine days before touching Holdout.

---

## 5. PowerShell Commands

```powershell
# Protocol stage 1 dry-run (verifies binary, 276 Nov 28-30 windows, 21 Dev captures, 0 Dec 01+ leaks)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage1-all --dry-run

# Protocol stage 1 full run (with live progress output)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage1-all

# Protocol stage 2 single-shot OOS (ONLY if a stage-1 arm passes all 5 gates)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage2-dec01-02 --arm <winning_arm> --confirm-single-shot
```

---

## 6. Protocol stage 1 results (`Nov 28–30` 276w + `Dev-21` 241w)

**Run ID:** `20261203_175958Z_stage1-all` (`target/release/poly-as.exe`, 8 workers, `DEFAULTS.json` unchanged).  
**Accounting Audit Note:** Pristine 1-window captures slice ~100 ms before `expiry_ts_ms`, so `256/276` Nov windows emitted `complete=false`. `scripts/run_dust_and_cap_ablation.py` was fixed to compute exact conservation-of-cash terminal settlement (`total_pairs_merged_micro + winning_payout + sell_proceeds - buy_cost - fees`) for incomplete windows, restoring `267/276` (`96.7%`) parity with `docs/forward-testing/verdict-512w/windows_paired.csv` within `$0.005` (`worst_window = -$12.3938` exact).

| Arm | Nov Net | `dNet` Nov | `t-stat` | Merge Gain | Stranded Loss (`>=5sh`) | Worst Win | `dNet` Dev-21 | Protocol stage 1 decision |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `arm0_control` | `+$15.06` | `$0.00` | `0.64` | `$59.01` (`100.0%`) | `-$30.61` (`6w`) | `-$12.39` | `$0.00` | — |
| `arm_a_dust_1sh` | `-$0.46` | `-$15.52` | `-0.02` | `$44.77` (`75.9%`) | `-$30.61` (`6w`) | `-$12.39` | `+$3.74` | `NO_GO` |
| `arm_b_cap_8usd` | `+$18.65` | `+$3.59` | `0.93` | `$53.82` (`91.2%`) | `-$24.21` (`6w`) | `-$7.43` | `-$8.65` | `NO_GO` |
| `arm_ab_combined` | `+$5.73` | `-$9.33` | `0.29` | `$44.00` (`74.6%`) | `-$24.21` (`6w`) | `-$7.43` | `-$5.36` | `NO_GO` |

### Key Conclusions & Firewall Status
- **Dust Tolerance (`< 1sh`) failed decisively:** Rescued `0/6` stranded windows (fatal fills occurred at narrow spreads `<= 2c`) while cutting Nov Merge Gain to `75.9%` (`-$15.52` dNet, `Trim-2 = -$16.05`).
- **`$8.00` Leg-1 Cap cut tail risk cleanly on `Nov 28–30`, but failed stage-1 gate 1 & `Dev-21`:** Reduced worst window by `40%` (`-$12.39 -> -$7.43`), cut stranded loss by `+$6.40` (`-$30.61 -> -$24.21`), and kept `91.2%` Merge Gain, but missed stage-1 gate 1 (`+$3.59 < +$5.00` on Nov; `-$8.65` on `Dev-21` where `> $0.40` entries were profitable) and stage-1 gate 2 (`Trim-2 = -$3.04`).
- **Protocol stage 2 & holdout preserved:** Because `0/3` arms passed all 5 stage-1 gates, protocol stage 2 (`Dec 01–02`, `225w`) was **not** executed; `Dec 01–02`, `Dec 03+`, and `data/holdout-sealed/` remain untouched.
