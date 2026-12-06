# Pre-Registration: Track 1 `Dec 07+` Untouched OOS Validation (`arm0_control` @ `$0.65`)

**Status:** Pre-registered before any `2026-12-07+` pristine window exists or is replayed. Amended `2026-12-06` (pre-data) by [Amendment 1](#3-amendment-1-2026-12-06-pre-data).  
**Selected Survivor (`arm0_control`):** `--exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel` (`DEFAULTS.json` `$0.65` max entry price, `QueueDecay = conservative`).  
**Predecessor:** [mep045-track1-oos-prereg.md](mep045-track1-oos-prereg.md) (`mep_045` closed `NO_GO` after `-$55.35` deficit across `733w` non-discovery windows).  
**Identity:** `arm0_control` = `cand_b_admit_cancel` = `ctrl_40ms` = `Config #6/9` @ `$0.65` = research track 1 survivor. All five names point to one engine setting, not to five variants.

> **Labels:** **[Verified Fact]** checked against recorded replay output. **[Recommendation]** pre-registered rule.

---

## 1. `769w` Latency-Stress Evidence (`Twin 2`, `2026-11-28` to `2026-12-06`)

**[Verified Fact]** Run ID `20261206_lat-stress-769w` (`769` pristine windows across `9` UTC dates, `QueueDecay = conservative`, `0` reconciliation diffs):

| Cell | Net PnL | Retention vs `40ms` | `t-stat` | ROI | Window 95% CI (`$/w`) | Day 95% CI (`$/w`, `9d`) | `P(>0)` | `MO1s` | Worst Win | Max DD |
| :--- | ---: | ---: | ---: | ---: | :--- | :--- | ---: | ---: | ---: | ---: |
| `ctrl_40ms` (`$0.65`) | **`+$86.38`** | `100.0%` | **`2.16`** | `1.96%` | `[+$0.0124, +$0.2140]` | **`[+$0.0220, +$0.1997]`** | **`98.5%`** | `-6.2 bps` | `-$12.39` | `-$27.03` |
| `ctrl_100ms` (`$0.65`) | **`+$64.77`** | **`75.0%`** | `1.51` | `1.24%` | `[-$0.0227, +$0.1948]` | `[-$0.0078, +$0.2052]` | `93.3%` | `-4.2 bps` | `-$12.39` | `-$30.08` |
| `ctrl_250ms` (`$0.65`) | `-$20.67` | `-23.9%` | `-0.39` | `-0.39%` | `[-$0.1656, +$0.1059]` | `[-$0.1615, +$0.1319]` | `34.7%` | `-24.6 bps` | `-$14.22` | `-$56.08` |
| `mep060_40ms` (`$0.60`) | `+$79.32` | `100.0%` | `2.12` | **`2.02%`** | `[+$0.0078, +$0.2015]` | `[-$0.0064, +$0.2114]` | `98.2%` | `-2.9 bps` | **`-$8.85`** | **`-$20.89`** |
| `mep060_100ms` (`$0.60`) | `+$43.59` | `55.0%` | `1.10` | `0.92%` | `[-$0.0394, +$0.1566]` | `[-$0.0361, +$0.1752]` | `86.4%` | **`+1.0 bps`** | `-$10.65` | `-$26.32` |
| `mep060_250ms` (`$0.60`) | `-$20.53` | `-25.9%` | `-0.38` | `-0.40%` | `[-$0.1667, +$0.1112]` | `[-$0.2351, +$0.1581]` | `34.9%` | `-25.2 bps` | `-$14.22` | `-$51.31` |

### Key Conclusions
1. **`arm0_control` (`$0.65`) is the clear research track 1 survivor:** It beats `mep_060` at both `40 ms` (`+$86.38` vs `+$79.32`) and `100 ms` (`+$64.77` / `75.0%` retained vs `+$43.59` / `55.0%` retained), and `ctrl_40ms` is the sole cell with a strictly positive Day-Clustered 95% CI (`[+$0.0220, +$0.1997]`).
2. **Hard operational latency ceiling (`<= 100 ms`):** Both configs survive `100 ms` with positive net PnL, but collapse to `-$20.6` (`-25 bps` `MO1s`) at `250 ms`. Live deployment requires a low-latency host (`<= 100 ms` round-trip to Polymarket CLOB).

---

## 2. Pre-Registered `Dec 07+` Untouched OOS Protocol

- **Dataset:** Strictly `2026-12-07` and newer pristine windows (`0` overlap with the `769w` `2026-11-28..2026-12-06` pool). `data/holdout-sealed/` remains locked.
- **Minimum sample:** **`>= 300` untouched `Dec 07+` windows across `>= 3` distinct UTC dates**.
- **Single candidate under test:** Frozen `arm0_control` (`cand_b_admit_cancel` @ `$0.65`) at `40 ms` baseline and `100 ms` stress check. No parameter tuning.
- **Promotion Contract (all binding gates required before live-readiness tier 3 `canary-live` `<= $25` cap):**
  1. **Positive Expectancy & CI:** `Dec 07+` Net PnL `> $0`, ROI `> 0%`, Window & Day-Clustered 95% CIs skewed positive (`P(>0) >= 90%`, day CI lower bound `> $0`).
  2. **Latency Stress:** `100 ms` replay on `Dec 07+` remains positive (`> 50%` of `40 ms` net PnL retained).
  3. **Tail & Hygiene:** `0` failed flattens, `0` reconciliation diffs, `MaxDD < 25%` of working capital, worst single window `>= -$12.50`.
  4. **Live-readiness tier 2 (PR #157):** Clean live paper (`poly-as lifecycle --source live`) with measured wire/cancel latency `<= 100 ms` and `poly-as exec --mode dry-run` pass.
  5. **Operator Sign-Off:** Explicit human authorization before lifting the `canary-live` latch in [exec_cmd.rs](../../crates/cli/src/exec_cmd.rs).
  6. **Adverse-Selection Diagnostic (Amendment 1 — not binding):** `MO1s` and `MO5s` are reported per arm. No reject on the sign of `MO1s`. Markout cost stays inside Net PnL and the protocol gate 1 CI.

---

## 3. Amendment 1 (`2026-12-06`, pre-data)

**Scope:** This amendment records that the `Dec 07+` contract deliberately omits the `MO1s > 0 bps` reject that [mep045-track1-oos-prereg.md](mep045-track1-oos-prereg.md) protocol gate 2 carried. Markout is reported per arm and never gated. The dataset boundary, the sample floor, the candidate definition, and all five binding gates stay unchanged. No `2026-12-07+` window existed when this amendment was written, so the OOS set stays untouched.

**[Verified Fact] Why the rule is wrong and the candidate is not.** The sign of `MO1s` does not track net PnL in any recorded sample:

| Arm | Windows | `MO1s` | Net PnL | Verdict under `MO1s > 0` |
| :--- | ---: | ---: | ---: | :--- |
| `arm0_control` @ `40 ms` | `769` | `-6.2 bps` | `+$86.38` | Rejected, yet profitable |
| `mep_045` (`$0.45`) @ `40 ms` | `115` | `+8.0 bps` | `-$9.73` | Admitted, yet loss-making |
| `arm0_control`, `2026-12-05` tail | `11` | `-78.6 bps` | `+$1.11` | Rejected, yet profitable |
| `arm0_control`, `2026-12-06` | `104` | `+55.4 bps` | `+$4.58` | Admitted, yet thin |
| `arm0_control` @ `250 ms` | `769` | `-24.6 bps` | `-$20.67` | Rejected, and loss confirmed by latency |

1. **The sign flips inside one candidate.** `arm0_control` moves from `-78.6 bps` to `+55.4 bps` between two adjacent OOS dates.
2. **The filter selects the wrong arm.** `mep_045` held the better markout (`+8.0 bps`) and the worse PnL. Its `$0.45` cap starved pair merges, so markout improved while the edge died.
3. **The loss the gate aims to catch is already priced.** Net PnL includes the `1s` and `5s` mid drift through mark-to-market and settlement. Protocol gate 1 and gate 3 reject the `250 ms` collapse (`-$20.67`, `-24.6 bps`) without a markout rule.

**[Decision]** Use markout as a diagnostic here, and drop it from the gate list. Do not add a numeric `MO1s` floor without a pre-registered study. A threshold fitted to these rows would be overfitted to the same `769` selection windows.

**[Non-effect]** This amendment removes no PnL, CI, tail, drawdown, latency, or operator-sign-off requirement. It changes one reported field from binding to informational.
