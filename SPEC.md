# Specification: Experiment-Agnostic `data/raw → pristine` Window Pipeline

**Branch:** `docs/plan-data-pristine-pipeline` (branched from `origin/main` at `9cd4c55`, post-PR #134 & PR #133)
**Status:** Planned (ready for Station III build)
**Scope:** Re-architect market-data storage under `data/`, establish the `raw → verified → clean → approved → pristine` window state pipeline, align Rust CLI defaults and PowerShell sweeps to `data/`, rename Python scripts to match their pipeline stage titles, and export the `512` approved windows from `forward-campaign-fwd-20261128-cand-b-v1` into the shared `data/pristine/` pool.

---

## 1. Goals

1. **Separate market data (`data/`) from runtime logs (`logs/`):** Market captures are reusable datasets, not log files. `logs/` holds only disposable replay, sweep, lifecycle, doctor, sandbox, and execution outputs.
2. **Build one flat, experiment-agnostic `data/pristine/` playground:** Every verified, 300s-perfect window lives directly in `data/pristine/` regardless of which recording session or experiment produced it. Future live recordings merge cleanly into the same `data/pristine/` folder without duplicates or campaign-specific subdirectories.
3. **Lock an explicit 5-state window lifecycle (`raw → verified → clean → approved → pristine`):**
   - **`raw`** (`data/raw/`): Untouched multi-window session recording straight from `poly-as feeds --discover` (`.inprogress.jsonl` promoted atomically on clean exit).
   - **`verified`** (in-flight check): Passes structural capture verification (`poly-as feeds --replay`, valid JSON, monotonic `mono_ns`, clock drift within tolerance, `PolymarketClob` + `BinanceSpot` `Ready`, zero unattributed `RingOverflow`). Captures failing hard verification move to `data/quarantine/`.
   - **`clean`** (per-window 300s gate): Passes `scripts/data_clean_gate.py` over each 300s span (`span == 300,000 ms`, `head <= 2,250 ms`, `tail <= 2,250 ms`, `line_gap <= 2,250 ms`, `complete == true`, `reached_expiry == true`, `truncation_reason == null`, zero `Disconnected`/`StaleTimeout`/`RingOverflow`/`Error`, plus `out_of_order == 0` and `partial_lines == 0`).
   - **`approved`** (window selection & dedup): Non-Holdout window with unique `market_slug` not yet registered in `data/pristine/manifest.json`.
   - **`pristine`** (`data/pristine/`): Exported as a standalone 1-window 300s `.jsonl` file, re-verified by both `poly-as feeds --replay` (exit `0`, zero monotonicity errors, uncrossed EOF books) and `scripts/data_clean_gate.py` (`0` failures), hashed (SHA-256), and committed to `data/pristine/manifest.json`.
4. **Why one playable pool (`data/pristine/`) instead of a separate `data/clean/` directory:**
   - Full read-only scan of all `40` non-incomplete captures (`517` windows) in `fwd-20261128-cand_b_v1` measured:
     - `513` passing hard gate, `4` hard failures (`early_stop_58511ms`, `Disconnected`, `StaleTimeout`).
     - `510 / 513` (`99.42%`) have **zero warnings**.
     - Only `3 / 513` (`0.58%`) have a warning — all three are minor `book_silence` (`3,141 ms`, `3,166 ms`, `3,277 ms`), with **`0` `out_of_order`** and **`0` `partial_lines`**.
   - Keeping a second multi-GB `data/clean/` folder for `0.58%` of windows adds complexity without value. Instead:
     - Promote `out_of_order == 0` and `partial_lines == 0` to **hard gates** for `pristine`.
     - Record exact `max_book_silence_ms` per window in `data/pristine/manifest.json` so any experiment that wants a stricter silence cap (e.g. `<= 3000 ms`) can filter the manifest in one line.
5. **Align CLI, sweeps, and script naming to pipeline titles:**
   - `poly-as feeds --discover` defaults to `data/raw/` (replacing `logs/captures/`).
   - `poly-as lifecycle --source replay` and `poly-as trace --source replay` default to newest `.jsonl` in `data/pristine/`.
   - `scripts/sweep-params.ps1` defaults to `data/pristine/` and supports 1-window `.jsonl` files natively.
   - Python scripts follow two clear prefixes: `scripts/data_*.py` (data pipeline writing to `data/`) and `scripts/exp_*.py` (experiment runners reading from `data/pristine/` and writing to `logs/`).

---

## 2. Flat `data/` Directory Layout

```text
data/                                # Gitignored (never committed; enforced by .gitignore & CONSTRAINTS.md)
├── raw/                             # Untouched multi-window session recordings from `feeds --discover`
├── pristine/                        # Flat, experiment-agnostic pool of standalone 300s-perfect windows
│   ├── 2026-11-28_btc-updown-5m-1795839600_1w.jsonl
│   ├── ...
│   └── manifest.json                # Slug-indexed registry (SHA-256, UTC date, gate stats, provenance)
├── quarantine/                      # .incomplete.jsonl captures & rejected captures/windows (never replayed)
└── holdout-sealed/                  # Locked Holdout #22, #24–#26 (hard-blocked by data_guard.py)
```

- **No campaign-specific folders under `data/`.** Campaign/session provenance is recorded inside `data/pristine/manifest.json` per window (`source_capture_id`, `recorded_utc`, `source_origin`) while files sit flat in `data/pristine/`.
- **Filename convention in `data/pristine/`:** `<YYYY-MM-DD>_<market_slug>_1w.jsonl` (e.g. `2026-12-01_btc-updown-5m-1796087100_1w.jsonl`). Keeping `_1w.jsonl` preserves chronological sorting by UTC date and compatibility with window-count parsing.

---

## 3. Script Naming Convention

| Pipeline Role / Stage | Script Path | Replaces / Evolves | Reads / Writes |
| :--- | :--- | :--- | :--- |
| **`raw`** (record) | `scripts/data_record_raw.py` | `record` subcommand in `forward_test_pipeline.py` | Live feeds → `data/raw/` |
| **`verified`** (integrity) | `scripts/data_verify_raw.py` | `verify-capture` + retention checks in `forward_test_pipeline.py` | `data/raw/` → metadata / `data/quarantine/` |
| **`clean`** (300s gate) | `scripts/data_clean_gate.py` | `scripts/replay_clean_gate.py` | `data/raw/` or `data/pristine/` → gate JSON |
| **`pristine`** (slice & export) | `scripts/data_export_pristine.py` | *New* | Verified captures → `data/pristine/` + `manifest.json` |
| **Guard & Manifest** | `scripts/data_guard.py` | `scripts/dev_dataset_guard.py` | Enforces Holdout lock & validates `data/pristine/manifest.json` |
| **Inventory** | `scripts/data_inventory.py` | `scripts/inventory_captures_metadata.py` | Read-only summary of `data/{raw,pristine,quarantine}/` |
| **Experiments** | `scripts/exp_paired_replay.py`, `scripts/exp_build_dataset.py`, `scripts/exp_window_verdict.py`, `scripts/exp_delta_attribution.py`, `scripts/exp_deep_dive.py` (+ `exp_deep_dive_template.html`) | `forward_test_pipeline.py` (`paired-replay`/`progress-report`), `build_paired_dataset.py`, `forward_window_verdict.py`, `forward_delta_attribution.py`, `forward_deep_dive.py` (+ template, generalized for any A/B experiment) | Reads `data/pristine/` (or explicit path) → writes `logs/` |

*(Note: `docs/forward-verdict-404w/verify_bundle.py` and `docs/forward-verdict-512w/verify_bundle.py` are stdlib self-contained and remain untouched.)*

---

## 4. Acceptance Criteria

1. **Rust CLI defaults:**
   - `poly-as feeds --discover` reserves and finalizes into `data/raw/` when `--jsonl` is omitted.
   - `poly-as lifecycle --source replay` and `poly-as trace --source replay` auto-pick the newest finalized `.jsonl` in `data/pristine/` when `--input` is omitted.
   - `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, and `cargo test --workspace` pass with zero failures and zero warnings.
2. **Standalone 1-window export correctness & replay parity:**
   - Every exported file in `data/pristine/` begins with `market_discovered` on line 1, preserves non-decreasing outer and inner `mono_ns`, contains `clock_sync` + `PolymarketClob`/`BinanceSpot` `Ready` rows, includes a non-book post-expiry settlement tick, and terminates with a rewritten 1-window `feeds_summary`.
   - Every exported file passes `poly-as feeds --replay` (exit `0`, uncrossed EOF books) and `scripts/data_clean_gate.py` (`0` failures, `0` `out_of_order`, `0` `partial_lines`).
   - Automated replay parity test confirms standalone 1-window `lifecycle --source replay` matches parent multi-window replay `window_end` outcomes (`complete == true`, `winning_outcome`, fills/PnL parity within documented `strike_usd` tolerance).
3. **Idempotent, deduplicated ingestion:**
   - Re-running `data_export_pristine.py` on an already-ingested capture skips duplicate `market_slug` windows without overwriting files or corrupting `manifest.json`.
   - Sealed Holdout captures (`#22`, `#24–#26`, stems & timestamp markers) are unconditionally rejected by `data_guard.py` across every `data_*` script.
4. **PowerShell sweeps:**
   - `scripts/sweep-params.ps1` discovers 1-window files in `data/pristine/` for `-AllCaptures`, `-Latest`, and `-Quick`, parses with zero PowerShell AST errors, and passes `pwsh -NoProfile -File scripts/sweep-style.tests.ps1`.
5. **Corpus migration:**
   - All `512` approved clean windows from `forward-campaign-fwd-20261128-cand-b-v1` (and optionally Development `#1–#21` passing windows) are exported into `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\data\pristine\` and verified against `data/pristine/manifest.json`.
   - Sealed Holdout `#22` and `#24–#26` are moved untouched (metadata-only, never opened) into `data/holdout-sealed/`.
6. **Clean scripts & docs:**
   - `pytest scripts` and `ruff check` pass on all new/renamed `scripts/data_*.py` and `scripts/exp_*.py` files.
   - `docs/README.md`, `docs/poly-as-cheatsheet.md`, and `PROJECT_STATE.md` document the `data/raw → pristine` layout and updated commands.

---

## 5. Edge Cases

- **Window `k > 1` `time_anchor` drift:** Prepending Window 1's `clock_sync` or `feed_health` before Window `k`'s `market_discovered` shifts `lifecycle_cmd.rs`'s `time_anchor` by minutes/hours and drops pre-session `feed_health`. Fix: always place Window `k`'s `market_discovered` on line 1 and stamp carried `clock_sync`/`Ready` markers at that same `mono_ns`.
- **Transient post-expiry crossed book at EOF:** `feeds_report.rs:1055-1056` runs `check_uncrossed()` at EOF, whereas multi-window replay resets books on rollover without checking. Fix: stop book events at `expiry_ts_ms`, append one non-book post-expiry event (`binance_tick`) as the settlement trigger, and reject/quarantine any window that still fails `feeds --replay`.
- **Mid-export crash or interrupt:** Write each window to `<slug>.tmp.jsonl`, verify with `feeds --replay` + `data_clean_gate.py`, and atomically rename into `data/pristine/` before updating `manifest.json` via atomic write-and-rename.
- **Worktree invocation:** Scripts and `sweep-params.ps1` run from linked worktrees must resolve `data/pristine/` via Git common-dir fallback to the primary checkout (`resolve_data_path`) just as `resolve_logs_path` does today.
- **Missing `data/raw/` retention choice:** Exporter never deletes `data/raw/` source files by default; cleanup of raw tapes requires an explicit `--prune-raw` flag only after SHA-256 verification succeeds.

---

## 6. Out of Scope

- Changing Avellaneda-Stoikov pricing math, risk tiers, simulator fill models, or `DEFAULTS.json` strategy parameters.
- Unlocking, opening, hashing, or replaying sealed Holdout captures (`#22`, `#24–#26`).
- Adding compressed replay (`.jsonl.zst` / `.gz`) to Rust `poly-as` (exported pristine windows stay plain `.jsonl` so `poly-as` reads them natively with zero new crate dependencies).
- Modifying committed historical verdict bundles (`docs/forward-verdict-404w/`, `docs/forward-verdict-512w/`) or their self-contained `verify_bundle.py` scripts.
- Modifying live mainnet `canary-live` execution gates.
