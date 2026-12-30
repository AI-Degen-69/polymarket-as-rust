# Constraints

The written quality bar for this repo. These are non-negotiable gates; anything that weakens them fails review.

## Quality bars

### Rust

- **Formatting clean.** `cargo fmt --all -- --check` must pass.
- **Zero clippy warnings.** `cargo clippy --workspace --all-targets -- -D warnings` must pass. Workspace lints in `Cargo.toml` also deny `unwrap_used`, `expect_used`, `panic`, `todo`, `unimplemented`, `indexing_slicing`, and `unsafe_op_in_unsafe_fn` in non-test targets.
- **100% pass** on `cargo test --workspace`.
- **Zero skipped tests.** `#[ignore]` and test-level `#[cfg(feature = "...")]` skips stay out of `main`.

### PowerShell (`scripts/`)

- **PowerShell AST syntax clean.** Every `scripts/*.ps1` file must parse with zero errors under `[System.Management.Automation.Language.Parser]::ParseFile(...)`.
- **PowerShell style tests pass.** `pwsh -NoProfile -File scripts/sweep-style.tests.ps1` must pass.

### Data Pipeline & Python Scripts (`scripts/data_*.py`, `scripts/exp_*.py`)

- **Targeted unit tests pass.** `pytest` covering all `scripts/data_*.py` and `scripts/exp_*.py` modules must pass with zero skipped tests (build the CLI binary first with `cargo build -p cli` or `cargo test --workspace` so `poly-as` exists for replay-parity tests).
- **Ruff lint clean on pipeline modules.** `ruff check` must pass with zero errors on every new or modified `scripts/data_*.py` and `scripts/exp_*.py` file.
- **Zero Holdout leakage.** Sealed Holdout captures (`#22`, `#24–#26`, stems and timestamp markers) must never be opened, hashed, replayed, or exported into `data/pristine/`.
- **Pristine export invariant.** Every exported file in `data/pristine/` must pass `poly-as feeds --replay` (exit `0`, zero monotonicity violations, uncrossed EOF books) and `scripts/data_clean_gate.py` (`0` failures, `out_of_order == 0`, `partial_lines == 0`) before being registered in `data/pristine/manifest.json`.
- **Pristine gate values are recomputable.** `python scripts/data_verify_gates.py` must exit `0`. It re-reads every registered tape and diffs all six gate fields against `data/pristine/manifest.json`. A recorded value that sits inside the bounds but does not match the tape fails this check. `data_guard.py --verify-pristine` cannot catch such a value, because it only hashes files and bounds-checks the recorded numbers.
- **Pristine immutability invariant.** Exported `*_1w.jsonl` files in `data/pristine/` and `data/pristine-15m/` are sealed read-only on export (`seal_files=True` by default, with Windows NTFS delete/write Deny ACLs via `data_guard.seal_pristine_dir` / `seal_pristine_file`). `write_manifest_atomic` rejects overwrites to existing slug entries, `export_capture` refuses to overwrite existing `*_1w.jsonl` files, and pools are managed by `scripts/protect-pristine.ps1`.
- **No new external dependencies.** Zero new Cargo crates or third-party Python packages without explicit owner approval (stdlib-only Python for `data_*` / `exp_*` runtime scripts).
- **No strategy or calibration drift.** Pipeline work must not alter `DEFAULTS.json` or Avellaneda-Stoikov / paper-simulator behavior.

### Prohibited files and artifacts

- **Zero secrets or runtime data commits.** Never stage or commit `.env`, `.env.*` (except `.env.example`), API keys, private keys, `logs/`, `data/`, `*.jsonl`, or `*.log`.

## Enforcement matrix

| Gate | `.githooks/pre-commit` | `.github/workflows/ci.yml` | Manual verification |
| :--- | :--- | :--- | :--- |
| `cargo fmt --all -- --check` | **Enforced** | **Enforced** (unless docs-only PR) | Required before commit |
| `cargo clippy --workspace --all-targets -- -D warnings` | Not run | **Enforced** (unless docs-only PR) | Required before commit (except docs-only) |
| `cargo test --workspace` | Not run | **Enforced** (unless docs-only PR) | Required before commit (except docs-only) |
| Zero `#[ignore]` / feature-skipped tests | Not checked | Not checked | **Manual review required** |
| PowerShell AST syntax (`scripts/*.ps1`) | Not run | **Enforced** (unless docs-only PR) | Required when editing `scripts/*.ps1` |
| `pwsh -NoProfile -File scripts/sweep-style.tests.ps1` | Not run | **Enforced** (unless docs-only PR) | Required when editing `scripts/*.ps1` |
| `python scripts/data_verify_gates.py` (exit `0`) | Not run | Not run | **Required** after any `data_clean_gate.py` change, verifier change, or `data/pristine/manifest.json` write (about `6` min at `4` workers) |
| Prohibited files (`.env`, `logs/`) | **Enforced** (regex `^(.*/)?\.env$\|^logs/`) | Not checked | **Manual diff review required** |
| Prohibited files (`.env.*`, `data/`, `*.jsonl`, `*.log`, secret content) | Not checked by hook regex | Not checked | **Manual diff review required** |
| Personal absolute paths (`C:\Users\<user>\`, `/Users/<user>/`) | **Enforced** (added lines only) | Not checked | **Manual diff review required** |
| Docs/scripts layout and index-link hygiene | Not run | **Enforced** (`python-guard` job) | Required when adding or moving docs/scripts |

> Note: `.github/workflows/ci.yml` skips the `rust-windows` job (both Rust and PowerShell checks) when a PR modifies only `*.md`, `docs/**`, or `tournament/**` (via the `changes` job filter).

## Hook activation

Enable the tracked pre-commit hook once per clone:

```powershell
git config core.hooksPath .githooks
```

## Rules

- Do not lower, relax, or annotate around these bars.
- Do not bypass hooks with `--no-verify`.
- A bar that cannot be met is a reason to stop and ask, not to silently weaken the gate.
