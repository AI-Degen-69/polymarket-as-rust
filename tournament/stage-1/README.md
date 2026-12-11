# Stage 1 — Split A Parameter Tournament (`DONE`)

- **Status:** Completed (`43` sweeps, `425` configuration rows, `377` unique configs, `0` unmatched).
- **Dataset:** `350` unique pristine windows (`7` capture sets across `5` UTC dates: `2026-12-03` through `2026-12-07`), `QueueDecay=conservative`, `G1–G4=DEFERRED`.
- **Outcome:** `21` sweeps eliminated (`0` promoted), `22` sweeps survived -> **`49` promoted Stage 2 runs** (`21` Tier A + `28` Tier B).

## Contents

- [`dashboard/stage-1-dashboard.html`](dashboard/stage-1-dashboard.html) — Self-contained interactive Stage 1 Split A dashboard (`43` sweeps, `425` configs, MaxDD & ROMAD). Rebuild guide: [`dashboard/README.md`](dashboard/README.md).
- [`ledger/stage1-directional-ledger.md`](ledger/stage1-directional-ledger.md) — Persistent append-only Stage 1 ledger (`S1-01`..`S1-43`). (`stage1-directional-ledger.jsonl` is a local git-ignored artifact under `logs/sweeps/stage1/`.)
- [`ledger/stage1-baseline.json`](ledger/stage1-baseline.json) — `DEFAULTS` reference (`+$62.21` / `+$0.2074/w`, `ROI +5.77%`, `Drag/Tail 21%/33%` on `300w` Set 7).
- [`ledger/sweep-roadmap-checklist.md`](ledger/sweep-roadmap-checklist.md) — Stage 1 sweep execution checklist.
- [`scripts/`](scripts/) — `analyze_stage1_sweep.py` (Wave 1/Wave 2 queue scripts and `*.json` queue files remain local under `logs/sweeps/stage1/`).

> **Notes:**
> - Raw per-window sweep logs (`logs/sweeps/stage1/stage1_S1-*` and `*.log`) stay in `logs/sweeps/stage1/` (git-ignored) and are not duplicated here.
> - **Historical `S1-11` ledger footnote:** In the frozen append-only ledger, `S1-11` carried forward `$64.04` from an earlier `500ms` lead-lag run instead of `#11/16` (`$45.99`, `1000ms` default). Because `S1-11` was eliminated `NO_GO` and `DEFAULTS` (`#11/16`) was already `$45.99`, zero Stage 2 promotions were affected; the historical ledger record is preserved verbatim.

## Recent Stage 1 Changelog

- **PR #207 (`24c97c3`):** Added `S1-42-kelly-ep07-toxic-grid` (`+$247.30` peak) and rebuilt the dashboard (`42` sweeps, `421` configs).
- **PR #208 (`71117b5`):** Removed overlapping `-SampleSplit holdback`, added `-InputList`, and proved `0` overlap against all Stage 1 manifests.
- **PR #209 (`e811c2e`):** Ran & recorded `S1-43-kelly-ep07-hardcap-100` (`+$146.20`, `6%/19%`, `MaxDD $15.80`, `ROMAD 9.25`), rebuilt dashboard (`43` sweeps, `425` configs), and promoted `S2-02a` to `Tier A`.
