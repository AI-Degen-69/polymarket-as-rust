Branch: docs/plan-data-pristine-pipeline | Issue: ad-hoc (no GitHub issue requested)

# Implementation Plan: `data/raw → pristine` Window Pipeline

## 0. Classification & Pre-Flight Intake

- **Size tier:** **Large** — cross-cutting changes across Rust CLI path defaults (`crates/cli`), PowerShell sweep discovery (`scripts/sweep-params.ps1`), Python data/experiment script suite (`scripts/data_*.py`, `scripts/exp_*.py`), standalone 1-window JSONL exporter, and local corpus migration (`512` approved windows).
- **Task type:** **Code + Docs**
- **Base commit:** `origin/main` at `9cd4c55` (`Merge pull request #133 from AI-Degen-69/docs/forward-deep-dive-512w`, including PR #134 PMData removal at `f427e94`).
- **Skills routed:** `spec-driven-development`, `constraint-driven-development`, `api-and-interface-design`, `planning-and-task-breakdown`, `test-driven-development`, `incremental-implementation`, `documentation-and-adrs`.
- **Agent personas:** `code-explorer` / `type-design-analyzer` not needed separately — all target files (`log_paths.rs`, `feeds_cmd.rs`, `feeds_report.rs`, `lifecycle_cmd.rs`, `trace_cmd.rs`, `main.rs`, `sweep-params.ps1`, `replay_clean_gate.py`, `forward_test_pipeline.py`, `dev_dataset_guard.py`, `inventory_captures_metadata.py`) were inspected directly on `f427e94`.

### Resolved Open Questions (from Live Code & Measurements)
1. **How frequent is `warn` across the `512` forward-campaign windows (`clean` vs. `pristine` split)?**
   - Measured via full read-only `replay_clean_gate.py` scan across all `40` non-incomplete captures (`517` windows, `103.0s` across 6 workers): `513` passing, `4` hard failures, **`510 / 513` (`99.42%`) with zero warnings**, and **`3 / 513` (`0.58%`) with minor `book_silence`** (`3,141 ms`, `3,166 ms`, `3,277 ms`; `out_of_order = 0`, `partial_lines = 0`).
   - **Resolution:** Lock a **single playable pool (`data/pristine/`)** rather than duplicating a `data/clean/` directory for `0.58%` of windows; promote `out_of_order == 0` and `partial_lines == 0` to hard gates and record `max_book_silence_ms` in `data/pristine/manifest.json`.
2. **Do committed verdict bundle verifiers (`404w`, `512w`) break if `scripts/forward_*.py` are renamed?**
   - Verified directly in `docs/forward-verdict-404w/verify_bundle.py:1-45` and `docs/forward-verdict-512w/verify_bundle.py:1-45`: both are 100% Python stdlib self-contained with zero imports from `scripts/`.
3. **Does `poly-as lifecycle --source replay` work unchanged on standalone 1-window `.jsonl` files?**
   - Verified in `crates/cli/src/lifecycle_cmd.rs:4880-5120` and `crates/cli/src/feeds_report.rs:1038-1080`: yes, **provided** the exported file honors the three invariants in §2 below.
4. **Does `scripts/sweep-params.ps1` work on 1-window files in `data/pristine/`?**
   - Verified in `scripts/sweep-params.ps1:1741-1808`: currently hardcoded to `$logsRoot\captures` with `$MinWindows = 2` and `-Quick` floored at `5` windows per file. Must be updated in Task T5.

---

## 1. Committed Improvement Proposal (Step 5 — Edge-Case Hardening, Adopted by Default)

**Motivating evidence (verbatim):**
- `crates/cli/src/lifecycle_cmd.rs:4895-4899`:
  ```rust
  let (anchor_ts_ms, anchor_mono_ns) =
      *time_anchor.get_or_insert((env.ts_unix_ms, env.mono_ns));
  let cur_sim_ns = env.mono_ns.saturating_sub(anchor_mono_ns);
  let cur_sim_ms = anchor_ts_ms.saturating_add(cur_sim_ns / 1_000_000);
  ```
- `crates/cli/src/feeds_report.rs:1055-1056` (EOF) vs. `1078-1079` (rollover):
  ```rust
  state.book_up.check_uncrossed()?;
  state.book_dn.check_uncrossed()?;
  ```

**Adopted hardening:** In `data_export_pristine.py` (Task T3), anchor every standalone 1-window `.jsonl` on Window `k`'s `market_discovered` (line 1), stamp carried `clock_sync` and session `Ready` markers at `market_discovered.mono_ns`, stop book frames at `expiry_ts_ms` with a single non-book post-expiry settlement tick (`binance_tick`), and enforce a **multi-window vs. standalone 1-window `lifecycle --source replay` parity test** in T3's test suite.

---

## 2. Locked Interface Contracts

### 2.1 Rust CLI Path Constants (`crates/cli/src/log_paths.rs`)
```rust
/// Default directory for untouched live feed captures (`feeds --discover`).
pub(crate) const RAW_DATA_DIR: &str = "data/raw";
/// Default directory for gate-verified standalone 300s replay windows.
pub(crate) const PRISTINE_DATA_DIR: &str = "data/pristine";
```
- `feeds_cmd.rs::run_discover` reserves `.inprogress.jsonl` in `Path::new(log_paths::RAW_DATA_DIR)`.
- `log_paths::resolve_replay_input(input, jsonl)` calls `resolve_replay_input_in(input, jsonl, Path::new(PRISTINE_DATA_DIR))`.
- `trace_cmd.rs` and `lifecycle_cmd.rs` both resolve omitted `--input` through `resolve_replay_input` → automatically pick newest `.jsonl` in `data/pristine/`.
- `default_feature_log_path` / `default_sandbox_log_path` stay under `logs/<feature>/`.

### 2.2 Standalone 1-Window `.jsonl` Wire Contract (`data/pristine/<YYYY-MM-DD>_<slug>_1w.jsonl`)
1. **Line 1:** Window `k`'s `market_discovered` envelope `(ts_unix_ms, mono_ns, "market_discovered", MarketDescriptor)`.
2. **Line 2:** Carried session `clock_sync` envelope stamped at `(line1.ts_unix_ms, line1.mono_ns)` (preserving `drift_exceeded == false` report).
3. **Lines 3–4:** Carried `feed_health` `Ready` rows for `BinanceSpot` and `PolymarketClob` (if not already present at window start), stamped at `(line1.ts_unix_ms, line1.mono_ns)` with inner `mono_ns` non-decreasing relative to subsequent health rows.
4. **Body:** All non-summary events in `[start_ts_ms, expiry_ts_ms)` in original monotonic file order, preserving exact `mono_ns` and inner `rx_mono_ns`.
5. **Settlement marker:** First post-expiry non-book, non-health, non-discovery event (`ts_unix_ms >= expiry_ts_ms`, preferentially `binance_tick`) so `lifecycle --source replay` settles the epoch at `expiry_ts_ms` without introducing a post-expiry crossed book at EOF.
6. **Final line:** Rewritten `feeds_summary` with `market_slug = window.slug`, `requested_windows = 1`, `observed_windows = 1`, `completed_windows = 1`, `incomplete_windows = 0`, `shutdown_reason = "completed_requested_windows"`, `windows = [window with window_index = 1]`, and `provenance` block (`source_capture_id`, `source_window_index`, `exported_utc`).

### 2.3 Manifest Schema (`data/pristine/manifest.json`)
```json
{
  "schema_version": 1,
  "updated_utc": "2026-12-03T00:00:00Z",
  "window_count": 512,
  "windows_by_slug": {
    "btc-updown-5m-1796087100": {
      "slug": "btc-updown-5m-1796087100",
      "filename": "2026-12-01_btc-updown-5m-1796087100_1w.jsonl",
      "utc_date": "2026-12-01",
      "start_ts_ms": 1796087100000,
      "expiry_ts_ms": 1796087400000,
      "byte_size": 64123456,
      "sha256": "<64-hex>",
      "source_capture_id": "01-12_01-04-08Z_1h53s_12w",
      "source_window_index": 1,
      "source_origin": "forward-campaign-fwd-20261128-cand_b_v1",
      "gate": {
        "span_ms": 300000,
        "head_ms": 1070,
        "tail_ms": 100,
        "max_book_silence_ms": 2240,
        "max_line_gap_ms": 450,
        "out_of_order": 0,
        "partial_lines": 0,
        "warn": []
      },
      "exported_utc": "2026-12-03T00:00:00Z"
    }
  }
}
```
- Atomic writes via `.tmp` + `os.replace`.
- Deduplication key: `slug` (existing slug in `windows_by_slug` is skipped cleanly unless `--verify-only`).

### 2.4 Python Script CLI Contracts
- `scripts/data_guard.py`: library + CLI (`--verify-pristine`, `--check-path <path>`). Exposes `resolve_data_path(subdir)`, `assert_not_holdout(path)`, `load_pristine_manifest()`, `validate_pristine_pool(verify_hashes=True)`.
- `scripts/data_clean_gate.py`: CLI (`--input <file|dir>`, `--campaign-dir <dir>`, `--strict-pristine`, `--json <out>`). Enforces `span == 300000`, `head <= 2250`, `tail <= 2250`, `line_gap <= 2250`, `complete`, `reached_expiry`, zero `FAIL_HEALTH`, `out_of_order == 0`, `partial_lines == 0`.
- `scripts/data_export_pristine.py`: CLI (`--source-dir <dir>` or `--capture <jsonl>`, `--source-origin <label>`, `--pristine-dir data/pristine`, `--quarantine-dir data/quarantine`, `--binary <poly-as>`, `--workers <N>`, `--dry-run`). Exits `0` on full success; non-zero on unexpected I/O or manifest corruption.
- `scripts/data_record_raw.py`: CLI (`--windows <N>`, `--sessions <M>`, `--gap-secs <S>`, `--out-dir data/raw`, `--quarantine-dir data/quarantine`). Records live captures into `data/raw/`, invokes `data_verify_raw.py`, and optionally chains `--export-pristine`.
- `scripts/data_verify_raw.py`: CLI (`--input <jsonl>` or `--raw-dir data/raw`, `--binary <poly-as>`, `--quarantine-dir data/quarantine`). Runs `poly-as feeds --replay`, monotonic/clock/health verification, and writes sidecar `.metadata.json` or quarantines failures.
- `scripts/data_inventory.py`: CLI (`--data-dir data`, `--json <out>`). Summarizes `data/raw/`, `data/pristine/`, `data/quarantine/` counts, UTC dates, and sizes without opening `data/holdout-sealed/`.
- `scripts/exp_paired_replay.py`, `scripts/exp_build_dataset.py`, `scripts/exp_window_verdict.py`, `scripts/exp_delta_attribution.py`, `scripts/exp_deep_dive.py` (+ `exp_deep_dive_template.html`): experiment scripts reading `data/pristine/` (or explicit `--capture` / `--campaign-dir`) and writing all outputs to `logs/`. Retain `"PMDATA_"` in `SENSITIVE_ENV_PREFIXES` as a local env-redaction guard.

---

## 3. Dependency Graph & Risk-First Task Breakdown

```text
T1 (Rust CLI data/raw + data/pristine defaults) ──┐
T2 (data_guard.py + data_clean_gate.py) ──────────┼──► T3 (data_export_pristine.py + replay parity) ──► T4 (data_record_raw / verify_raw / inventory) ──► T6 (Migrate 512w + Holdout isolation + Docs)
                                                  └──► T5 (exp_*.py rename + sweep-params.ps1) ────────────────────────────────────────────────────────► T6
```

### Task T1 — Rust CLI Default Paths (`data/raw` & `data/pristine`)
- **Size:** S | **Domain:** `[Backend/Logic]` | **Helper skill:** `test-driven-development`
- **Depends on:** None
- **Target files:**
  - `crates/cli/src/log_paths.rs`
  - `crates/cli/src/feeds_cmd.rs`
  - `crates/cli/src/main.rs`
- **Build:** Split `CAPTURES_DIR` into `RAW_DATA_DIR = "data/raw"` and `PRISTINE_DATA_DIR = "data/pristine"`. Point `feeds --discover` auto-capture at `RAW_DATA_DIR` and `resolve_replay_input` (`lifecycle`, `trace`) at `PRISTINE_DATA_DIR`. Update Clap help text and `log_paths::tests` / `main::tests`.
- **Verification:** `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test -p cli`.

### Task T2 — Guardrail & Clean-Gate Core (`data_guard.py`, `data_clean_gate.py`)
- **Size:** M | **Domain:** `[Backend/Logic]` | **Helper skill:** `test-driven-development`
- **Depends on:** None
- **Target files:**
  - `scripts/data_guard.py` (replaces `scripts/dev_dataset_guard.py`)
  - `scripts/test_data_guard.py`
  - `scripts/data_clean_gate.py` (replaces `scripts/replay_clean_gate.py`)
  - `scripts/test_data_clean_gate.py`
- **Build:**
  - `data_guard.py`: general `resolve_data_path`, Holdout stem/marker blocking (`#22`, `#24–#26`, `holdout-sealed/`), and `data/pristine/manifest.json` loader/validator. Keep legacy Dev manifest validation helper cleanly scoped (fixing the stale `logs/sweeps` local-file assumption in tests so CI/local pytest stays green).
  - `data_clean_gate.py`: evolve `replay_clean_gate.py` to support both capture-dir mode and standalone 1-window `.jsonl` mode, promoting `out_of_order == 0` and `partial_lines == 0` to hard failures while recording `max_book_silence_ms`.
- **Verification:** `pytest scripts/test_data_guard.py scripts/test_data_clean_gate.py` and `ruff check scripts/data_guard.py scripts/data_clean_gate.py scripts/test_data_guard.py scripts/test_data_clean_gate.py`.

> **Checkpoint 1 (after T1 + T2):** Rust CLI compiles/passes tests with `data/raw` & `data/pristine` defaults; Holdout guard and strict clean-gate pass unit tests cleanly.

### Task T3 — Standalone 1-Window Exporter & Replay Parity (`data_export_pristine.py`) — *Highest Risk*
- **Size:** L | **Domain:** `[Backend/Logic]` | **Helper skill:** `test-driven-development`
- **Depends on:** T1, T2
- **Target files:**
  - `scripts/data_export_pristine.py`
  - `scripts/test_data_export_pristine.py`
- **Build:**
  - Slice each gate-passing 300s window from a multi-window capture into `<YYYY-MM-DD>_<slug>_1w.jsonl` following the §2.2 wire contract (`market_discovered` on line 1, stamped `clock_sync` + `Ready` rows, book events capped at `expiry_ts_ms`, single non-book post-expiry settlement tick, rewritten 1-window `feeds_summary`).
  - Run `poly-as feeds --replay` and `data_clean_gate.py` on every `.tmp.jsonl` before atomic promotion into `data/pristine/` and atomic `manifest.json` update.
  - Deduplicate by `market_slug` (skip already-registered slugs without overwrite).
  - Quarantine failing windows cleanly with structured exclusion reasons.
  - Add synthetic unit tests plus an integration **replay parity test** running `poly-as lifecycle --source replay` on a multi-window fixture vs. its exported standalone 1-window files.
- **Verification:** `pytest scripts/test_data_export_pristine.py`, `ruff check scripts/data_export_pristine.py scripts/test_data_export_pristine.py`, and a live dry-run/export smoke test on 1 real 12-window capture (`01-12_01-04-08Z_1h53s_12w`).

### Task T4 — Capture Recording, Raw Verification & Inventory (`data_record_raw.py`, `data_verify_raw.py`, `data_inventory.py`)
- **Size:** M | **Domain:** `[Backend/Logic]` | **Helper skill:** `incremental-implementation`
- **Depends on:** T1, T2, T3
- **Target files:**
  - `scripts/data_record_raw.py`
  - `scripts/data_verify_raw.py`
  - `scripts/data_inventory.py` (replaces `scripts/inventory_captures_metadata.py`)
  - `scripts/test_data_record_and_verify.py`
  - `scripts/test_data_inventory.py`
- **Build:**
  - Extract recording (`record` → `data/raw/`, `.inprogress` lock, safe env stripping) and raw capture verification (`verify_capture_file` → sidecar metadata / `data/quarantine/`) out of monolithic `forward_test_pipeline.py` into focused stage scripts.
  - Optional `--export-pristine` flag on `data_record_raw.py` to run `raw → verified → clean → approved → pristine` end-to-end on every future recording session so new windows land straight in `data/pristine/`.
  - Update `data_inventory.py` to report `data/raw/`, `data/pristine/`, and `data/quarantine/` while strictly skipping `data/holdout-sealed/`.
- **Verification:** `pytest scripts/test_data_record_and_verify.py scripts/test_data_inventory.py` and `ruff check` on all touched files.

> **Checkpoint 2 (after T3 + T4):** End-to-end `data_record_raw → data_verify_raw → data_clean_gate → data_export_pristine` pipeline is implemented, tested, and verified on real capture samples.

### Task T5 — Experiment Scripts Rename & PowerShell Sweep Migration
- **Size:** M | **Domain:** `[Backend/Logic]` | **Helper skill:** `incremental-implementation`
- **Depends on:** T2, T4
- **Target files:**
  - `scripts/exp_paired_replay.py` (paired-replay + progress-report extracted from `forward_test_pipeline.py`; remove superseded `forward_test_pipeline.py`)
  - `scripts/exp_build_dataset.py` (from `build_paired_dataset.py`)
  - `scripts/exp_window_verdict.py` (from `forward_window_verdict.py`)
  - `scripts/exp_delta_attribution.py` (from `forward_delta_attribution.py`)
  - `scripts/exp_deep_dive.py` + `scripts/exp_deep_dive_template.html` (from `forward_deep_dive.py` + `forward_deep_dive_template.html`, generalized with neutral/data-driven `<h2>` titles, conditional Entry Gate section when `cand_entry_gate_evals == 0`, and `YYYY-MM-DD_<slug>_1w` date parsing)
  - `scripts/test_exp_*.py` (updated test imports)
  - `scripts/sweep-params.ps1`
  - `scripts/sweep-style.tests.ps1`
- **Build:**
  - Complete the `exp_*` naming migration and remove obsolete legacy script names (`forward_test_pipeline.py`, `replay_clean_gate.py`, `dev_dataset_guard.py`, `inventory_captures_metadata.py`, `build_paired_dataset.py`, `forward_window_verdict.py`, `forward_delta_attribution.py`, `forward_deep_dive.py`, `forward_deep_dive_template.html`) after zero-reference checks across `scripts/` and active docs. Preserve `"PMDATA_"` in `SENSITIVE_ENV_PREFIXES` inside `data_record_raw.py` / `exp_paired_replay.py`.
  - Update `scripts/sweep-params.ps1` to default to `data/pristine/` (with Git common-dir worktree fallback), accept 1-window `_1w.jsonl` files (`$MinWindows = 1` default for single-window pools), and adjust `-Quick` to pick a small chronological slice of pristine windows (e.g. `10` windows) instead of requiring `_5w.jsonl`.
- **Verification:** PowerShell AST check, `pwsh -NoProfile -File scripts/sweep-style.tests.ps1`, `pytest scripts`, `ruff check scripts/data_*.py scripts/exp_*.py scripts/test_data_*.py scripts/test_exp_*.py`.

### Task T6 — Corpus Migration (`512` Forward Windows + Holdout Isolation) & Documentation Sync
- **Size:** M | **Domain:** `[Docs]` + `[Backend/Logic]` | **Helper skill:** `documentation-and-adrs`
- **Depends on:** T3, T4, T5
- **Target files:**
  - Local untracked data (never committed): `data/pristine/` (`512` exported windows + `manifest.json`), `data/holdout-sealed/` (`#22`, `#24–#26` moved metadata-only), optional Dev `#1–#21` export if approved.
  - Tracked docs: `docs/README.md`, `docs/poly-as-cheatsheet.md`, `PROJECT_STATE.md`, `docs/forward-testing-smoke-test-and-collection-protocol.md`.
- **Build:**
  - Run `scripts/data_export_pristine.py` against `forward-campaign-fwd-20261128-cand-b-v1\logs\forward-testing\fwd-20261128-cand_b_v1` to populate `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\data\pristine\` with all approved 300s windows (`512` expected; verify exact count and `0` exclusions via `data_guard.py --verify-pristine`).
  - Move sealed Holdout `#22` and `#24–#26` from `logs/captures/` into `data/holdout-sealed/` using filesystem move only (never open/read/hash).
  - Run `poly-as lifecycle --source replay` (omitting `--input`) to confirm it auto-resolves `data/pristine/`, and `scripts/sweep-params.ps1 -Quick -SkipBuild` smoke check.
  - Update docs to reflect `data/raw → pristine`, the `data_*` / `exp_*` script names, and the migrated window count in `PROJECT_STATE.md`.
- **Verification:** Full `CONSTRAINTS.md` gate (`cargo fmt`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace`, PowerShell AST + `sweep-style.tests.ps1`, `pytest scripts`, `data_guard.py --verify-pristine`, `git status` confirming zero `data/` or `logs/` files staged).

> **Checkpoint 3 (after T5 + T6):** Full Rust, PowerShell, Python, and `data/pristine/` verification gates are green; `512` pristine 300s windows live flat in `data/pristine/` ready for any future backtest or sweep.
