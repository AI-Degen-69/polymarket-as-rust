# Tournament Directory (`Stage 1` -> `Stage 8a/8b`)

Central, consistent workspace for every stage of the `polymarket-as-rust` parameter tournament and validation pipeline.

> **Unified Hub:** Open [`index.html`](index.html) for the single combined dashboard (`לוח הטורניר`, embedded `שלב 1`, `שלב 2`, and `שלבים 3–8`).

## Directory Layout

```text
tournament/
├── index.html                         # Unified Tournament Hub (Board + Stage 1 + Stage 2 + Stages 3–8)
├── README.md                          # Master index (this file)
├── general/
│   └── roadmap.md                     # End-to-end Stages 0–8a/8b roadmap & dual-track governance
├── stage-1/                           # Split A Tournament (350w union, 43 sweeps, 425 configs) — DONE
│   ├── README.md                      # Stage 1 summary & changelog
│   ├── dashboard/                     # Interactive Stage 1 Split A dashboard (index.html, template.html, build_data.py, drawdown.py)
│   ├── ledger/                        # Persistent directional ledger (stage1-directional-ledger.md), stage1-baseline.json, checklist (JSONL stays local under logs/sweeps/stage1/)
│   ├── scripts/                       # Stage 1 directional analyzer (analyze_stage1_sweep.py)
│   └── inputs/                        # Input lists placeholder
├── stage-2/                           # Holdback Validation (553w unseen, 0% overlap, 49 runs) — NEXT (LOCKED)
│   ├── README.md                      # Stage 2 status & quickstart
│   ├── plan.md                        # Locked Stage 2 execution contract, 553w zero-overlap proof, 49-run roster
│   ├── inputs/                        # stage1-unseen-553w.txt (553 chronological windows)
│   ├── ledger/                        # Stage 2 results ledger (pending run)
│   ├── dashboard/                     # Stage 2 dashboard (pending run)
│   └── artifacts/                     # Stage 2 scorecards & analysis artifacts
├── stage-3/                           # Full Chronological Confirmation (903w, 0 new OOS) — PLANNED
├── stage-4/                           # Targeted Mechanism Ablation — PLANNED
├── stage-5/                           # Candidate Freeze & Dual-Track Twin 2 Latency — PLANNED
├── stage-6/                           # Pre-Registered Clean OOS (>= 300w fresh post-freeze) — PLANNED
├── stage-7/                           # Live-Readiness Tier 2, Fill-Rate Audit & Signed Relayer — PLANNED
└── stage-8/                           # Live Rollout: 8a Canary (<= $25) -> 8b Kelly Scale (>= $500) — HARD-GATED
```

## Stage Status Summary

| Stage | Name | Status | Scope & Key Artifacts |
| :--- | :--- | :--- | :--- |
| **Stage 1** | Split A Tournament | **Done** | `43` sweeps (`425` configs) across `350w` union. [Dashboard](stage-1/dashboard/index.html) · [Ledger](stage-1/ledger/stage1-directional-ledger.md) |
| **Stage 2** | Holdback Validation | **Next (Locked)** | `49` runs (`21` Tier A + `28` Tier B) on `553w` (`0%` overlap). [Plan](stage-2/plan.md) · [553w List](stage-2/inputs/stage1-unseen-553w.txt) |
| **Stage 3** | Full Chronological Confirmation | **Planned** | All Stage 2 gate qualifiers (uncapped) across `903w` (`11` UTC dates). [Stage 3](stage-3/README.md) |
| **Stage 4** | Targeted Mechanism Ablation | **Planned** | Single-variable ablation vs Stage 3 winners. [Stage 4](stage-4/README.md) |
| **Stage 5** | Candidate Freeze & `Twin 2` | **Planned** | Freeze Track A & B + `40 / 100 / 250 ms` latency replay. [Stage 5](stage-5/README.md) |
| **Stage 6** | Pre-Registered Clean OOS | **Planned** | `>= 300` fresh post-freeze windows (`>= 3` UTC dates). [Stage 6](stage-6/README.md) |
| **Stage 7** | `Live-Readiness Tier 2` & Relayer | **Planned** | Live paper, `fill_ratio` audit, signed ABI relayer. [Stage 7](stage-7/README.md) |
| **Stage 8** | Canary Live (`8a`) & Scale (`8b`) | **Hard-Gated** | Track A `<= $25` (`8a`) -> Track B Kelly `>= $500` (`8b`). [Stage 8](stage-8/README.md) |

## Quick Links

- [Unified Tournament Hub (HTML)](index.html)
- [Stages 0–8a/8b Roadmap](general/roadmap.md)
- [Stage 1 Split A Dashboard](stage-1/dashboard/index.html)
- [Stage 2 Plan & Roster](stage-2/plan.md)
- [Project State](../PROJECT_STATE.md) · [Documentation Index](../docs/README.md)
