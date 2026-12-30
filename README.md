# polymarket-as-rust

Pure-Rust, terminal-first Avellaneda-Stoikov dual-bid market maker for Polymarket 5-minute BTC UP/DOWN binary markets.

## Status

| Scope | Status | Notes |
| :--- | :--- | :--- |
| Phases 0–5 | Complete — tagged `phase-0-complete` through `phase-5-complete` | Core types, live feeds, math engine, FIFO paper simulator, risk/lifecycle actors, and execution modules. |
| Post-Phase-5 additions | Implemented on `main` | `DEFAULTS.json` calibration source and forward-testing pipeline. |
| Mainnet live execution | **Gated off / preview-only** | `poly-as exec --mode canary-live` is hard-gated off in `crates/cli/src/exec_cmd.rs`. `exec` dry-run uses synthetic books and ephemeral keys, and `RelayerClient::submit_merge` currently posts a `"calldataPreview"` payload rather than ABI-encoded signed relayer transactions. |

## Workspace Crates

- `crates/core-types` — Fixed-point monetary types (`MicroUsdc`, `SharesMicro`), `DEFAULTS.json` / env / secret config, Windows high-resolution clock, and HDR/JSONL telemetry.
- `crates/feeds` — Gamma market discovery, Binance Spot, and Polymarket CLOB WebSocket actors with lock-free `rtrb` rings.
- `crates/math-engine` — Zero-allocation quantitative math engine (Stations 1–6) and Binance lead-lag signal.
- `crates/paper-sim` — Event-driven FIFO queue-aware paper simulator, VWAP pair-merge ledger, and markout telemetry.
- `crates/risk-lifecycle` — 4-tier cost-basis risk limits, continuous hysteresis, circuit breakers, and 300s epoch lifecycle.
- `crates/execution` — EIP-712 order signing, L2 HMAC auth, CLOB REST/WS clients, heartbeats, and settlement preview.
- `crates/cli` — Unified `poly-as` CLI binary (`doctor`, `feeds`, `trace`, `lifecycle`, `exec`).

## Quick Start (PowerShell)

Requires Rust `1.89+` (`edition = "2024"`).

```powershell
# Enable tracked pre-commit hook once per clone
git config core.hooksPath .githooks

# Copy env template (never commit .env; non-secret defaults live in DEFAULTS.json)
Copy-Item .env.example .env

# Run workspace tests and PowerShell style tests
cargo test --workspace
pwsh -NoProfile -File scripts/sweep-style.tests.ps1

# Diagnostics and live feed capture
cargo run -p cli -- doctor
cargo run -p cli -- feeds --discover --duration 20s

# Replay a recorded feed capture and run parameter sweeps
cargo run -p cli -- lifecycle --source replay --input logs/captures/<file>.jsonl
pwsh -File scripts/sweep-params.ps1
```

See [docs/README.md](docs/README.md) for the full documentation index and [docs/operations/poly-as-cheatsheet.md](docs/operations/poly-as-cheatsheet.md) for every `poly-as` subcommand, flag, and default.

## Configuration & Defaults

- Repository root [`DEFAULTS.json`](DEFAULTS.json) is the single source of truth for non-secret engine and simulation defaults (embedded into `EngineConfig::default()` at compile time).
- `.env` and process environment variables override `DEFAULTS.json`; CLI flags override environment variables.

## Safety Notes

- `.env`, `.env.*` (except `.env.example`), `logs/`, `data/`, `*.jsonl`, `*.log`, and `/target/` are gitignored.
- Default configuration runs with `EXECUTION_MODE=paper` and `DRY_RUN=true`.
- Mainnet `poly-as exec --mode canary-live` is hard-gated off in this build (`crates/cli/src/exec_cmd.rs`), and `exec` dry-run never connects to live order or relayer endpoints.
- Live commands (`feeds --discover`, `trace --source live`, `lifecycle --source live`, `exec --mode canary-live`) run a host-clock drift preflight against exchange time before starting.
