# Tournament Directory (`Stage 1` -> `Stage 8a/8b`)

Central, consistent workspace for every stage of the `polymarket-as-rust` parameter tournament and validation pipeline.

> **Unified Hub:** Open [`tournament-hub.html`](tournament-hub.html) for the single entry point. It holds `לוח הטורניר` (the bracket board and window progress), one tab per finished stage with its embedded dashboard (`שלב 1`, `שלב 2`, `שלב 3`, `שלב 4`), an access card for every stage, and `שלבים 5–8` as the roadmap.

## Directory Layout

```text
tournament/
├── tournament-hub.html                         # Unified Tournament Hub (Board + Stage 1 + Stage 2 + Stage 3 + Stage 4 + Stages 5–8)
├── README.md                          # Master index (this file)
├── general/
│   └── roadmap.md                     # End-to-end Stages 0–8a/8b roadmap & dual-track governance
├── stage-1/                           # Split A Tournament (350w union, 43 blocks, 425 rows) — DONE
│   ├── README.md                      # Stage 1 summary & changelog
│   ├── dashboard/                     # Interactive Stage 1 Split A dashboard (stage-1-dashboard.html, template.html, build_data.py, drawdown.py)
│   ├── ledger/                        # Persistent directional ledger (stage1-directional-ledger.md), stage1-baseline.json, checklist (JSONL stays local under logs/sweeps/stage1/)
│   ├── scripts/                       # Stage 1 directional analyzer (analyze_stage1_sweep.py)
│   └── inputs/                        # Input lists placeholder
├── stage-2/                           # Holdback Validation (553w unseen, 0% overlap, 49 rows) — DONE, 5 passed
│   ├── README.md                      # Stage 2 status & quickstart
│   ├── plan.md                        # Locked Stage 2 execution contract, 553w zero-overlap proof, 49-run roster
│   ├── inputs/                        # stage1-unseen-553w.txt (553 chronological windows)
│   ├── ledger/                        # Stage 2 results ledger (pending run)
│   ├── dashboard/                     # Stage 2 dashboard (pending run)
│   └── artifacts/                     # Stage 2 scorecards & analysis artifacts
├── stage-3/                           # Full Chronological Confirmation (903w, 0 new OOS) — DONE, 1 Track B finalist
├── stage-4/                           # Targeted Mechanism Ablation — DONE (9 blocks, 41 rows)
├── stage-5/                           # Candidate Freeze & Dual-Track Twin 2 Latency — READ COMPLETE, NO-FREEZE
├── stage-6/                           # Pre-Registered Clean OOS (>= 300w fresh post-freeze) — PLANNED
├── stage-7/                           # Live-Readiness Tier 2, Fill-Rate Audit & Signed Relayer — PLANNED
└── stage-8/                           # Live Rollout: 8a Canary (<= $25) -> 8b Kelly Scale (>= $500) — HARD-GATED
```

## Stage Status Summary

| Stage | Name | Status | Scope & Key Artifacts |
| :--- | :--- | :--- | :--- |
| **Stage 1** | Split A Tournament | **Done** | `43` blocks (`425` rows) across `350w` union. [Dashboard](stage-1/dashboard/stage-1-dashboard.html) · [Ledger](stage-1/ledger/stage1-directional-ledger.md) |
| **Stage 2** | Holdback Validation | **Done** | `49` rows (`21` Tier A + `28` Tier B) on `553w` (`0%` overlap). `5/49` passed. [Dashboard](stage-2/dashboard/stage-2-dashboard.html) · [Plan](stage-2/plan.md) |
| **Stage 3** | Full Chronological Confirmation | **Done** | `26` rows on `903w` (`11` UTC dates). `15/26` passed, `4` survived the tail bound. Track B finalist `S2-02a #2/4`. [Dashboard](stage-3/dashboard/stage-3-dashboard.html) · [Results](stage-3/ledger/results.md) |
| **Stage 4** | Targeted Mechanism Ablation | **Done** | `9` blocks, `41` rows on `903w`: cap `$100`, toxic neighbour, `100 ms`. `22` rows pass the gates, `10` flags cleared, `1` held, and `14` of `15` rows advance to Stage 5. [Dashboard](stage-4/dashboard/stage-4-dashboard.html) |
| **Stage 5** | Candidate Freeze & `Twin 2` | **Done** | `6` blocks, `9` cells, `27` rows on `903w` at `40 / 100 / 250 ms`. `NO-FREEZE`: no cell passes `F0–F6`; `F3` fails `9/9`. Track A has no candidate. [Stage 5](stage-5/README.md) · [Dashboard](stage-5/dashboard/stage-5-dashboard.html) |
| **Stage 6** | Pre-Registered Clean OOS | **Planned** | `>= 300` fresh post-freeze windows (`>= 3` UTC dates). [Stage 6](stage-6/README.md) |
| **Stage 7** | `Live-Readiness Tier 2` & Relayer | **Planned** | Live paper, `fill_ratio` audit, signed ABI relayer. [Stage 7](stage-7/README.md) |
| **Stage 8** | Canary Live (`8a`) & Scale (`8b`) | **Hard-Gated** | Track A `<= $25` (`8a`) -> Track B Kelly `>= $500` (`8b`). [Stage 8](stage-8/README.md) |

## Dashboard section order

Every stage dashboard uses the same seven sections, in the same order, with the same style. A reader can move from one stage to the next and find each block in the same place.

| # | Section | Content |
| :--- | :--- | :--- |
| Header | Title and status | Stage number, title, one-line scope, four fact chips, status banner, three KPI cards, one warning line |
| `01` | Gates and thresholds | Stage-only rules, rendered with KaTeX formulas and a short reading |
| `02` | Candidates and tested settings | Full candidate parameter matrix, with a frozen `DEFAULTS` row |
| `03` | Results | The promoted rows first, then the full row table with filters |
| `04` | Stage analysis | Charts and track cards that belong to this stage only |
| `05` | Method and selection rule | How the stage selects, promotes or ranks |
| `06` | Inputs and run record | Pool, hashes, plan hash, binary, checklist |
| `07` | Read this with care | Limits and open risks |

The header keeps one shape on every stage page.

- **Four fact chips, in this order:** windows, UTC dates, blocks, run status.
- **Three KPI cards, in this order:** rows measured, rows that passed the stage gates, rows that advanced. A card shows a count, and where it applies the same count over the rows measured (`5` מתוך `49`).
- **One warning line under the cards:** the single limit a reader must know before the numbers.

A stage level number never mixes with a per-row metric. Interpretation, best values and round counts belong in the sections below, not in the KPI row. A metric that the run did not record shows a dash and a short reason, never `0`. A number that no field holds is marked as a recorded constant in the card or the footer.

### Results table

All three dashboards use one results table design in section `03`. Each row is one configuration that passed the stage. The row count equals the count in the KPI card and in the section heading.

The columns keep one order in every dashboard, grouped by meaning:

1. Identity: the stage unit (`סבב`, `בלוק`, `קבוצה`), the configuration id, and the parameters that differ from `DEFAULTS`. The first two columns stay in place at the side.
2. Performance: `Net`, `ROI`, `Win`, `MaxDD`, `ROMAD`, `Drag / Tail`.
3. Stage gates: the columns that belong to that stage only, such as `Δ/w`, retention, `Nbr` or the worst window.
4. Decision: the verdict, then the reason in the last column.

The header row, the two identity columns and the `DEFAULTS` row stay fixed while the table scrolls. The `DEFAULTS` row prints the baseline measurements, so a reader can compare each row against it. The class is `.res-wrap` in [`dashboard.css`](dashboard.css).

All three stage pages share one style file: [`dashboard.css`](dashboard.css). Each build script reads that file and inlines it into the page through the `__SHARED_CSS__` placeholder, so the committed `tournament-hub.html` stays self-contained and the pages cannot drift apart. Edit only `dashboard.css` for style.

All three stage pages are in Hebrew and read right to left: `<html lang="he" dir="rtl">`. The style file uses logical properties (`inline-start`, `inline-end`), so the layout mirrors without a second sheet. Numbers, config ids and gate names stay in Latin script inside `<bdi dir="ltr">`, so each one reads left to right and does not move in the run. One number, one `<bdi>`. A Hebrew word such as מתוך stays outside the two. Do not put the whole phrase `5 מתוך 49` inside one `<bdi dir="ltr">`: the two numbers swap.

Stage 1 states that it has no gates: `G1`–`G4` were deferred, so it screens and promotes. Stage 2 lists the six amended gates. Stage 3 adds the two track tail bounds.

## Quick Links

- [Unified Tournament Hub (HTML)](tournament-hub.html)
- [Stages 0–8a/8b Roadmap](general/roadmap.md)
- [Stage 1 Split A Dashboard](stage-1/dashboard/stage-1-dashboard.html) · [Section order](#dashboard-section-order)
- [Stage 2 Dashboard](stage-2/dashboard/stage-2-dashboard.html) · [Plan](stage-2/plan.md)
- [Stage 3 Dashboard](stage-3/dashboard/stage-3-dashboard.html) · [Results](stage-3/ledger/results.md)
- [Project State](../PROJECT_STATE.md) · [Documentation Index](../docs/README.md)
