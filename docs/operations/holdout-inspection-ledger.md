# Holdout Inspection Ledger

- **Status:** Closed — Holdout retired on `2026-12-17`.
- **Authorization:** Operator directive in chat on `2026-12-17`: run the pristine-eligibility checks on `data/holdout-sealed/` and add passing windows to `data/pristine/`.
- **Unlock manifest:** [holdout_unlock_manifest.json](../../scripts/holdout_unlock_manifest.json).
- **Guard update:** [data_guard.py](../../scripts/data_guard.py) accepts only the four exact capture stems and filenames marked `unlocked` in the manifest. Every other Holdout path, marker, and stem stays rejected.
- **Branch:** `chore/unseal-holdout-audit`.

## Why this was sealed, and what changed

`#22` and `#24–#26` were reserved as the last untouched data. Reading them ends that role permanently. The operator chose to retire them from Holdout and use them as pristine data if they passed the same checks as every other pristine window.

## Authorized captures

| Canonical capture | File | Bytes | SHA-256 |
| :--- | :--- | ---: | :--- |
| `#22` | `26-11_07-40-00Z_1h15m_15w.jsonl` | 2,317,882,237 | `0c76dfea44759539b2fe3ea2a98722b5a772c246d2b32f71f67d5242a948c540` |
| `#24` | `26-11_19-25-00Z_1h14m59s_15w.jsonl` | 1,199,169,117 | `e58020384e487f41a38539e58c78ae8a5f498f785586b13ca7aa21126cabd6e1` |
| `#25` | `26-11_21-05-00Z_1h14m59s_15w.jsonl` | 1,338,218,422 | `23c0e00e4346fb2760816ca0a854bb38aa46a07ee29813e0e8f46dc74bdf8f19` |
| `#26` | `26-11_22-45-00Z_1h14m59s_15w.jsonl` | 1,979,522,946 | `b836d60baf3e7ce59706484138834f45922d8fc950c7c080461d27d95d32672d` |

Legacy captures had no metadata sidecar. Windows were reconstructed from `market_discovered` events for this inspection. Each file held 15 consecutive 300s windows with starts 300s apart. The reconstructed fields `complete=true` and `reached_expiry=true` rest on capture coverage beyond every window expiry. The sidecars are local under `data/holdout-sealed/*.metadata.json` and are not tracked.

## Checks with final binary

Binary: `target/release/poly-as.exe`, SHA-256 `457d8935374f7cb284fc0679600e4fc4e6ff83d95b83d77540920439994af8ec`.

| File | `feeds --replay` | Clean gate | Exported to pristine | Pristine bytes |
| :--- | :--- | :--- | :--- | ---: |
| `26-11_07-40-00Z_1h15m_15w` | PASS (`8,596,165` lines, `0` non-monotonic) | `15/15` clean, `0` warn | `15/15` | 2.32 GB |
| `26-11_19-25-00Z_1h14m59s_15w` | PASS (`4,385,936` lines, `0` non-monotonic) | `15/15` clean, `0` warn | `15/15` | 1.20 GB |
| `26-11_21-05-00Z_1h14m59s_15w` | PASS (`4,914,139` lines, `0` non-monotonic) | `15/15` clean, `0` warn | `15/15` | 1.34 GB |
| `26-11_22-45-00Z_1h14m59s_15w` | PASS (`7,269,497` lines, `0` non-monotonic) | `15/15` clean, `0` warn | `15/15` | 1.98 GB |

- Total: `60/60` windows passed and entered `data/pristine/` with origin `holdout-unsealed-20261217` on UTC date `2026-11-26`.
- Worst recorded gate values: head `1307 ms`, tail `1070 ms`, book silence `2789 ms`, line gap `961 ms`, out-of-order `0`, partial lines `0`.
- Each exported 1-window file passed the clean gate and `feeds --replay` before manifest promotion.
- Manifest grew from `1212` to `1272` windows (`updated_utc=2026-12-17T20:01:31Z`).
- Disk space: pristine grew by `6.83 GB`. Raw files remain at `data/holdout-sealed/` (`6.83 GB`) as local source backup pending operator decision.

## Re-check of Group C pristine windows

The 7 windows exported earlier from `17-12_13-57-34Z_17m27s_3w`, `17-12_14-23-32Z_16m29s_3w`, and `17-12_15-19-34Z_5m27s_1w` were re-run with the final binary. All 7 passed `data_clean_gate.py --strict-pristine` and `feeds --replay`. All 7 file sizes and SHA-256 hashes match `data/pristine/manifest.json`. None were deleted.

## Governance effect

- No sealed Holdout remains. All four captures are retired and listed as `unlocked` in the tracked manifest.
- The 60 windows are ordinary pristine windows. They do not enter the frozen Stage 6 virgin pool: `scripts/run-stage.ps1` and `tournament/stage-6/dashboard/build_dashboard.py` skip `holdout-unsealed-*` origins and reject those markers in pool rows. At unlock the Stage 6 inventory was `309 / 300` across `9` UTC dates (`2026-12-09`..`2026-12-17`); the pool was later frozen at `321 / 300` across the same `9` dates on `2026-12-17` (after the `12w` export repair), and the frozen plan still requires `0` files from `data/holdout-sealed/`.
- Any future experiment that uses these `60` windows must treat them as already opened data. They cannot serve as untouched Holdout.
