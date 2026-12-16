---
ledger_id: polymarket-as-rust-strategy-findings
project: polymarket-as-rust
schema_version: 1.0.0
created: 2026-12-16
updated: 2026-12-16
source_of_truth: tournament/
---

# Polymarket-as-Rust Strategy Findings Ledger

> **Scope:** Measured findings that changed a tournament or experiment decision.
> **Reading order:** read Current best practice first. Read a run entry only when you need its evidence.
> **Evidence rule:** every number links to a pinned artifact. Raw artifacts under `tournament/` win on conflict.
> **Backfill snapshot:** 2026-12-16 at commit `48f0e626b9f2ed7aea5df9f34b5ceea119bd9451`.
> **Stage 6 note:** Virgin OOS collection is still open. No Stage 6 finding exists yet.
> **Decision rule:** authors draft `pending` entries only. A separate reviewer pass in fresh context reads the evidence first and records the verdict for each entry.

## Tracks

| Track | Question | Last updated |
|:---|:---|:---|
| latency | Does delay change net profit and fill quality? | 2026-12-16 |
| entry-filter | Does the filter improve fills or only cut them? | 2026-12-16 |
| sizing | Do Leg-1 caps improve net without breaking the tail? | 2026-12-16 |

---

## 1. Latency

**Question:** Does delay change net profit and fill quality?

### Current best practice

- Keep the $0.02 toxic guard on Cap $300 candidates under delay stress. (entry: 2026-12-15)
- A freeze is not live clearance. Stage 6 virgin OOS is still required. (entry: 2026-12-15)
- Treat the 40 ms Net peak as a selection-effect hypothesis until virgin OOS separates it. (entry: 2026-12-15)

### Run log

#### 2026-12-15 - Delay envelope freezes 65-b and 46-b into Stage 6

- **Inputs:** Stage 5 blocks 71-85 (15 blocks), 48 configuration rows, 43,344 window replays. Pool `pristine-903w`: 903 windows across 11 UTC dates (2026-11-28 to 2026-12-08), dataset SHA-256 `8E75D610CC93...`, binary SHA-256 `72135CC8...`. Arms at 5 ms London, 20 ms Ireland, 40 ms anchor imported from verified Stage 4 runs, 60 ms stress.
- **Result:** `65-b` Net = +$285.88 at 5 ms, +$278.53 at 20 ms, +$363.67 at 40 ms anchor, +$191.83 at 60 ms. It is the only candidate with a positive 4-delay average `DAY_CI95_LO` (+$0.0104/w). `0/13` Kelly candidates pass the strict gate at 20 ms because none has `DAY_CI95_LO > $0/w` at 20 ms. Envelope survival (Net > $0 and MaxDD <= 25% at all four delays) is 13/13. `46-b` reads MinNet +$95.40 and AvgNet +$175.28.
- **Evidence:** [Stage 5 results](../../tournament/stage-5/ledger/results.md) · [Stage 5 dashboard](../../tournament/stage-5/dashboard/stage-5-dashboard.html) · [Stage 6 plan](../../tournament/stage-6/PLAN.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). All load-bearing numbers verified in the Stage 5 record. The record shows operator freeze approval on 2026-12-15.
- **Lesson:** Keep the $0.02 toxic guard under latency stress in replay, because tox-off `65-a` collapses from +$200.55 at 40 ms to +$41.35 at 60 ms while guarded `65-b` holds +$191.83, although the `65-b` 60 ms CI stays negative at -$0.0109/w.

---

## 2. Entry filter

**Question:** Does the filter improve fills or only cut them?

### Current best practice

- Judge a cap by worst-window bound and retention together, not Net alone. (entry: 2026-12-12)
- Check fill and merge retention with every entry-cap change. (entry: 2026-12-06)

### Run log

#### 2026-12-12 - Cap $100 pulls the toxic-grid worst window inside the bound

- **Inputs:** Stage 4 read of 2026-12-12, 9 blocks, 41 configurations, 903 windows per configuration. Pool `pristine-903w`, dataset SHA-256 `8E75D610.0E1F`, binary SHA-256 `72135CC8...`.
- **Result:** 14 of 41 configurations are eligible. In the toxic-grid cap block only, all five rows read worst window -$19.83 at the $100 cap, against -$44.18 to -$55.79 at the $300 parent cap. Net retention in that block is 45% to 68% of parent Net. The toxic $0.02 row retains only 45% and misses the 50% eligibility bar. Other cap blocks read differently, with retention from 16% to 103%. Flat rows in the anchor block are unchanged, which confirms the cap acts only on rows it can reach. Four toxic-grid rows repeat Stage 3 configurations and add 0 new evidence. They confirm deterministic replay.
- **Evidence:** [Stage 4 results](../../tournament/stage-4/ledger/results.md) · [Stage 4 plan](../../tournament/stage-4/PLAN.md) · [Stage 4 dashboard](../../tournament/stage-4/dashboard/stage-4-dashboard.html).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). The reviewer first rejected the entry as written for cap-arm scope overreach. Scope was narrowed to the toxic-grid block above, and the numbers were verified for that scope.
- **Lesson:** Judge a cap by worst window against its bound and by Net retention together, never by either metric alone.

#### 2026-12-06 - Entry cap $0.45 starves the pair-merge engine

- **Inputs:** 733 windows outside the Nov 28-30 discovery set, in 3 independent periods. Dev-21 (241 windows), Dec 01-05 (377 windows), and Dec 05-06 untouched OOS (115 windows). Candidate `mep_045` ($0.45 cap) against `arm0_control` ($0.65 cap). Entry date basis: the source OOS run `20261206_oos-115w`.
- **Result:** `mep_045` trails the control in 3 of 3 periods by -$55.35 combined. On untouched OOS it reads -$9.73 against +$5.68, with Maker Merge Gain retention of 7.9% (+$1.32 against +$16.76). The source record closes it as `NO_GO`.
- **Evidence:** [mep045 pre-registration and closeout](../../docs/experiments/mep045-track1-oos-prereg.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). All numbers verified in source section 5.
- **Lesson:** Do not cap entry below the $0.46-$0.60 pair-merge band without a fresh pre-registration.

---

## 3. Sizing

**Question:** Do Leg-1 caps improve net without breaking the tail?

### Current best practice

- The Leg-1 dust and notional-cap family stays closed. `DEFAULTS.json` stays unchanged. (entry: 2026-12-03)
- Reopen sizing only through a new pre-registration. (entry: 2026-12-03)

### Run log

#### 2026-12-03 - Leg-1 dust and notional-cap family closes NO_GO

- **Inputs:** Dust-tolerance ablation on 276 November replay windows (277 pristine), control plus three arms against `cand_b_admit_cancel`. Successor test of $10 against $12 Leg-1 caps, closed by verified local sweep `20261203_192735Z_leg1-cap-sweep`. The formal runner was not rerun, so the closure rests on that identical local sweep, recorded with `git_dirty=true`.
- **Result:** Dust protocol stage 1 is `NO_GO` with 0/3 arms passing all five gates. Protocol stage 2 OOS stays untouched. Sizing protocol stage 1 is `NO_GO` with 0/2 arms passing. The sizing family is closed and protocol stage 2 was not executed. `DEFAULTS.json` is unchanged in both records.
- **Evidence:** [Dust tolerance ablation](../../docs/experiments/dust-tolerance-and-leg1-cap-ablation.md) · [Leg-1 sizing pre-registration](../../docs/experiments/leg1-constant-notional-sizing-prereg.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). Status claims verified in both records. Provenance caveats above were added from the reviewer report.
- **Lesson:** Keep the shipped Leg-1 defaults and reopen sizing only by a new pre-registration.
