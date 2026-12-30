# GLOSSARY

One term, one meaning. Where the code and a document disagree, the code wins and the document gets an amendment.

## How to use this file

Four rules keep it readable.

1. Qualify an ordinal the first time a document uses it: write `risk tier 2`, not `Tier 2`.
2. Use one term per concept. Do not rotate synonyms between documents.
3. Keep a definition under 25 words. Put the detail in the linked document.
4. Add a term here before a document needs it, not after a reader asks.

Each row has four fields: **Term**, **Meaning**, **Where it appears**, **Not to be confused with**.

---

## 1. Research ladders

Six ordinal ladders run through this project. Each has its own name. Never write a bare number.

| Term | Meaning | Where it appears | Not to be confused with |
| :--- | :--- | :--- | :--- |
| **Research track** | A pre-registered campaign line with its own candidate and dataset. | `docs/experiments/`, `PROJECT_STATE.md` | A protocol stage. A track spans many stages. |
| **Research track 1** | Closed pre-Stage-1 entry-gate line tested at three Leg-1 caps (`$0.45`, `$0.60`, `$0.65`). Its `Dec 07+` OOS prereg was purged as void. | `docs/experiments/mep045-track1-*.md`, [spec §5](docs/specs/strategy-verification-spec.md) | Earlier candidate lines, all closed. Only `max_entry_price` varies inside a track. |
| **Protocol stage** | Phase of an experiment protocol. Stage 1 explores and selects, stage 2 runs one shot on untouched data. | `docs/experiments/*.md` §3 | A verification stage. A protocol stage belongs to one pre-registration. |
| **Protocol gate** | One binding promotion rule in a pre-registration. The current contracts carry five. | `docs/experiments/*.md` §2, §6.1 | A survival gate. A protocol gate promotes, a survival gate measures. |
| **Verification stage** | One of five steps in the testing sequence of the verification spec. | [strategy-verification-spec.md](docs/specs/strategy-verification-spec.md) | A protocol stage. The spec's stage 1 is a code check, not arm selection. |
| **Verification filter** | A legacy name for one of five promotion checks, `Filter 1–5`. Each reads one or two canonical gates. | [spec §5](docs/specs/strategy-verification-spec.md), [appendix A.2](docs/specs/strategy-verification-spec.md#a2-legacy-filter-ladder) | A survival gate. One filter maps to up to two gates. |
| **Verification diagnostic** | A measurement reported beside the filters. It rejects nothing. | [strategy-verification-spec.md](docs/specs/strategy-verification-spec.md) §5 | A verification filter. A diagnostic carries no threshold. |
| **Survival gate** | One measured pass/fail rule, named by a canonical unit-explicit ID such as `IS_NET_0_USD`. | spec §5, [appendix A](docs/specs/strategy-verification-spec.md#appendix-a--canonical-gate-ids), sweep report | A protocol gate. Different count, different purpose. |
| **Stage-1 gate** | One of five pre-registered rules that advance an arm to stage 2 of its own experiment. | `docs/experiments/*.md` §4, §6.1 | A canonical gate. Measured on the experiment's own arm set. |
| **Risk tier** | One of four inventory and exposure limits, 1 Normal to 4 HardStop. | `station7_risk.rs` | Live-readiness tier. |
| **Live-readiness tier** | Tier 1 is offline replay. Tier 2 is live paper plus `exec --mode dry-run`. Tier 3 is gated canary. | spec §5.2 | Risk tier. This is the sharpest collision in the repo. |

> **Rule:** `Tier 2` alone is banned in prose. Write `risk tier 2` or `live-readiness tier 2`.

---

## 2. Comparison vocabulary

An experiment compares configurations. Four words name them.

| Term | Meaning | Where it appears | Not to be confused with |
| :--- | :--- | :--- | :--- |
| **Arm** | One replay configuration inside one comparison. | `ARMS` in the ablation runner, `docs/experiments/` | A candidate. An arm is scoped to one experiment. |
| **Control arm** | The arm with no treatment flags. The comparison reference. | `arm0_control`, `ctrl_base` | The strategy baseline. The control arm is an experiment role. |
| **Treatment arm** | Any arm that adds flags on top of the control arm. | `arm_a_dust_1sh`, `arm_b_cap_8usd` | A control arm. |
| **Candidate** | A strategy variant frozen for evaluation outside its selection data. | `cand_b_admit_cancel`, `--candidate-id` | An arm. A candidate can be the control arm of a later experiment. |
| **Frozen** | Recorded and no longer editable. Changing it needs a new experiment id or a numbered amendment. | `docs/experiments/`, `DEFAULTS.json` notes | Locked. Frozen means recorded, not safe. |
| **Strategy baseline** | `Config #6/9` from the boundary sweep: `$0.65` entry, `120s` cutoff. | `DEFAULTS.json`, sweep report | The control arm of one experiment. |
| **Retired baseline engine** | The removed naive engine that produced `Baseline PnL` and `AlphaEdge`. | [project-glossary.html](docs/explanations/project-glossary.html) | The strategy baseline. That engine no longer runs. |
| **Twin 1** | The removed `NaiveBaselineEngine` that quoted `mid − 1 tick`. Nothing runs it now. | [spec §3.1](docs/specs/strategy-verification-spec.md) | Twin 2. Twin 1 measured `AlphaEdge`. |
| **Twin 2** | The same strategy replayed at a fixed `--latency-ms` wire delay. | [spec §3.2](docs/specs/strategy-verification-spec.md), `docs/experiments/` | Live latency. Twin 2 is a replay stress, not a connectivity test. |
| **Canonical block ID** | Global two-digit block code plus short mnemonic (`NN-mnemonic`, e.g. `62-cap100-anchor`, `53-canary`). | [tournament/README.md](tournament/README.md), all dashboards | Legacy sweep folder names (`S1-*`, `S2-*`, `S4-*`). Always use canonical IDs with the operator. |
| **Canonical configuration ID** | Block number plus zero-gap order letter (`NN-letter`, e.g. `62-b`, `65-a`). | [tournament/README.md](tournament/README.md), all dashboards | Row indices (`#2/4`) or ad-hoc nicknames. One configuration keeps one canonical ID. |

> `Baseline` alone is ambiguous in prose. Write `control arm`, `strategy baseline`, or `retired baseline engine`. The pre-registration header keeps the literal marker `**Baseline:**`. `scripts/prereg_contract.py` reads that marker as a lookup key, never as a meaning.

### Arm identity

One thing often wears several names. Record the chain once, under the document header. Parentage and the full tree live in [docs/specs/arm-lineage.md](docs/specs/arm-lineage.md).

| Identity | Also written as | Meaning |
| :--- | :--- | :--- |
| `arm0_control` | `cand_b_admit_cancel`, `ctrl_40ms`, `Config #6/9 @ $0.65`, research track 1 survivor | The frozen flat-first-leg entry gate at the default entry price. |
| `mep_045` | `mep045_base` | The same gate with `--max-entry-price 0.45`. Closed `NO_GO`. |
| `mep_060` | `mep060_40ms` | The same gate with `--max-entry-price 0.60`. Diagnostic challenger. |
| `arm_a_cap_10usd` | `cap_10usd` | The control gate with a `$10` Leg-1 notional cap. Closed `NO_GO`. |
| `arm_b_cap_12usd` | `cap_12usd` | The control gate with a `$12` Leg-1 notional cap. Closed `NO_GO`. |

---

## 3. Evidence vocabulary

Terms that say how much a result is worth.

| Term | Meaning | Where it appears | Not to be confused with |
| :--- | :--- | :--- | :--- |
| **Pre-registration** (`prereg`) | A decision rule and dataset written down before the run. | `docs/experiments/` | A report. A report records what happened. |
| **Amendment** | A numbered, disclosed change to a pre-registration. | `forward-testing-400-window-decision-rule.md` | Silent editing. Amendments are recorded, never implied. |
| **In-sample** | Data used to select the candidate. | sweep report, `Dev-21` | Out-of-sample. Selection data cannot validate. |
| **Out-of-sample** (`OOS`) | Data not used for selection, read once. | `docs/experiments/` | Forward data. OOS is still historical. |
| **Forward data** | Windows captured after the candidate froze. | `fwd-20261128-cand_b_v1` | OOS. Forward data is the only untouched evidence left. |
| **Holdout** | Sealed captures `#22` and `#24–#26`. Unsealed `2026-12-17`; all `60` windows passed checks and entered pristine. | `scripts/holdout_unlock_manifest.json`, [holdout-inspection-ledger.md](docs/operations/holdout-inspection-ledger.md) | Forward data. No sealed Holdout remains. |
| **Pristine** | Gate-verified 300s window, registered in `manifest.json`. | `data/pristine/` | Raw. Pristine has passed the clean gate. |
| **`Dev-21`** | The 21 development captures, 241 windows, burned for selection. | `docs/experiments/` | Pristine pool. `Dev-21` is a subset of it. |
| **`H5`** | Hypothesis 5 of seven in the flatten investigation: risk and lifecycle gates suppress passive hedges. | [mandatory-flatten-root-cause-investigation.md](docs/strategy-research/mandatory-flatten-root-cause-investigation.md) §A | `H5:CrossTickCap` is the runner's narrower label for the same gate. |

### Verdicts

Five verdict words exist. Each answers a different question.

| Verdict | Question it answers | Emitted by |
| :--- | :--- | :--- |
| **`GO`** | Does the treatment arm beat the control on untouched data? | Stage-2 protocol rule |
| **`NO_GO`** | Did the arm fail a pre-registered gate? | Stage-1 and stage-2 protocol rules |
| **`HOLD`** | Is the result positive but too small to act on? | Stage-2 protocol rule |
| **`UNDETERMINED`** | Does the confidence interval contain zero? | `exp_window_verdict.py` |
| **`UNDERPOWERED`** | Is the sample below the 400-window floor? | `sweep-params.ps1` |

> `UNDETERMINED` and `UNDERPOWERED` are not failures. Neither is a pass.

---

## 4. Money and inventory

| Term | Meaning | Where it appears | Not to be confused with |
| :--- | :--- | :--- | :--- |
| **micro-USDC** | One millionth of a dollar. `30000` = `$0.03`. | every `--*-micro` flag | A dollar amount. Divide by `1e6`. |
| **`SharesMicro`** | One millionth of a share. `1000000` = `1.00sh`. | `core-types`, `--exp-entry-toxic-flat-tol-micro` | micro-USDC. Shares, not dollars. |
| **Leg 1** | The first fill that opens a position. | `lifecycle_cmd.rs`, experiment docs | Leg 2. Leg 2 hedges or closes Leg 1. |
| **Leg 2** | The opposing fill that hedges or completes a pair. | same | Leg 1. |
| **Residual** (He: `חלון עם שאריות`) | Unmatched inventory left at window end, in any amount above `0`. | `window_end`, every PnL table | Dust or stranded. Both are residual cases, separated by size. |
| **Dust** (He: `שאריות אבק`) | Residual inventory below the `5sh` minimum order size, so it cannot be flattened. `0 < dust < 5sh`. | `residual_dust_shares`, flat tolerance | Stranded. Dust is small, stranded is costly. |
| **Informative window** | A window that filled at least `0.5` shares. Lower fills count in dollars but not in win rate or active-window metrics. | `Win` column, `score_sweep.py` `ACTIVE_MIN_SHARES` | A dust window. A dust window may still be informative if it filled `0.5` shares or more. |
| **Stranded** (He: `שאריות מעל 5sh`) | Residual of at least `5sh` carried into settlement. | `stranded_shares`, gate tables | Dust. |
| **Pair merge** | Redeeming one UP and one DN share for `$1.00`. | `paper-sim`, every PnL table | Settlement. A merge locks a gain, settlement resolves a residual. |
| **Merge gain** | Realized profit from pair merges in a window. | `WindowEndEvent.merge_gain_micro` | Net PnL. Net PnL includes fees and settlement. |
| **Merge retention** | An arm's merge gain divided by the control arm's. | Stage-1 gate 3 | Merge gain. Retention is a ratio, not dollars. |
| **`dNet`** | Treatment net PnL minus control net PnL. | `docs/experiments/` | Net PnL. `dNet` is a difference. |
| **Worst window** | The lowest single-window net PnL in the sample. | gate tables | Max drawdown. Drawdown is cumulative. |
| **`tau`** | Seconds remaining until market expiry, `0..300`. | `--exp-leg2-profit-cross-max-tau-secs` | A timestamp. `tau` counts down. |
| **Markout** (`MO1s`, `MO5s`) | Mid-price change after a fill, in basis points. | telemetry, verification diagnostics | PnL. Markout is a diagnostic, never a reject. |

---

## 5. Code prefixes

What a flag or label prefix means.

| Prefix | Meaning | Example | Caution |
| :--- | :--- | :--- | :--- |
| `--exp-` | A replay-only experimental flag. Not a maturity label. | `--exp-entry-toxic-spread-micro` | Also appears in `scripts/exp_*.py`, which means *experiment script*, not *experimental*. |
| `exp_id`, `exp_root` | One experiment instance and its output directory. | `replay-baseline-...-bbbbbbbbbbbb` | Same token, third meaning. |
| `cand` | Candidate variant. | `cand_b_admit_cancel` | `cand_b` is candidate B from the entry-selection investigation, not "B" as a grade. |
| `mep` | Max entry price. | `mep_045` = `$0.45` | Written both `mep_045` and `mep045_*`. |
| `cb` | `on-crosses-book` trigger mode for the Leg-2 profitable-cross hedge. `2` is the `2c` edge floor. | `mep045_cb2_tau60` | `cand_b`. `cb` names a hedge trigger, not the entry gate. `tau60` is `--exp-leg2-profit-cross-max-tau-secs 60`. |
| `arm_` | One arm of one comparison. | `arm_a_dust_1sh` | The letter is local to that experiment only. |
| `t1trig` | Risk tier 1 hedge trigger price. | `t1trig_065` = `$0.65` | Not a tier index. |
| `micro` | Scale suffix, divide by `1e6`. | `30000` = `$0.03` | Applies to USDC and to shares. Read the flag name. |

---

## 6. Tournament counting and verdicts

Tournament counting uses six nouns. Verdicts use three labels. Each has one name.

| Term | Meaning | Where it appears | Not to be confused with |
| :--- | :--- | :--- | :--- |
| **Block** (`בלוק`) | One `sweep-params.ps1` invocation: one parameter grid over one pool, one summary directory. | `tournament/*/dashboard/`, `logs/sweeps/<stage>/<block>/` | A row. One block scores many rows. |
| **Row** (`שורה`) | One configuration scored inside one block over the whole pool. The unit that gates and tables rank. | stage dashboards, `data.json` | A block. A unique configuration. |
| **Configuration** (`הגדרה`) | One full set of parameter values. The same configuration can appear as a row in several blocks. | `DEFAULTS.json`, run labels | A row. A block. |
| **Unique configuration** (`הגדרה ייחודית`) | A configuration counted once after duplicates across blocks are removed. | stage READMEs, dashboard subtitles | A row. Rows can repeat a configuration. |
| **Window** (`חלון`) | One 300-second market, registered in `manifest.json`. | `data/pristine/`, `-InputList` files | A capture. One capture holds several windows. |
| **Pool** (`מאגר`) | The window set that one stage scores on. | stage READMEs, `inputs/*.txt` | A block. A pool is data, not a run. |
| **Passed the stage gates** (`עברה שערי שלב`) | The row met every binding gate of its stage, in measurement. | stage dashboards, gate tables | Advanced. A row can advance without passing. |
| **Advanced** (`התקדמה`) | The row enters the next stage, by gate or by manual selection. | stage dashboards | Passed the stage gates. |
| **Manually selected to advance** (`נבחרה ידנית למעבר`) | The owner moved a row forward by a named metric, not by a gate verdict. | Stage 2 group 2, Stage 3 group 2 | Passed the stage gates. |

> **Counted nouns:** write `block`, `row`, `configuration`, `unique configuration`, `window` or `pool`. Do not write `sweep`, `scan`, `round`, `run`, `config` or `candidate` for any of them. `Candidate` keeps its meaning in §2.
>
> **Verdicts:** write `passed <gate>` with the canonical gate ID named, for example `passed IS_NET_0_USD`. Historical records keep their `G1–G4` wording. `Passed` alone is not a verdict. Do not write `moved on`; write `advanced`. The runner's `APPROVED` output stays a gate verdict and never labels promotion.
>
> **Scope:** this section governs new and edited text. Stage ledgers, locked plans (`stage-2/plan.md`, `stage-4/PLAN.md`), changelog entries and roster lines written before it keep their wording, including `sweeps`, `runs` and `configs`. Fix a live summary the next time you edit it.

---

## 7. Gate identifiers

A gate has one name. The name states the unit. The full registry and the legacy mapping live in [spec appendix A](docs/specs/strategy-verification-spec.md#appendix-a--canonical-gate-ids).

| Term | Meaning | Where it appears | Not to be confused with |
| :--- | :--- | :--- | :--- |
| **Canonical gate ID** | The unit-explicit gate name, such as `CHRON_RET_PCT`. Suffixes: `_N` count, `_USD` dollars, `_USD_W` dollars per window, `_PCT` percent, `_PP` percentage points. | spec appendix A, stage dashboards | A legacy alias. |
| **Legacy gate alias** | An old gate label, such as `G3` or `Filter 4`, kept for historical run records. Read it as its canonical ID. | run records before `2026-12-14`, `summary.txt` headers | A second gate. One alias maps to one ID. |
| **Retired gate** | A former gate that no verdict reads now, such as `G5` or `G7`. Its measure stays a reported statistic. | spec appendix A.3, every summary | A failing gate. A retired gate blocks nothing and passes nothing. |
