# Entry Selection & Adverse Trend Investigation

**Status:** Development / In-Sample Research Report (21 captures / 241 windows)  
**Baseline:** Config #6 (`gamma=0.12`, `max_entry_price=$0.65`, `entry_cutoff_secs=120s`, `tier1_hedge_trigger_price=off`, `QueueDecay=conservative`)  
**Verdict:** **PROVISIONAL CANDIDATE FOR SINGLE-SHOT HOLDOUT VALIDATION (DEV / IS ONLY — NOT PRODUCTION GO)**

---

## Executive Summary

Previous research established three facts about the Maker Pair-Merge engine:

1. Routine Maker pair-merging produces repeatable execution edge (`+$65.2415` on the 21-capture baseline).
2. Terminal settlement losses (`-$33.5607`) and negative merges (`-$20.5644`) erase nearly half of that edge.
3. Post-fill passive reducing-leg cross-tick overrides failed exact causal L2 replay (**NO-GO**, PR #80).

This investigation tested the upstream hypothesis: **can pre-fill market signals at quote admission or resting-quote cancellation prevent persistently unpaired entries without sacrificing profitable mean-reversion fills?**

**What failed:**
- Broad directional velocity, momentum, spot-Polymarket staleness, and book-imbalance filters (`btc_z_10s`, `poly_adv_10s/20s`, `spot_poly_staleness`, `imb5_entry`) either miss the `4` material stranded targets (`T#15`, `T#86`, `T#227`, `T#238`) or block profitable mean-reversion fills at higher cost than savings.
- Broad entry price floors remain rejected (blocking `<$0.35` sacrificed `$31.95` to avoid `$20.85` in episode PnL, `-$11.10` non-causal net delta).
- **Admit-only gating (`cand_a_admit`)** failed excluding Cap #21 (`-$0.9500` ex-Cap #21, `86.99%` merge retention, negative merge loss worsening from `-$20.5644` to `-$23.0541`). Blocking `DeadbandDrift` quote replacements without canceling live quotes leaves stale bids pinned in the book.

**What passed Development causal L2 replay:**
- **Flat-only microstructure toxicity gating in `admit-cancel` mode (`cand_b_admit_cancel`):** when completely flat (`q_up == 0 && q_dn == 0`), skip new quotes and cancel resting quotes if an outcome's top-of-book spread is at least `$0.03` (`30,000` micro-USDC) and trailing `5000ms` signed Polymarket trade flow (`Sell - Buy` shares on that token) exceeds `0`.
- Across all `21` Development captures (`241` windows), `cand_b_admit_cancel` raised Reported Net PnL from `+$33.2864` to **`+$53.3262`** (`+$20.0398`), improved ex-Cap #21 PnL by **`+$11.2398`** and Cap #21 PnL by **`+$8.8000`**, retained **`101.26%`** of baseline Maker Pair-Merge Gain (`+$66.0648`), cut Negative Merge Loss by `14.2%` (`-$20.5644 -> -$17.6533`), cut Settlement Loss by `57.3%` (`-$33.5607 -> -$14.3442`), and reduced `>=5sh` stranded windows from `4` to `1`.
- Four parameter neighbors around `($0.03, 5000ms)` all beat baseline Net PnL (`+$36.7835` to `+$47.2673`), and three inner neighbors (`$0.02/5s`, `$0.03/3s`, `$0.03/10s`) improved both ex-Cap #21 and Cap #21.

**Critical caveats preventing immediate production promotion:**
- All `21` captures are permanently Development / In-Sample data.
- Dust-flip `<5sh` episodes (`89` of `174` episodes, `-$14.7702` total, including `T#227`) remain unaffected because the gate applies only from exact flat inventory.
- Operator single-shot validation on untouched Holdout Capture #22 and newer independent captures is required before changing any production default.

---

## 1. Mandatory Preflight & Fail-Closed Dev Dataset Boundary

Before running any offline script, we audited `scripts/analysis/analyze_merge_edge_feasibility.py` and `scripts/analysis/analyze_mandatory_flatten_root_cause.py`. Both previously relied on sweep stems plus a substring guard (`07-40-00Z`) for Holdout Capture #22, leaving a gap if an unknown capture or `.inprogress` file entered `logs/captures/`.

We implemented a fail-closed validation boundary:
- [dev_captures_manifest.json](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/dev_captures_manifest.json): tracked manifest listing the exact `21` permitted Development capture stems, filenames, byte sizes, and SHA-256 hashes.
- [dev_dataset_guard.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/dev_dataset_guard.py): shared guard rejecting Holdout #22, `.inprogress` stems, unknown stems, unexpected manifest entries, duplicate or extra files, and path traversal or symlinks escaping approved directories before any capture is opened.
- [test_dev_dataset_guard.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/test_dev_dataset_guard.py): `7` unit tests covering unknown stems, Holdout #22, `.inprogress`, unexpected manifest entries, directory escapes, and complete 21-capture validation (`7 passed`).
- Both PR #80 scripts (`analyze_merge_edge_feasibility.py` and `analyze_mandatory_flatten_root_cause.py`) now enforce this guard and reproduce the exact Config #6 baseline with `0` reconciliation errors: `241` windows, `351` fills, `255` merges, `0` flattens, `+$65.2415` merge, `-$33.5607` settle, `+$1.6056` MTM, `+$31.6808` realized, and `+$33.2864` net.

Holdout Capture #22 (`26-11_07-40-00Z_1h15m_15w.jsonl`), active `.inprogress` captures, and newer captures outside the 21-capture manifest were never opened, read, hashed, or replayed.

---

## 2. Baseline Characterization & Exposure-Episode Reconstruction

Using [analyze_entry_selection_signals.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/analysis/analyze_entry_selection_signals.py), we reconstructed all `351` baseline fills (`241` windows) into `174` non-flat **exposure episodes** with exact PnL conservation (`Sum(EpPnL) = +$33.2864`):

- **Fill-to-trade timestamp alignment:** Matching Polymarket `poly_trade` events where `trade.price <= fill.price` and `trade.side == "Sell"` aligned **`351 / 351` fills** at `0ms` difference. Polymarket trade-through fills record the resting limit price in replay logs rather than the aggressor trade price.
- **Two distinct entry regimes:**
  - `fresh_from_flat` (`n = 85`, all at `tau >= 180s`): `Merge = +$64.3513`, `Settle = -$17.9003`, `Unreal = +$1.6056`, **`Total = +$48.0566`**.
  - `dust_flip` (`n = 89`, minimum-size `5sh` reducing orders flipping `<5sh` residual dust across zero): `Merge = +$0.8902`, `Settle = -$15.6604`, **`Total = -$14.7702`**. Among those, `58` occurred late at `tau < 180s` (`Merge = -$0.2811`, `Settle = -$13.1096`, `Total = -$13.3907`), including `T#227` (`-$3.0240` settle) and `M#123` episode 7 (`-$8.0256`).

### Six-Class Episode Taxonomy (`n = 174`, `Sum = +$33.2864`)

| Episode Class | All `n` (W/L) | All Merge$ | All Settle$ | All Unreal$ | All Total$ | Fresh `n` (W/L) | Fresh Total$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| `normally_paired` | 86 (56/23) | +$39.2419 | +$0.0000 | +$0.0000 | +$39.2419 | 36 (28/8) | +$30.5369 |
| `adverse_but_recovered` | 22 (22/0) | +$24.3425 | +$0.0000 | +$0.0000 | +$24.3425 | 16 (16/0) | +$23.0493 |
| `persistently_adverse` | 23 (0/23) | -$13.6478 | +$0.0000 | +$0.0000 | -$13.6478 | 12 (0/12) | -$4.5396 |
| `material_stranded` (`>=5sh`) | 4 (0/4) | -$0.0006 | -$20.8192 | +$0.0000 | -$20.8198 | 3 (0/3) | -$17.7958 |
| `dust_exposure` | 36 (7/29) | +$11.4083 | -$12.7415 | +$0.0000 | -$1.3332 | 15 (6/9) | +$11.3030 |
| `incomplete_censored` | 3 (2/1) | +$3.8972 | +$0.0000 | +$1.6056 | +$5.5028 | 3 (2/1) | +$5.5028 |

Two structural facts shape entry defense design:
1. Unconditional episode loss rate is **`46.0%`** (`80/174` across all episodes, `33/85 = 38.8%` from flat), compared with the `85.0%` conditional loss rate observed after stranding.
2. Order dwell (`fill - submit`) across all episodes had `min=46ms`, `p50=339ms`, `max=5631ms`, with `17` fills during `PendingCancel`. Three of the four `material_stranded` targets (`T#15`, `T#86`, `T#238`) filled in `89–132ms` on the same 10 Hz tick (`submit_ts == cancel_eval_ts`) because cancel wire latency is `40ms`. Blocking must therefore occur **before submit** (`Decision Point A`) or **immediately on cancel** (`Decision Point B`), not only after an initial tick fails to pair.

---

## 3. Signal Separation & Hypothesis Screening

Univariate separation was measured on complete episodes (`n = 171`, `4` material stranded targets, `8` severe losses `<= -$1.50`, `85` profitable episodes, `27` persistently adverse vs `25` adverse-but-recovered). Missing rates were `0.0%` for `entry_spread`, `flow_net_5s`, `flow_net_10s`, `btc_z_10s`, and `imb1`, and at most `5.2%` on `poly_adv_30s`.

| Feature | Decision Point | TargAUC | SevAUC | PersVsRecAUC | Non-Causal Outcome / Reason Rejected |
|---|---:|---:|---:|---:|---|
| `btc_z_30s` | B_Cancel | 0.684 | 0.725 | 0.548 | Weak hit rate on targets, high false positives |
| `btc_z_10s >= 1.5` | A_Submit | 0.656 | 0.619 | 0.536 | Hits `0/4` targets (`+$0.91` dNet across `20` episodes) |
| `poly_adv_10s >= 0.05` | A_Submit | — | — | — | Hits `1/4` targets, `- $6.91` dNet (`-$16.26` ex-Cap #21) |
| `poly_adv_20s >= 0.05` | A_Submit | — | — | — | Hits `3/4` targets but `+$0.24` dNet (`-$11.70` ex-Cap #21) |
| `spot_poly_staleness >= 0.03` | A_Submit | 0.537 | 0.610 | 0.464 | Hits `2/4` targets + `2` controls, `-$12.23` dNet |
| `imb5_entry <= -0.50` | A_Submit | — | — | — | Hits `0/4` targets, `-$11.76` dNet |
| `first_fill_px < 0.35` (ref) | A_Submit | — | — | — | Hits `3/4` targets but `-$11.10` dNet (`sac = +$31.95`) |
| `entry_spread` | B_Cancel | **0.827** | 0.644 | **0.604** | Separates wide-spread toxic targets (`med $0.035 vs $0.010`) |
| `flow_net_5s` | A / B | **0.792 / 0.774** | 0.685 / 0.632 | 0.504 / 0.530 | Captures aggressor selling into passive resting bids |

**Why single-factor directional rules failed:** Mean-reversion controls (`C#29`, `C#33`, `C#66`, `C#81`, `C#176`) often exhibit large BTC moves (`btc10 = +4.21bp`, `-5.79bp`) or Poly jumps (`poly10 = +0.205`) that revert cleanly into profitable merges. In contrast, the three stranded fresh-from-flat targets (`T#15`, `T#86`, `T#238`) shared **two local book/flow conditions**: a wide token spread (`>= $0.03`) paired with positive trailing `5s` net Sell-minus-Buy Polymarket trade volume (`flow_net_5s > 0`, median `+161.4` shares vs `-38.6` shares across non-targets). Because re-quoting and FIFO queue resets make offline blocking non-causal, we built an exact causal L2 implementation to test this rule under full simulation physics.

---

## 4. Causal L2 Replay Implementation & Baseline Parity Gate

We added an **opt-in, replay-only** gate disabled by default (`--exp-entry-toxic-spread-micro`, `--exp-entry-toxic-flow-window-ms`, `--exp-entry-toxic-mode` in [crates/cli/src/main.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/main.rs), [crates/cli/src/lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs), [crates/risk-lifecycle/src/runtime.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/runtime.rs), and [crates/risk-lifecycle/src/station8_hysteresis.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station8_hysteresis.rs)):

- Enforces a hard startup error if enabled under `--source live` or `--source sim-epoch`.
- Evaluates strictly when net shares are flat (`q_up == 0 && q_dn == 0`) so active pair-merging, Tier-1/2/3 risk handling, dust-flip orders, and MandatoryFlatten remain identical once an initial leg fills.
- Tracks causal per-token trailing Polymarket `Sell - Buy` trade volume from raw `LastTrade` events inside the replay loop (`rolling_ms`, reset on market rollover).
- Supports two causal enforcement modes:
  - `admit`: sets `block_new_entry = true`, suppressing `SubmitNew` from `Idle` and `CancelAndReplace` on `DeadbandDrift` while leaving existing resting orders untouched.
  - `admit-cancel`: suppresses new submissions and immediately clears authorized size (`auth_size = None`), canceling live resting quotes subject to `40ms` wire cancel latency.
- [DEFAULTS.json](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/DEFAULTS.json), `EngineConfig::default()`, `.env.example`, and `scripts/sweep-params.ps1` are completely unchanged.

[run_entry_selection_replay.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/run_entry_selection_replay.py) validates all `21` Development captures through `dev_dataset_guard.py`, strips `POLY_*` environment variables, reconciles every `window_end` sum against `summary`, and asserts exact Config #6 baseline parity: `241` windows, `351` fills (`0` taker), `255` merges, `0` flattens, `$0.0000` fees, `+$65.2415` merge, `-$33.5607` settle, `+$1.6056` MTM, `+$31.6808` realized, and `+$33.2864` net (`6/6` exact match).

---

## 5. Causal L2 Replay Results (`baseline` vs `cand_a_admit` vs `cand_b_admit_cancel`)

### Full-Corpus Metrics (`21` Captures, `241` Windows, `0` Reconciliation Errors)

| Metric | `baseline` | `cand_a_admit` (`3c, 5s`) | `cand_b_admit_cancel` (`3c, 5s`) |
|---|---:|---:|---:|
| Fills (`maker` / `taker`) | 351 / 0 | 356 / 0 | 311 / 0 |
| Merges | 255 | 261 | 231 |
| Maker Pair-Merge Gain | +$65.2415 | +$56.7519 | **+$66.0648** |
| Merge Gain Retention (%) | 100.00% | 86.99% | **101.26%** |
| Positive Merge Gain | +$85.8059 | +$79.8060 | +$83.7181 |
| Negative Merge Loss | -$20.5644 | -$23.0541 | **-$17.6533** |
| Terminal Settlement PnL | -$33.5607 | -$17.0211 | **-$14.3442** |
| Incomplete-Window MTM | +$1.6056 | +$1.6056 | +$1.6056 |
| Realized Net PnL | +$31.6808 | +$39.7308 | **+$51.7206** |
| **Reported Net PnL** | **+$33.2864** | **+$41.3364** | **+$53.3262** |
| **Net Delta vs Baseline** | **+$0.0000** | **+$8.0500** | **+$20.0398** |
| **Ex-Cap #21 Net (Delta)** | +$45.5307 (+$0.0000) | +$44.5807 (**-$0.9500**) | **+$56.7705 (+$11.2398)** |
| **Cap #21 Net (Delta)** | -$12.2443 (+$0.0000) | -$3.2443 (+$9.0000) | -$3.4443 (**+$8.8000**) |
| MandatoryFlatten Executions / Fees | 0 / $0.0000 | 0 / $0.0000 | 0 / $0.0000 |
| Estimated Rebate | $0.7843 | $0.7700 | $0.6788 |
| Paired / Exposed / Stranded `>=5sh` / Dust `<5sh` | 75 / 40 / 4 / 36 | 73 / 38 / 2 / 36 | 65 / 33 / **1** / 32 |
| Orders Sub / Repl / Cxl / Hold | 6480 / 25405 / 6348 / 226251 | 6437 / 23578 / 6305 / 225994 | 7856 / 22513 / 7738 / 217077 |
| Captures Improved / Hurt / Unchanged | — | 5 / 10 / 6 | **10 / 2 / 9** |

**Critical structural finding — why `admit-only` fails and `admit-cancel` works:**  
In `cand_a_admit`, suppressing `DeadbandDrift` replacements kept already-live bids anchored in the book when flow turned adverse. That stale-quote trap created new losses in previously flat/profitable windows (`1795366500`: `-$1.4858`, `1795400100`: `-$3.3069`, `1795552200`: `-$1.3377`, `1795612500`: `-$1.2724`), yielding `-$0.9500` ex-Cap #21 despite saving Cap #21 target `T#238` (`+$9.0000`).  
In `cand_b_admit_cancel`, actively canceling resting quotes increased order submit/cancel counts (`6480 -> 7856` submits, `6348 -> 7738` cancels) while cutting fills (`351 -> 311`). That eliminated the stale-quote trap, raised merge efficiency, and delivered gains across both non-Cap #21 (`+$11.2398`) and Cap #21 (`+$8.8000`).

### Targets, `M#123`, Controls & Downstream Path Effects (`Net$ [fills]`)

| Tag | Market Slug | `baseline` | `cand_a_admit` | `cand_b_admit_cancel` | Mechanism Note |
|---|---|---:|---:|---:|---|
| `T#15` | `btc-updown-5m-1795362900` | -$4.7958 (3) | **+$0.0000 (0)** | **+$0.0000 (0)** | Blocked stranded entry (`-$4.7958` saved) |
| `T#86` | `btc-updown-5m-1795517100` | -$4.0000 (2) | **+$0.0000 (0)** | **+$0.0000 (0)** | Blocked stranded entry (`-$4.0000` saved) |
| `T#227` | `btc-updown-5m-1795654500` | -$2.8547 (6) | -$2.8547 (6) | -$2.8547 (6) | Last `>=5sh` (`9.45sh`): dust flip at `tau=79.5s` |
| `T#238` | `btc-updown-5m-1795657800` | -$9.0000 (1) | **+$0.0000 (0)** | **+$0.0000 (0)** | Blocked stranded entry (`-$9.0000` saved) |
| `M#123` | `btc-updown-5m-1795534800` | -$5.2112 (12) | -$5.2112 (12) | -$5.2112 (12) | Dust-flip `<5sh` merge loss at `tau=179.1s` |
| `C#29` | `btc-updown-5m-1795389600` | +$4.5981 (4) | +$4.5981 (4) | +$4.5981 (4) | Preserved |
| `C#33` | `btc-updown-5m-1795390800` | +$1.4753 (6) | +$1.4753 (6) | +$1.4753 (6) | Preserved |
| `C#66` | `btc-updown-5m-1795449300` | +$5.2340 (6) | +$4.6340 (6) | **+$0.0000 (0)** | False positive (`-$5.2340` opportunity cost) |
| `C#81` | `btc-updown-5m-1795515600` | +$4.1000 (3) | +$4.1000 (3) | +$4.1000 (3) | Preserved |
| `C#176` | `btc-updown-5m-1795559100` | +$2.1734 (3) | +$2.1734 (3) | +$2.1734 (3) | Preserved |
| `NEW#203` | `btc-updown-5m-1795604700` | +$0.0000 (0) | +$0.0000 (0) | **+$2.5500 (6)** | Path-dependent fill after prior block |

### Complete Changed-Windows Decomposition for `cand_b_admit_cancel` (`15 / 241` windows)

- **Windows improved (`12` windows, total gains `+$25.9238`):**
  - `btc-updown-5m-1795358400` (`-$0.0154 -> +$0.0000`, `dNet=+$0.0154`)
  - `btc-updown-5m-1795362900` (`T#15`, `-$4.7958 -> +$0.0000`, `dNet=+$4.7958`)
  - `btc-updown-5m-1795398000` (`-$0.4000 -> +$0.0000`, `dNet=+$0.4000`)
  - `btc-updown-5m-1795412700` (`-$0.1000 -> +$0.0000`, `dNet=+$0.1000`)
  - `btc-updown-5m-1795449000` (`-$1.2200 -> +$0.0000`, `dNet=+$1.2200`)
  - `btc-updown-5m-1795517100` (`T#86`, `-$4.0000 -> +$0.0000`, `dNet=+$4.0000`)
  - `btc-updown-5m-1795523100` (`-$1.0449 -> +$0.0000`, `dNet=+$1.0449`)
  - `btc-updown-5m-1795549500` (`-$0.8511 -> +$0.0000`, `dNet=+$0.8511`)
  - `btc-updown-5m-1795556700` (`-$1.5466 -> +$0.0000`, `dNet=+$1.5466`)
  - `btc-updown-5m-1795604700` (`NEW#203`, `+$0.0000 -> +$2.5500`, `dNet=+$2.5500`)
  - `btc-updown-5m-1795654200` (`-$0.4000 -> +$0.0000`, `dNet=+$0.4000`)
  - `btc-updown-5m-1795657800` (`T#238`, `-$9.0000 -> +$0.0000`, `dNet=+$9.0000`)
- **Windows hurt (`3` windows, total opportunity cost `-$5.8840`):**
  - `btc-updown-5m-1795449300` (`C#66`, `+$5.2340 -> +$0.0000`, `dNet=-$5.2340`)
  - `btc-updown-5m-1795612500` (`+$0.0500 -> +$0.0000`, `dNet=-$0.0500`)
  - `btc-updown-5m-1795656000` (`+$0.6000 -> +$0.0000`, `dNet=-$0.6000`)
- **Gain-to-opportunity-cost ratio:** `+$25.9238` gained vs `-$5.8840` sacrificed (`4.41x`, net `+$20.0398`). Excluding the path-dependent `+$2.5500` gain on `btc-updown-5m-1795604700`, direct blocking still improved Net PnL by `+$17.4898` (`+$8.6898` ex-Cap #21).

---

## 6. Parameter Sensitivity & Anti-Overfitting Plateau Audit

To test whether `($0.03, 5000ms)` sits on an economic plateau or a knife-edge in-sample spike, we replayed four neighbor configurations under `admit-cancel` (`84` capture runs, `0` reconciliation errors).

### Unified 7-Variant Causal Comparison (`241` Windows)

| Variant | Fills | Merges | Merge$ | Ret% | NegMrg$ | Settle$ | Net$ | dNet$ | ex21 dNet$ | Cap21 dNet$ | `>=5sh` | Exp | Caps (`+/-/0`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline` | 351 | 255 | +$65.2415 | 100.00% | -$20.5644 | -$33.5607 | +$33.2864 | +$0.0000 | +$0.0000 | +$0.0000 | 4 | 40 | 0/0/21 |
| `cand_a_admit` (`3c, 5s`) | 356 | 261 | +$56.7519 | 86.99% | -$23.0541 | -$17.0211 | +$41.3364 | +$8.0500 | -$0.9500 | +$9.0000 | 2 | 38 | 5/10/6 |
| `cand_b_admit_cancel` (`3c, 5s`) | 311 | 231 | +$66.0648 | 101.26% | -$17.6533 | -$14.3442 | +$53.3262 | **+$20.0398** | **+$11.2398** | +$8.8000 | **1** | 33 | 10/2/9 |
| `abl_2c_5s` (`$0.02, 5s`) | 281 | 208 | +$58.2202 | 89.24% | -$17.9106 | -$12.5734 | +$47.2673 | +$13.9809 | +$5.0409 | +$8.9400 | 1 | 29 | 11/6/4 |
| `abl_4c_5s` (`$0.04, 5s`) | 330 | 240 | +$61.4871 | 94.25% | -$19.2780 | -$26.3092 | +$36.7835 | +$3.4971 | -$5.9029 | +$9.4000 | 3 | 38 | 2/3/16 |
| `abl_3c_3s` (`$0.03, 3s`) | 314 | 232 | +$61.9398 | 94.94% | -$18.0883 | -$18.8850 | +$44.6604 | +$11.3740 | +$2.5740 | +$8.8000 | 2 | 34 | 7/2/12 |
| `abl_3c_10s` (`$0.03, 10s`) | 314 | 231 | +$63.2431 | 96.94% | -$18.2580 | -$20.1216 | +$43.1215 | +$9.8351 | +$5.3791 | +$4.4560 | 2 | 35 | 7/4/10 |

### Per-Day Net PnL Breakdown (`admit-cancel` Plateau)

| Variant | `22-11` | `23-11` | `24-11` | `25-11` | `26-11` (Cap #21) |
|---|---:|---:|---:|---:|---:|
| `baseline` | +$8.7482 | +$11.5572 | +$12.7021 | +$12.5232 | -$12.2443 |
| `cand_b_admit_cancel` (`3c, 5s`) | +$13.5594 | +$8.0432 | +$20.1447 | +$15.0232 | -$3.4443 |
| `abl_2c_5s` (`2c, 5s`) | +$12.0024 | +$7.9432 | +$16.6278 | +$13.9982 | -$3.3043 |
| `abl_4c_5s` (`4c, 5s`) | +$8.7482 | +$6.4232 | +$11.9832 | +$12.4732 | -$2.8443 |
| `abl_3c_3s` (`3c, 3s`) | +$8.7636 | +$6.7232 | +$20.1447 | +$12.4732 | -$3.4443 |
| `abl_3c_10s` (`3c, 10s`) | +$12.0687 | +$6.4232 | +$19.9447 | +$12.4732 | -$7.7883 |

### Plateau Findings
1. **Smooth plateau around `$0.02–$0.03` and `3s–10s`:** Every `admit-cancel` neighbor beat `baseline` full-corpus Net PnL (`+$36.78` to `+$53.33` vs `+$33.29`), reduced Negative Merge Loss, cut Settlement Loss, and reduced `>=5sh` stranded windows. All four neighbors inside `($0.02–$0.03, 3s–10s)` improved both ex-Cap #21 (`+$2.57` to `+$11.24`) and Cap #21 (`+$4.46` to `+$8.94`).
2. **Boundary behavior at `$0.04` (`abl_4c_5s`):** Tightening the spread threshold to `$0.04` missed `T#15` (`-$4.7958`) and `T#86` (`-$4.0000`) while still blocking `C#66` (`-$5.2340`), dropping ex-Cap #21 delta to `-$5.9029`.
3. **Why `23-11` declined across all `admit-cancel` variants:** Window `C#66` (`btc-updown-5m-1795449300`, `+$5.2340` in baseline) triggered every `admit-cancel` variant because it had both wide spread and positive trailing Sell flow before the market bounced. Accepting that false positive is the main structural trade-off observed on `23-11`.

---

## 7. Remaining Risks, Next Problem Class & Pre-Registered Holdout #22 Protocol

1. **In-sample overfit risk remains until OOS testing:** Only `15` of `241` windows changed under `cand_b_admit_cancel`, so effective intervention sample size (`n = 15`) is small. Capture #21 contributes `+$8.8000` of the `+$20.0398` gain, though ex-Cap #21 still contributes `+$11.2398` (`+$8.6898` excluding `NEW#203`).
2. **Separate dust-flip risk class remains open:** `T#227` (`-$3.0240` settle on `9.45sh` from a late `tau=79.5s` reducing flip) and `M#123` (`-$8.0256` episode 7 at `tau=179.1s`) happen when non-zero dust triggers a `5sh` minimum-size reducing order that flips exposure across zero. Flat-only gating cannot stop those losses. Any future dust-flip study should remain decoupled from flat entry selection.
3. **Pre-registered single-shot operator validation protocol on Holdout #22 and new captures:**  
   Do not tune thresholds on Holdout #22. Run one fixed comparison (`baseline` vs `cand_b_admit_cancel`) when ready:
   - Exact Config #6 reproduction (`baseline` matches existing holdout reference if any, `0` reconciliation errors).
   - `cand_b_admit_cancel` must show positive `dNet >= $0.00` (prefer `> +$1.00`) OR reduce terminal settlement loss and `>=5sh` stranded count without cutting Maker Pair-Merge Gain below `85%` of baseline.
   - If Holdout #22 shows negative `dNet` driven by lost normal pair-merge edge or worsened negative merges, reject promotion immediately without re-tuning.

---

## 8. Reproducibility Commands (Windows PowerShell)

All commands run in `rtk` PowerShell syntax against validated Development captures only:

```powershell
# 1. Fail-closed Dev dataset boundary tests (7 tests)
rtk pytest scripts/test_dev_dataset_guard.py -v

# 2. Reproduce PR #80 read-only reports with fail-closed validation
rtk python scripts/analysis/analyze_merge_edge_feasibility.py
rtk python scripts/analysis/analyze_mandatory_flatten_root_cause.py

# 3. Run read-only entry-signal & 6-class episode reconstruction
rtk python scripts/analysis/analyze_entry_selection_signals.py

# 4. Run full 21-capture causal L2 replay (baseline, cand_a_admit, cand_b_admit_cancel)
# Note: during an active live poly-as capture, build an opt-level=3 dev binary into a separate scratch --target-dir:
# $env:CARGO_PROFILE_DEV_OPT_LEVEL = "3"; rtk cargo build -p cli --jobs 4 --target-dir <scratch-target-dir>
rtk python scripts/run_entry_selection_replay.py --binary <path-to-poly-as.exe> --workers 8

# 5. Run 4-neighbor sensitivity plateau check
rtk python scripts/run_entry_selection_replay.py --binary <path-to-poly-as.exe> --workers 8 --variants abl_2c_5s,abl_4c_5s,abl_3c_3s,abl_3c_10s
```
