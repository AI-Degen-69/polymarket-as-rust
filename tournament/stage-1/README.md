# Stage 1 — Split A Parameter Tournament (`DONE`)

- **Status:** Completed (`43` sweeps, `425` configuration rows, `377` unique configs, `0` unmatched).
- **Dataset:** `350` unique pristine windows (`7` capture sets across `5` UTC dates: `2026-12-03` through `2026-12-07`), `QueueDecay=conservative`, `G1–G4=DEFERRED`.
- **Outcome:** `21` sweeps eliminated (`0` promoted), `22` sweeps survived -> **`49` promoted Stage 2 runs** (`21` Tier A + `28` Tier B).

## Contents

- [`dashboard/index.html`](dashboard/index.html) — Self-contained interactive Stage 1 Split A dashboard (`43` sweeps, `425` configs, MaxDD & ROMAD). Rebuild guide: [`dashboard/README.md`](dashboard/README.md).
- [`ledger/stage1-directional-ledger.md`](ledger/stage1-directional-ledger.md) & [`ledger/stage1-directional-ledger.jsonl`](ledger/stage1-directional-ledger.jsonl) — Persistent append-only Stage 1 ledger (`S1-01`..`S1-43`).
- [`ledger/stage1-baseline.json`](ledger/stage1-baseline.json) — `DEFAULTS` reference (`+$62.21` / `+$0.2074/w`, `ROI +5.77%`, `Drag/Tail 21%/33%` on `300w` Set 7).
- [`ledger/sweep-roadmap-checklist.md`](ledger/sweep-roadmap-checklist.md) — Stage 1 sweep execution checklist.
- [`scripts/`](scripts/) — `analyze_stage1_sweep.py`, `run-stage1-queue.ps1`, `launch-wave2-after-wave1.ps1`.

> **Note:** Raw per-window sweep logs (`logs/sweeps/stage1/stage1_S1-*` and `*.log`) stay in `logs/sweeps/stage1/` (git-ignored) and are not duplicated here.

## Recent Stage 1 Changelog

- **PR #207 (`24c97c3`):** Added `S1-42-kelly-ep07-toxic-grid` (`+$247.30` peak) and rebuilt the dashboard (`42` sweeps, `421` configs).
- **PR #208 (`71117b5`):** Removed overlapping `-SampleSplit holdback`, added `-InputList`, and proved `0` overlap against all Stage 1 manifests.
- **PR #209 (`e811c2e`):** Ran & recorded `S1-43-kelly-ep07-hardcap-100` (`+$146.20`, `6%/19%`, `MaxDD $15.80`, `ROMAD 9.25`), rebuilt dashboard (`43` sweeps, `425` configs), and promoted `S2-02a` to `Tier A`.
