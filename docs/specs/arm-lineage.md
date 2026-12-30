# Arm Lineage

What came from what. [GLOSSARY.md](../../GLOSSARY.md) §2 defines the words. This page draws the tree.

Four rules keep it readable.

1. Use one name per cell. Never chain names with `=` in a table cell.
2. A child differs from its parent by one flag group. The tree names that group.
3. `arm0_control` names the frozen gate. It is not the gate's parent.
4. A letter in `arm_a_*` is local to one experiment. Never compare letters across families.

---

## 1. The tree

Every root sits above a horizontal rule. Each indent adds one flag group.

```text
Config #6/9                                     boundary sweep: 9 configs, 226w, score 79.9
                                                root of every arm below
|
+-- cand_a_admit                                + entry gate, admit only
|
+-- cand_b_admit_cancel                         + entry gate, admit and cancel
    |
    +-- max-entry-price ladder                  one flag: --max-entry-price
    |   +-- mep_040
    |   +-- mep_045                             closed NO_GO
    |   |   +-- mep045_cb2_tau60                + leg-2 cross hedge, tau <= 60s
    |   |   +-- mep045_cb2_tau90                + leg-2 cross hedge, tau <= 90s
    |   |   +-- mep045_cb2_tau120               + leg-2 cross hedge, tau <= 120s
    |   |   +-- mep045_cb_2c
    |   |   +-- mep045_cb_4c
    |   |   +-- mep045_all_2c
    |   |   +-- mep045_all_4c
    |   |   +-- mep045_usd100                   + pre-fill USD flow gate, $100
    |   |   +-- mep045_usd150                   + pre-fill USD flow gate, $150
    |   +-- mep_050
    |   +-- mep_060                             diagnostic challenger
    |       +-- mep060_100ms                    one flag: --latency-ms
    |       +-- mep060_250ms
    |
    +-- latency cells                           one flag: --latency-ms
    |   +-- ctrl_100ms
    |   +-- ctrl_250ms
    |
    +-- dust and leg-1 cap ablation
    |   +-- arm_a_dust_1sh                      + flat tolerance < 1sh
    |   +-- arm_b_cap_8usd                      + $8 leg-1 notional cap
    |   +-- arm_ab_combined                     + both fixes
    |
    +-- constant-notional sizing
    |   +-- arm_a_cap_10usd                     + $10 leg-1 notional cap
    |   +-- arm_b_cap_12usd                     + $12 leg-1 notional cap
    |
    +-- leg-2 hedge on the control base
        +-- ctrl_cb_2c
        +-- ctrl_all_2c
```

Two shapes cause most of the confusion.

- `cand_a_admit` and `cand_b_admit_cancel` are siblings. Neither descends from the other.
- `mep_040` through `mep_060` sit beside `cand_b_admit_cancel`'s children, not above them. Each one changes `--max-entry-price` alone.

---

## 2. Parentage, one arm per row

| Arm | Parent | What it adds or changes | State |
| :--- | :--- | :--- | :--- |
| `Config #6/9` | none | Root. `$0.65` entry, `120s` cutoff, Tier 1 trigger off. | Provisional baseline |
| `cand_a_admit` | `Config #6/9` | Entry gate, admit only, no cancel. | `NO_GO` |
| `cand_b_admit_cancel` | `Config #6/9` | Entry gate, admit and cancel. | Frozen candidate |
| `mep_040` | `cand_b_admit_cancel` | `--max-entry-price 0.40` | In-sample diagnostic |
| `mep_045` | `cand_b_admit_cancel` | `--max-entry-price 0.45` | `NO_GO` |
| `mep_050` | `cand_b_admit_cancel` | `--max-entry-price 0.50` | In-sample diagnostic |
| `mep_060` | `cand_b_admit_cancel` | `--max-entry-price 0.60` | Diagnostic challenger |
| `mep045_cb2_tau60` | `mep_045` | Leg-2 `2c` cross hedge, `tau <= 60s` | `NO_GO` |
| `mep045_cb2_tau90` | `mep_045` | Same hedge, `tau <= 90s` | `NO_GO` |
| `mep045_cb2_tau120` | `mep_045` | Same hedge, `tau <= 120s` | `NO_GO` |
| `mep045_cb_2c` | `mep_045` | Ungated `2c` hedge, `on-crosses-book` | `NO_GO` |
| `mep045_cb_4c` | `mep_045` | Ungated `4c` hedge, `on-crosses-book` | `NO_GO` |
| `mep045_all_2c` | `mep_045` | Ungated `2c` hedge, `always` | `NO_GO` |
| `mep045_all_4c` | `mep_045` | Ungated `4c` hedge, `always` | `NO_GO` |
| `mep045_usd100` | `mep_045` | `--exp-entry-toxic-usd-flow-micro 100000000` | `NO_GO` |
| `mep045_usd150` | `mep_045` | `--exp-entry-toxic-usd-flow-micro 150000000` | `NO_GO` |
| `ctrl_100ms` | `cand_b_admit_cancel` | `--latency-ms 100` | Diagnostic |
| `ctrl_250ms` | `cand_b_admit_cancel` | `--latency-ms 250` | Diagnostic |
| `mep060_100ms` | `mep_060` | `--latency-ms 100` | Diagnostic |
| `mep060_250ms` | `mep_060` | `--latency-ms 250` | Diagnostic |
| `arm_a_dust_1sh` | `cand_b_admit_cancel` | `--exp-entry-toxic-flat-tol-micro 1000000` | `NO_GO` |
| `arm_b_cap_8usd` | `cand_b_admit_cancel` | `--exp-leg1-max-notional-micro 8000000` | `NO_GO` |
| `arm_ab_combined` | `cand_b_admit_cancel` | Dust tolerance plus `$8` cap | `NO_GO` |
| `arm_a_cap_10usd` | `cand_b_admit_cancel` | `--exp-leg1-max-notional-micro 10000000` | `NO_GO` |
| `arm_b_cap_12usd` | `cand_b_admit_cancel` | `--exp-leg1-max-notional-micro 12000000` | `NO_GO` |
| `ctrl_cb_2c` | `cand_b_admit_cancel` | Ungated `2c` hedge, `on-crosses-book` | `NO_GO` |
| `ctrl_all_2c` | `cand_b_admit_cancel` | Ungated `2c` hedge, `always` | `NO_GO` |

---

## 3. One setting, several names

Each cell holds one name. Read across a row to see the aliases.

| Setting | First name | Second name | Third name |
| :--- | :--- | :--- | :--- |
| `$0.65` gate at `40 ms` | `cand_b_admit_cancel` | `arm0_control` | `ctrl_40ms` |
| `$0.65` gate, shipped defaults | `Config #6/9` | `Config #6` | strategy baseline |
| `$0.45` gate | `mep_045` | `mep045_base` | |
| `$0.60` gate | `mep_060` | `mep060_40ms` | |
| `$10` leg-1 cap | `arm_a_cap_10usd` | `cap_10usd` | |
| `$12` leg-1 cap | `arm_b_cap_12usd` | `cap_12usd` | |

Two names collide on purpose and need care.

- `Config #6` is a config index. `arm` numbers are experiment-local. Never mix them.
- `cand_b` is candidate B of the entry-selection investigation. It is not a grade.

---

## 4. What runs now

Only one engine setting is live, and it carries several names.

| Question | Answer |
| :--- | :--- |
| Which setting ships? | `Config #6/9`, `$0.65` entry and `120s` cutoff, unchanged in [DEFAULTS.json](../../DEFAULTS.json). |
| Which candidate is frozen? | `cand_b_admit_cancel`, also called `arm0_control`. |
| Which arm carries research track 1? | `arm0_control` at `40 ms`, `+$86.38` across `769w`. |
| When does that close? | Closed/superseded; the pre-Stage-1 `Dec 07+` OOS pre-registration was purged as void before execution. |
| Which challenger survives? | `mep_060`, at `55%` of `40 ms` net PnL retained at `100 ms`. Diagnostic only. |
| What is closed? | Every `NO_GO` row above. Each one failed a pre-registered gate. |

---

## 5. Where each family is recorded

| Family | Document | Merge |
| :--- | :--- | :--- |
| Boundary grid, `Config #6/9` | [boundary-sweep-selection-report.md](../strategy-research/boundary-sweep-selection-report.md) | |
| Entry gate, `cand_a` and `cand_b` | [entry-selection-adverse-trend-investigation.md](../strategy-research/entry-selection-adverse-trend-investigation.md) | |
| Max-entry-price ladder | [max-entry-price-stage1-diagnostic.html](../explanations/max-entry-price-stage1-diagnostic.html) | |
| Dust and `$8` cap | [dust-tolerance-and-leg1-cap-ablation.md](../experiments/2026-12-pre-nex/dust-tolerance-and-leg1-cap-ablation.md) | PR #139 |
| `$10` and `$12` caps | [leg1-constant-notional-sizing-prereg.md](../experiments/2026-12-pre-nex/leg1-constant-notional-sizing-prereg.md) | PR #140 |
| Leg-2 profitable-cross hedge | [PROJECT_STATE.md](../../PROJECT_STATE.md) §3, issue #148 | PR #150 |
| Pre-fill USD flow gate | [PROJECT_STATE.md](../../PROJECT_STATE.md) §3 | |
| Latency cells | Closed `20261206_lat-stress-769w` run (pre-Stage-1 `Dec 07+` prereg purged) | |
| `mep_045` closeout | [mep045-track1-oos-prereg.md](../experiments/2026-12-pre-nex/mep045-track1-oos-prereg.md) §5 | |
