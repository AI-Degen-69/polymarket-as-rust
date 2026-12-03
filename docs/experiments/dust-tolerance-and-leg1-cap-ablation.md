# Experiment Spec: Dust Tolerance (`|q| < 1sh`) + `$8` Leg-1 Notional Cap Ablation

**Status:** Pre-registered experiment specification (Replay-only; `DEFAULTS.json` unchanged).  
**Baseline:** `cand_b_admit_cancel` (`--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel`).  
**Visual Explainer:** [dust-tolerance-and-leg1-cap-experiment.html](../explanations/dust-tolerance-and-leg1-cap-experiment.html)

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
| `arm_a_dust_1sh` | `--exp-entry-toxic-flat-tol-micro 1000000` | Treating `|q_up - q_dn| < 1.0sh` as flat keeps `cand_b` active after `0.01sh` dust |
| `arm_b_cap_8usd` | `--exp-leg1-max-notional-micro 8000000` | Capping fresh Leg-1 entries (and non-hedge `< 1sh` opposite entries) at `$8.00` cuts tail blowups while keeping `20sh` at `<= $0.40` and leaving real Leg-2 hedges (`>= 1sh`) uncapped |
| `arm_ab_combined` | `--exp-entry-toxic-flat-tol-micro 1000000 --exp-leg1-max-notional-micro 8000000` | Tests additivity vs interaction between both fixes |

---

## 3. Data Firewall & 2-Stage Protocol

1. **Stage 1 — Exploration & Arm Selection (`517w`):**
   - `Nov 28–30` (`276` pristine windows cross-checked against `docs/forward-verdict-512w/windows_paired.csv` so no `Dec 01` UTC boundary window leaks in).
   - `Dev-21` (`21` raw captures, `241` windows via `data_guard.py`).
2. **Stage 2 — Single-Shot Walk-Forward OOS (`236w`):**
   - `Dec 01–02` in `data/pristine/` (`utc_date in {"2026-12-01", "2026-12-02"}`).
   - Run **once** on `arm0_control` vs the single winning Stage-1 arm (`--confirm-single-shot`). Never retune thresholds on `Dec 01–02`.
3. **Sealed Lockbox (Strictly Untouched):**
   - `Dec 03+` in `data/pristine/` and all files in `data/holdout-sealed/`.

---

## 4. Pre-Registered Decision Rule

### Stage 1 Pass Gate (`ADVANCE_TO_OOS` — all 5 required)
1. **Net Improvement (`dNet`):** `dNet >= +$5.00` on `Nov 28–30` **and** `dNet >= $0.00` on `Dev-21`.
2. **Outlier Robustness (`Trim-2`):** `dNet > $0.00` on `Nov 28–30` after removing the top `2` winning windows.
3. **Merge Engine Retention:** `Maker Merge Gain >= 90%` of `arm0_control` (measured from `WindowEndEvent.merge_gain_micro`).
4. **Tail & Stranded Reduction:** `worst_window >= arm0_control.worst_window` (not worse than `-$12.39`), stranded (`>= 5sh`) loss decreases or stays `<= control`, and expiry drag does not worsen.
5. **Execution Hygiene:** `fees_micro == 0`, `MO1s` does not degrade by more than `5 bps`, and `residual_dust_shares` does not rise by more than `+10%`.

### Stage 2 Final Verdict on `Dec 01–02`
- **`GO` (`PROMOTE CANDIDATE`):** `dNet > $0.00` on `Dec 01–02`, `Merge Gain >= 90%`, `t-stat` (`mean / sd`) improves, and `worst_window >= control.worst_window`.
- **`NO_GO` (`REJECT`):** `dNet < $0.00` on `Dec 01–02`, or `Merge Gain < 90%`, or `worst_window` degrades.
- **`HOLD` (`UNDETERMINED`):** `dNet >= $0.00` with `sd` reduced by `>= 10%` and `Merge Gain >= 90%`, but small dollar delta — accumulate more pristine days before touching Holdout.

---

## 5. PowerShell Commands

```powershell
# Stage 1 dry-run (verifies binary, 276 Nov 28-30 windows, 21 Dev captures, 0 Dec 01+ leaks)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage1-all --dry-run

# Stage 1 full run (with live progress output)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage1-all

# Stage 2 single-shot OOS (ONLY if a Stage-1 arm passes all 5 gates)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage2-dec01-02 --arm <winning_arm> --confirm-single-shot
```
