# Pre-Registration: Track 1 Frozen `mep_045` OOS Validation

**Status:** Pre-registered before unblinding any untouched `2026-12-05` tail / `2026-12-06+` pristine window.  
**Frozen Candidate (`mep_045`):** `--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel --max-entry-price 0.45` (`DEFAULTS.json` unchanged, `QueueDecay = conservative`).  
**Control Benchmark (`arm0_control`):** `--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel` (default `max_entry_price = 0.65`).

> **Labels:** **[Verified Fact]** checked against repository state or recorded output. **[Recommendation]** pre-registered rule.

---

## 1. Data Firewall & Scope

- **Seen Selection Corpus (`654w`):** `2026-11-28` through `2026-12-05` (`20261205_123842Z_mep-654w` and `20261206_mep-plateau-654w`). Never re-used for OOS claims.
- **Untouched OOS Dataset (Checkpoint #1 = `115w`):** Pristine windows in `data/pristine/manifest.json` strictly outside the `654w` seen set (`11` on `2026-12-05` + `104` on `2026-12-06`).
- **Sealed Lockbox:** `data/holdout-sealed/` (`#22`, `#24–#26`) remains strictly untouched.
- **No parameter tuning:** Zero grid search on OOS. Only frozen `mep_045` and `arm0_control` are replayed.

---

## 2. Full 5-Gate Promotion Contract (Before Canary Live)

Full promotion to Tier 3 Canary Live (`<= $25` cap) requires clearing all five gates on **`>= 300–400` untouched OOS windows across `>= 3` UTC dates**:

1. **Positive Expectancy & CI:** Standalone OOS mean PnL `> $0`, ROI on notional `> 0%`, 95% CI skewed positive (`P(>0) >= 90%`, with day-clustered 95% CI lower bound `> $0` once `>= 3` UTC dates exist).
2. **Adverse-Selection Filter:** `MO1s > 0 bps`.
3. **Tail & Hygiene Guardrails:** `$0.00` fees, `0` failed flattens, `0` reconciliation diff, `MaxDD < 25%` of working capital, worst single window `>= -$8.00`.
4. **Latency-Jitter Survival (`Twin 2`):** Edge survives `100–250 ms` wire/cancel delay stress in replay.
5. **Tier 2 NEX Sandbox Validation:** Authenticated `Amoy 80002` order-lifecycle pass (`poly-as sandbox validate --confirm-sandbox-trade`).

---

## 3. Interim Checkpoint #1 Decision Rules (`115w`, `2` UTC Dates)

Today's `115` untouched windows span `2` UTC dates (`11w` + `104w`), so day-clustered CI is degenerate (`2` clusters) and window bootstrap CI (`10,000` resamples, seed `20261129`) is the interim readout. Checkpoint #1 cannot promote or retire `mep_045` unless a hard execution/hygiene guardrail breaches:

- **`INTERIM_ON_TRACK`:** Net PnL `> $0`, ROI `> 0%`, `MO1s > 0 bps`, `$0` fees, `0` failed flattens, `0` reconciliation diff, worst window `>= -$8.00` → continue collecting pristine captures toward `300–400w` (`>= 3` UTC dates) and run latency-jitter + NEX Sandbox in parallel.
- **`INTERIM_WATCH`:** Execution hygiene passes (`$0` fees, `0` failed flattens, `0` recon diff), but Net PnL `<= $0` or `MO1s <= 0 bps` on `115w` → do **not** tune parameters; continue collecting to `>= 300w` before deciding.
- **`EARLY_ABORT`:** Hard execution/accounting failure (non-zero fees, failed flatten, or reconciliation mismatch) → halt and investigate engine bug.

---

## 4. Checkpoint #1 (`115w` Interim OOS Results)

- **[Verified Fact] Pre-registration commit SHA:** `cb36cd8d326515da6fa5224e91f032c0879642de` (committed before running any `115w` OOS replay).
- **[Verified Fact] Run ID & Output:** `20261206_oos-115w` (`115 / 115` complete windows, `0` overlap with `654w` seen set, `0` reconciliation diffs).
- **[Verified Fact] Interim Classification:** **`INTERIM_WATCH`** (execution hygiene passed, but `mep_045` Net PnL `<= $0` on `115w` across `2` UTC dates).

| Arm | Windows | Net PnL | Mean / w | `t-stat` | ROI | Window 95% CI (`$/w`) | `P(>0)` | `MO1s` | Worst Win | Fees |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| `mep_045` (`$0.45`) | `115` | `-$9.73` | `-$0.0846` | `-1.24` | `-9.18%` | `[-$0.2320, +$0.0290]` | `9.5%` | `+8.0 bps` | `-$5.32` | `$0.00` |
| `arm0_control` (`$0.65`) | `115` | `+$5.68` | `+$0.0494` | `0.50` | `+2.06%` | `[-$0.1496, +$0.2445]` | `69.9%` | `+47.4 bps` | `-$6.07` | `$0.0081` (`1` flatten) |

### Per-Date Breakdown
- **`2026-12-05` tail (`11w`):** `mep_045` `$0.00` (inactive), `arm0_control` `+$1.11` (`MO1s = -78.6 bps`).
- **`2026-12-06` (`104w`):** `mep_045` `-$9.73` (`t = -1.24`, `MO1s = +8.0 bps`), `arm0_control` `+$4.58` (`t = 0.40`, `MO1s = +55.4 bps`).

### Next Track 1 Milestone
- **Remaining OOS needed:** Collect **`>= 185–285` more untouched pristine windows** across **`>= 1` additional UTC date** (`>= 3` total) to reach the `300–400w` decision bar without tuning parameters.
- **Parallel engineering checks:** Run `100–250 ms` latency-jitter replay stress (`Twin 2`) and Tier 2 NEX Sandbox validation (`Amoy 80002`).
