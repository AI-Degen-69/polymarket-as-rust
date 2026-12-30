# Pre-Registration: Constant-Notional Leg-1 Sizing (`$10` vs `$12` Cap)

**Status:** Completed — protocol stage 1 `NO_GO` (`0/2` arms passed all 5 gates; closed via verified local sweep `20261203_192735Z_leg1-cap-sweep`). Protocol stage 2 (`Dec 01–02`) was **not** executed. `DEFAULTS.json` is unchanged.
**Lineage:** Successor family to [dust-tolerance-and-leg1-cap-ablation.md](dust-tolerance-and-leg1-cap-ablation.md) (PR #139, merge commit `65c47f3`).
**Flag under test:** `--exp-leg1-max-notional-micro` (replay-only, added by PR #139).
**Baseline:** `cand_b_admit_cancel` (`--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel`) — the control arm.  
**Identity:** `cap_10usd` = `arm_a_cap_10usd` and `cap_12usd` = `arm_b_cap_12usd`. The control arm is `arm0_control` = `cand_b_admit_cancel` = `Config #6/9` @ `$0.65`.

> **Labels:** **[Verified Fact]** checked against repository code or a recorded run. **[Hypothesis]** a claim this experiment tests. **[Recommendation]** a pre-registered instruction.

---

## 1. Assumptions (check these before the run)

1. **The cap is a notional ceiling, not constant share size.** It bounds cumulative unhedged Leg-1 dollars. It never increases size. At `$0.20` the `20sh` base size still binds at `$4.00`.
2. **`$10` and `$12` are the pre-registered arm range.** The range comes from the `$8` arm in the parent experiment, which reached `91.2%` merge retention but missed stage-1 gate 1 and Dev-21.
3. **Two arms, one protocol-stage-1 run, one protocol-stage-2 run.** The arm-selection rule in §6 picks a single arm. No arm is added after results are visible.
4. **Window counts are fixed.** `276` Nov replay windows (`277` pristine), `241` Dev-21 windows, `225` Dec 01–02 replay windows (`236` pristine).

If any assumption is wrong, stop and amend this file before the run. A protocol edit after a run is not a pre-registration.

---

## 2. Problem Statement

**[Verified Fact]** The parent Stage-1 run (`20261203_175958Z_stage1-all`) tested dust tolerance and a `$8` cap. All three arms returned `NO_GO` (`0/3` passed all five gates).

**[Verified Fact]** The `$8` arm split its result:

- Tail improved. Worst window moved `-$12.39 -> -$7.43`. Stranded loss improved `-$30.61 -> -$24.21`.
- Net missed stage-1 gate 1. `dNet = +$3.59` against the `+$5.00` floor. Trim-2 was `-$3.04`.
- Dev-21 missed. `dNet = -$8.65`. Entries above `$0.40` were profitable there.

**[Verified Fact]** Fixed `20sh` Leg-1 dollar risk spans `3.25x`: `$4.00` at `$0.20`, `$13.00` at `$0.65`. `v_max = $15` never binds.

**[Hypothesis]** `$8` sits too far inside the price distribution. It cuts profitable `$0.40–$0.50` entries. A `$10–$12` ceiling cuts only entries above `$0.50–$0.60`, where the single worst window (`20sh @ $0.62 = $12.40`) occurred.

---

## 3. Cap Mechanics (from `cap_order_size_for_leg`)

**[Verified Fact]** Source: [lifecycle_cmd.rs](../../../crates/cli/src/lifecycle_cmd.rs), `cap_order_size_for_leg`.

- The cap subtracts the leg's existing cost basis, then floors to whole shares: `floor((cap_micro - cost_basis_leg_micro) / price_micro)`.
- The cap applies only when `filled_opp - filled_leg < 1sh`. Real Leg-2 hedges of `>= 1sh` stay exempt.
- Final size is the minimum of `requested`, base cap, `v_max` cap, `q_max` cap, entry-guard cap, and the notional cap.
- If the capped size falls below `min_order_size`, the order is not submitted.

| Leg-1 price | Control (`20sh`) | `$10` cap | `$12` cap |
| :--- | ---: | ---: | ---: |
| `$0.20` | `$4.00` | `20sh` `$4.00` | `20sh` `$4.00` |
| `$0.40` | `$8.00` | `20sh` `$8.00` | `20sh` `$8.00` |
| `$0.50` | `$10.00` | `20sh` `$10.00` | `20sh` `$10.00` |
| `$0.60` | `$12.00` | `16sh` `$9.60` | `20sh` `$12.00` |
| `$0.62` | `$12.40` | `16sh` `$9.92` | `19sh` `$11.78` |
| `$0.65` | `$13.00` | `15sh` `$9.75` | `18sh` `$11.70` |

**Risk range after the cap:** control `$4.00–$13.00` (`3.25x`), `$10` arm `$4.00–$10.00` (`2.50x`), `$12` arm `$4.00–$12.00` (`3.00x`).

**[Verified Fact]** Binding thresholds: `$10` binds above `$0.50`, `$12` binds above `$0.60`.

---

## 4. Arms

| Arm | Flags (on top of the three control flags) | Tested claim |
| :--- | :--- | :--- |
| `arm0_control` | *(none)* | Frozen `cand_b_admit_cancel` |
| `arm_a_cap_10usd` | `--exp-leg1-max-notional-micro 10000000` | A `$10` ceiling removes the `$0.62` tail fill and keeps most winning exposure |
| `arm_b_cap_12usd` | `--exp-leg1-max-notional-micro 12000000` | A `$12` ceiling reduces tail risk with near-zero disruption to the baseline |

**[Hypothesis]** Expected ordering: `$10` wins on tail and Trim-2, `$12` wins on total net. If `$12` ties control on every metric, the ceiling is inert at this level and carries no information.

---

## 5. Data Firewall

1. **Protocol stage 1 (`517w` total):**
   - `Nov 28–30` (`276` replay windows, `277` pristine, cross-checked against `docs/forward-testing/verdict-512w/windows_paired.csv`).
   - `Dev-21` (`21` raw captures, `241` windows via `data_guard.py`).
2. **Protocol stage 2 — single shot (`225w`):** `Dec 01–02` in `data/pristine/`.
3. **Sealed:** `Dec 03+` and every file in `data/holdout-sealed/`. Never open, hash, or replay these.

**[Verified Fact]** `load_pristine_targets` intersects the pristine manifest with `used_in_verdict=true` rows. That drops `1` Nov window and `11` Dec 01–02 windows. Protocol stage 2 therefore replays `225` of `236` pristine windows. The parent spec cites both numbers in different sections for this reason.

**[Verified Fact]** Limitation to disclose: the forward verdict read `Dec 01–02` windows in aggregate, as part of `512` usable windows. No per-arm, per-window inspection of that day informed this family. The parent protocol already assigned `Dec 01–02` to protocol stage 2. Deviation is not allowed without a written amendment.

---

## 6. Pre-Registered Decision Rule

### 6.1 Protocol stage 1 gates (all five required, unchanged from the parent experiment)

| Stage-1 gate | Threshold | Source field |
| :--- | :--- | :--- |
| 1. Net improvement | `dNet >= +$5.00` on `Nov 28–30` **and** `dNet >= $0.00` on `Dev-21` | `dnet_nov_micro`, `dnet_dev_micro` |
| 2. Outlier robustness (**primary read**) | `dNet > $0.00` on `Nov 28–30` after removing the top `2` winning windows | `trim2_dnet_nov_micro` |
| 3. Merge engine retention | `Maker Merge Gain >= 90%` of `arm0_control` | `merge_ratio` |
| 4. Tail and stranded reduction | `worst_window >= control.worst_window` (`-$12.3938`), stranded (`>= 5sh`) loss not worse than control, expiry drag not worse | `worst_window_micro`, `stranded_loss_micro`, `expiry_drag_micro` |
| 5. Execution hygiene | `fees_micro == 0` on both sets, `MO1s` no more than `5 bps` worse, `residual_dust` no more than `+10%` | `fees_micro`, `mo1s_bps`, `dust_ratio` |

**Primary read:** Stage-1 gate 2, Trim-2 on `Nov 28–30`. A cap that earns dollars only from two lucky windows fails this family.

### 6.2 Arm selection (pre-registered, applied once)

1. Keep only arms that pass all five gates.
2. Rank by `trim2_dnet_nov_micro`, highest first.
3. If the top two are within `$0.50`, rank by `dnet_nov_micro`, highest first.
4. If still tied, select `arm_b_cap_12usd`. It changes frozen behavior least.
5. If no arm passes, the verdict is `NO_GO`. Protocol stage 2 does not run. The family closes.

### 6.3 Protocol stage 2 verdict (`Dec 01–02`, single shot)

Unchanged from the parent protocol. `evaluate_stage2_verdict` supplies the class:

- **`GO`:** `dNet > $0.00`, `Merge Gain >= 90%`, `t-stat` improves, `worst_window` not worse.
- **`NO_GO`:** `dNet < $0.00`, or `Merge Gain < 90%`, or `worst_window` worse, or fees above zero.
- **`HOLD`:** `dNet >= $0.00` with `sd` reduced by `>= 10%`, `Merge Gain >= 90%`, and a small dollar delta.

**One protocol-stage-2 run total.** A `NO_GO` on the selected arm closes the family. No fallback arm and no re-run on `Dec 01–02`.

### 6.4 Falsifiers

- **Cap family closes** if `$10` shows `dNet <= $0.00` with `merge_ratio >= 0.95`. Then the ceiling buys nothing and costs upside.
- **Tail claim is false** if `worst_window` does not improve under `$10`. The `$0.62` fatal fill is the only predicted rescue.
- **Dev-21 claim is false** if `$10` still fails Dev-21. That would show high-price entries carry positive value outside Nov.

---

## 7. Pre-Run Checklist

1. **Add the two arms to the runner.** `scripts/run_dust_and_cap_ablation.py` maps arms in `ARMS`. Append `arm_a_cap_10usd` and `arm_b_cap_12usd` **and** add a dedicated stage, because `stage1-all` iterates every key in `ARMS` and would re-run the parent arms.
   **Done.** `--stage stage1-notional-cap` runs `arm0_control`, `arm_a_cap_10usd`, `arm_b_cap_12usd`. `STAGE1_ALL_ARMS` keeps the four parent arms, so `stage1-all` behavior is unchanged. Not replayed yet.
2. **Confirm the working tree state.** `experiment_manifest` records `git_dirty=true` while untracked files exist. Record that flag in the result, or commit/move the files first.
3. **Build the release binary.** Use `target/release/poly-as.exe`, the same profile as the parent run.
4. **Dry-run the stage.** Confirm `276` Nov targets, `21` Dev captures, and no `Dec 01+` leak.
5. **Freeze this file.** Commit it before the run. Do not edit thresholds after the first replay.

---

## 8. Commands

The `stage1-notional-cap` stage is wired. The dry-run proves the arm wiring without a replay.

```powershell
# 1. Dry-run: verifies binary, 276 Nov windows, 21 Dev captures, 0 firewall leaks
rtk python scripts/run_dust_and_cap_ablation.py --stage stage1-notional-cap --dry-run

# 2. Protocol stage 1, single run, both cap arms plus control
rtk python scripts/run_dust_and_cap_ablation.py --stage stage1-notional-cap

# 3. Protocol stage 2, single shot, selected arm only (replace the arm per section 6.2)
rtk python scripts/run_dust_and_cap_ablation.py --stage stage2-dec01-02 --arm arm_a_cap_10usd --confirm-single-shot
```

Output: `stage1_summary.json` and `stage2_verdict.json` under `logs/experiments/dust-cap-ablation/<run_id>/`.

---

## 9. Result Record

**[Verified Fact] Provenance disclosure:** The formal `--stage stage1-notional-cap` runner was not re-executed because the local sweep `20261203_192735Z_leg1-cap-sweep` (`logs/experiments/leg1-cap-sweep/20261203_192735Z_leg1-cap-sweep/sweep_summary.json`, `start_utc: 2026-12-03T19:27:36Z`) already evaluated the exact same `$10` (`cap_10usd`) and `$12` (`cap_12usd`) flags on the exact same `Nov 28–30` (`276w`) + `Dev-21` (`241w`) datasets, and zero simulator, pricing, or lifecycle code changed between `1ae1a16` and `1934efd` (`git diff --stat 1ae1a16..1934efd -- crates/` touches only `crates/cli/src/experiment_manifest.rs` from PR #139 commit `b7d6052`).

| Field | Value |
| :--- | :--- |
| Run ID | `20261203_192735Z_leg1-cap-sweep` (prior local sweep; formal `--stage stage1-notional-cap` not re-run) |
| Git commit | `1ae1a16` (`1ae1a16711109f13619127139d5ee40dc24a7f5c`; zero engine diff to `main` `1934efd`) |
| `git_dirty` | `true` (recorded in per-window `manifest.json` due to pre-existing untracked docs/scratch files at sweep time) |
| `arm_a_cap_10usd` gates | `3/5` (`NO_GO` — PASS G3 `109.1%`, G4, G5; FAIL G1 Dev-21 `-$3.74 < $0.00`, FAIL G2 Trim-2 `-$1.32 <= $0.00`) |
| `arm_b_cap_12usd` gates | `3/5` (`NO_GO` — PASS G3 `100.2%`, G4, G5; FAIL G1 Nov `+$0.32 < +$5.00` & Dev-21 `-$2.55 < $0.00`, FAIL G2 Trim-2 `-$1.57 <= $0.00`) |
| Selected arm | None (`0/2` passed all five stage-1 gates) |
| Protocol stage 2 verdict | Not executed (`Dec 01–02`, `Dec 03+`, and `data/holdout-sealed/` remain untouched) |
| Family decision | **`NO_GO` — family closed** (Falsifier #3 in §6.4 triggered) |

### Protocol stage 1 results (`Nov 28–30` 276w + `Dev-21` 241w)

| Arm | Nov Net | `dNet` Nov | `Trim-2` | `t-stat` | Merge Gain | Stranded Loss (`>=5sh`) | Worst Win | Dev-21 Net | `dNet` Dev-21 | Decision |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `arm0_control` | `+$15.06` | `$0.00` | — | `0.64` | `$59.01` (`100.0%`) | `-$30.61` | `-$12.39` | `+$53.58` | `$0.00` | Control arm |
| `cap_10usd` (`arm_a_cap_10usd`) | `+$22.67` | `+$7.61` | `-$1.32` | `0.98` | `$64.39` (`109.1%`) | `-$28.13` | `-$9.91` | `+$49.84` | `-$3.74` | `NO_GO` |
| `cap_12usd` (`arm_b_cap_12usd`) | `+$15.38` | `+$0.32` | `-$1.57` | `0.66` | `$59.12` (`100.2%`) | `-$29.99` | `-$11.77` | `+$51.03` | `-$2.55` | `NO_GO` |

### Key Findings
- **Both caps fail stage-1 gate 1 and stage-1 gate 2:** Both `$10` and `$12` lose money on `Dev-21` (`-$3.74` and `-$2.55`) and turn negative on `Nov 28–30` after removing the top 2 winning windows (`Trim-2 = -$1.32` with `W/L/T = 10/11/255` for `$10`; `Trim-2 = -$1.57` with `W/L/T = 6/5/265` for `$12`).
- **Falsifier #3 (§6.4) confirmed:** `control_leg1_buckets` shows `$0.41–$0.65` Leg-1 entries lost `-$12.06` across `44` Nov windows (`3` stranded), but earned `+$23.51` across `33` `Dev-21` windows (`0` stranded: `+$3.14` in `$0.41–$0.50`, `+$13.95` in `$0.51–$0.60`, `+$6.42` in `$0.61–$0.65`).
- **Firewall preserved:** Protocol stage 2 (`Dec 01–02`), `Dec 03+`, and `data/holdout-sealed/` were not touched.
