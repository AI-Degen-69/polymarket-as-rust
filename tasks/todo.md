# Todo — `data/raw → pristine` Window Pipeline

Branch: `docs/plan-data-pristine-pipeline` | Base: `origin/main` (`9cd4c55`)

- [x] **T1:** Update Rust CLI defaults (`RAW_DATA_DIR = "data/raw"`, `PRISTINE_DATA_DIR = "data/pristine"`) in `crates/cli/src/{log_paths.rs,feeds_cmd.rs,main.rs}` and unit tests.
- [x] **T2:** Build `scripts/data_guard.py` and `scripts/data_clean_gate.py` (with `out_of_order == 0` & `partial_lines == 0` hard gates + `max_book_silence_ms` recorded) + unit tests.
- [x] **T3:** Build `scripts/data_export_pristine.py` (standalone 1-window `.jsonl` slicer honoring `time_anchor`, EOF uncrossed book, and `feeds_summary` invariants + slug dedup + `manifest.json`) and replay parity tests.
- [x] **T4:** Extract `scripts/data_record_raw.py`, `scripts/data_verify_raw.py`, and `scripts/data_inventory.py` targeting `data/raw/` and `data/quarantine/` + unit tests.
- [x] **T5:** Migrate experiment scripts to `scripts/exp_*.py` (including generalized `exp_deep_dive.py` + `exp_deep_dive_template.html`), remove superseded legacy script names, and update `scripts/sweep-params.ps1` + `scripts/sweep-style.tests.ps1` to read 1-window files from `data/pristine/`.
- [x] **T6:** Export the `512` approved forward windows into `data/pristine/`, move sealed Holdout `#22`/`#24–#26` into `data/holdout-sealed/`, update docs, and run full `CONSTRAINTS.md` verification gates.
