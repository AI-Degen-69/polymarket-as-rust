# `poly-as` Command Cheatsheet

Polymarket 5-Minute BTC Avellaneda–Stoikov HFT Bot (terminal CLI).

## Global

```powershell
# Top-level help, version, and per-command help
poly-as --help
poly-as --version
poly-as <command> --help

# Global flag (any position)
# --color auto|always|never  (ANSI terminal color)
```

Non-secret engine and simulation defaults come from root [`DEFAULTS.json`](../../DEFAULTS.json) (embedded at compile time). All subcommands read `.env` (if present) and validated process env; see [`.env.example`](../../.env.example) for env keys. CLI flags override env values, which override `DEFAULTS.json`.

**Host-clock preflight:** Live commands (`feeds --discover`, `trace --source live`, `lifecycle --source live`, and `exec --mode canary-live`) automatically verify local clock drift against exchange time (`CLOCK_DRIFT_MAX_MS`, default `1000ms`) and check the Windows `w32time` service before starting; offline replay and `doctor` skip this check.

---

## Quick start by intent

| What you want | Command |
|---|---|
| Sanity-check the environment | `poly-as doctor` |
| Capture live feed data (record) | `poly-as feeds --discover --windows 2` |
| Record, verify, clean & export pristine | `python -u scripts/data_record_raw.py --export-pristine` |
| Replay recorded data | `poly-as feeds --replay data/pristine/<file>.jsonl` |
| Watch math-engine ticks | `poly-as trace --source replay --input <file>.jsonl` |
| Compare configs / performance sweep | `pwsh -File scripts/sweep-params.ps1` (see below) |
| Full risk/lifecycle epoch | `poly-as lifecycle --source sim-epoch` |
| Verify signing + settlement preview | `poly-as exec` |

### Checking config performance
The canonical way to measure a config's performance is the offline sweep wrapper, which drives `lifecycle --source replay` over recorded captures and ranks by **NetPnL**:

```powershell
pwsh -File scripts/sweep-params.ps1                                  # latest capture
pwsh -File scripts/sweep-params.ps1 -InputPath data/pristine/<file>.jsonl
pwsh -File scripts/sweep-params.ps1 -AllCaptures -Gammas 0.25
```

For a single replay of the current default config:

```powershell
poly-as lifecycle --source replay --input data/pristine/<file>.jsonl
```

---

## Phase 0 — Diagnostics

### `doctor`
Verify Windows clock resolution, fixed-point wire math, config redaction, JSONL telemetry.

```powershell
poly-as doctor [--jsonl PATH]
```

Log default: `logs/doctor/<DD-MM_HH-MM-SSZ>.jsonl`.

---

## Phase 1 — Feeds

### `feeds`
Live Gamma/CLOB discovery, Binance Spot & Polymarket WS streams, or offline replay.

```powershell
# Live capture (one 5-min window, N windows, or 15-min windows)
poly-as feeds --discover
poly-as feeds --discover --windows 2
poly-as feeds --discover --interval 15m --windows 4
poly-as feeds --discover --duration 60s
poly-as feeds --discover --allow-mid-window

# Offline replay
poly-as feeds --replay data/pristine/<file>.jsonl
poly-as feeds --replay data/pristine/<file>.jsonl --replay-out report.jsonl
```

Flags:

| Flag | Meaning |
|---|---|
| `--discover` | Discover active BTC market and stream live feeds |
| `--interval <5m\|15m>` | Market epoch interval for `--discover` (default `5m`) |
| `--duration <20s\|500ms\|1m>` | Live capture duration (default `20s`; conflicts with `--windows`) |
| `--windows N` | Capture `N` full windows, stop cleanly at window end (conflicts with `--duration`) |
| `--allow-mid-window` | Start mid-window instead of waiting for a fresh boundary |
| `--replay PATH` | Replay a recorded JSONL feed log offline |
| `--replay-out PATH` | Separate report path for `--replay` (never overwrites input) |
| `--jsonl PATH` | Output telemetry path |

Capture default: `data/raw/<stamp>_<dur>.inprogress.jsonl` (renamed on clean close).

---

## Phase 2 — Math engine tracer

### `trace`
Stream live or replayed ticks through Stations 1–6.

```powershell
poly-as trace --source replay --input data/pristine/<file>.jsonl
poly-as trace --source live --ticks 25 --inventory 0
```

Flags:

| Flag | Meaning |
|---|---|
| `--source live\|replay` | Feed source (default `live`) |
| `--input PATH` | Input JSONL for `--source replay` (default: newest capture) |
| `--sg-mode causal\|symmetric` | Station 1 Savitzky–Golay mode (default `causal`) |
| `--kappa-mode normalized\|log-slope` | Station 3 liquidity-decay estimator (default `normalized`) |
| `--variance-mode binary-cara\|library-strict` | Station 2/5 variance mode (default `binary-cara`) |
| `--ticks N` | Post-warmup 100ms evaluation ticks to print/record (default `25`) |
| `--inventory Q` | Simulated net UP–DOWN share inventory (default `0`) |
| Math overrides | See the shared table below |
| `--jsonl PATH` | Output telemetry path |

Log default: `logs/trace/<DD-MM_HH-MM-SSZ>.jsonl`.

---

## Phase 4 — Risk & lifecycle actor pipeline

### `lifecycle`
Run a deterministic 300s epoch, live feeds, or offline replay (legacy live JSONL or `CanonicalEvent` `5m`/`15m`/`1h` JSONL) with 4-tier risk limits.

```powershell
poly-as lifecycle --source sim-epoch
poly-as lifecycle --source replay --input data/pristine/<file>.jsonl
poly-as lifecycle --source live --duration 90s --inject-fault tier4
```

Flags:

| Flag | Meaning |
|---|---|
| `--source live\|sim-epoch\|replay` | Source mode (default `sim-epoch`) |
| `--display stream\|raw` | `stream` = events + heartbeats; `raw` = 10 Hz tick lines (default `stream`) |
| `--verbose-latency` | Print every latency row, disabling the 10s nominal health-check throttle (default `false`) |
| `--input PATH` | Input JSONL for `--source replay` (default: newest window in `data/pristine/`) |
| `--duration <60s\|90s\|300s>` | Live run duration (default `90s`) |
| `--allow-mid-window` | Start `--source live` mid-window |
| `--fast-forward` | Fast-forward the virtual clock in `sim-epoch` mode |
| `--inject-fault <none\|stale\|tier4\|tick-change\|disconnect>` | Adversarial fault injection (default `none`; alias `--fault`) |
| `--v-max USD` | Max position capital (default from `DEFAULTS.json`: `$50`) |
| `--base-size shares` | Base order size in shares (default from `DEFAULTS.json`: `20`) |
| `--latency-ms` | Simulated wire place/cancel latency, applied to both placement and cancel (default `40ms`) |
| `--queue-decay conservative\|optimistic` | FIFO queue decay policy (default from `DEFAULTS.json`: `conservative`) |
| `--pin-pricing-core N` | Pin Pricing actor OS thread to CPU core N |
| `--pin-risk-core N` | Pin Risk actor OS thread to CPU core N |
| Math overrides | See the shared table below |
| `--jsonl PATH` | Output telemetry path |

Log default: `logs/lifecycle/<DD-MM_HH-MM-SSZ>.jsonl`.

---

## Phase 5 — Execution tracer

### `exec`
EIP-712 signing, synthetic dry-run dispatch, and settlement preview. Read-only using synthetic books and ephemeral keys; **never places a live order or connects to live CLOB/relayer order endpoints in this build**.

```powershell
poly-as exec                                                        # dry-run default
poly-as exec --mode dry-run --duration 60s
# Canary-live is hard-gated off: refused unless all latches pass, and still refused in this build.
poly-as exec --mode canary-live --confirm-live-capital --canary-max-usd 10
```

Flags:

| Flag | Meaning |
|---|---|
| `--mode dry-run\|canary-live` | Execution safety mode (default `dry-run`; `canary-live` is hard-gated off) |
| `--confirm-live-capital` | Explicit live-capital acknowledgement (required for `canary-live`) |
| `--canary-max-usd N` | Canary dollar cap (enforced `<= 25`; default `10`) |
| `--duration <60s>` | Dry-run trace duration (default `60s`) |
| `--jsonl PATH` | Output telemetry path |

Log default: `logs/exec/<DD-MM_HH-MM-SSZ>.jsonl`.

---

## Shared math overrides (trace / lifecycle)

Defaults shown match [`DEFAULTS.json`](../../DEFAULTS.json), [`.env.example`](../../.env.example), and `EngineConfig::default()`.

| Flag | Default | Notes |
|---|---|---|
| `--gamma <f64>` | `0.12` | CARA risk aversion `USD^-1` |
| `--max-combined-bid-micro <u64>` | `980000` | Max UP+DOWN bid sum (micro-USDC, `<= 990000`) |
| `--include-variance-spread <bool>` | `true` | Include `gamma * V_rem` variance term in Station 4 |
| `--min-spread-ticks <1\|2>` | `1` | Minimum spread floor in ticks |
| `--fee-spread-floor <bool>` | `false` | Enforce taker-fee spread floor (auto-disabled at `1` tick unless set) |
| `--max-cross-tick-loss-micro <n\|off\|none>` | `80000` | Cross-tick pair-loss cap; `0` enforces `cost_old + bid_new <= max_combined_bid_micro` |
| `--max-entry-prob <p\|off\|none>` | `0.80` | Extreme-probability entry guard in `(0.5, 1.0)` |
| `--max-entry-price <p\|off\|none>` | `0.65` | Upper-only favorite entry price cap in `(0.0, 1.0)` |
| `--lead-lag-threshold <f64>` | `0.015` | Binance lead-lag `\|delta_p_star\|` cancel threshold |
| `--lead-lag-window-ms <u64>` | `1000` | Rolling lookback window (`0` or `50..=6000` ms) |
| `--lead-lag-cooldown-ms <u64>` | `1000` | Per-side cancel cooldown (`0..=10000` ms) |
| `--lead-lag-directional <bool>` | `true` | Cancel only the endangered leg |
| `--hedge-skew-mult <f64>` | `1.0` | Asymmetric reducing-leg skew multiplier in `[0.0, 1.0]` |
| `--cap-tier1-hedge <bool>` | `true` | Cap Tier-1 reducing-leg size to `\|Delta_q\|` when `\|Delta_q\| >= 1` |
| `--tier1-hedge-trigger-price <p\|off\|none>` | `off` | Opposing-ask trigger in `(0.0, 1.0)` unlocking Tier-1/Tier-2 passive 1:1 deficit override (requires `--cap-tier1-hedge true`) |
| `--entry-open-delay-secs <u64>` | `15` | Seconds after epoch open during which fresh Leg-1 entries are skipped (`0` disables) |
| `--entry-cutoff-secs <u64\|off\|none>` | `120` | Elapsed seconds after epoch open at which fresh Leg-1 entries stop (`1..=300` or `off`) |

---

## Data pipeline (`raw` → `pristine`)

Run all commands below from the repository root (`C:\Users\Tiger\projects\ai-trading\polymarket-as-rust`).

```powershell
# 1 session (12 windows = 1h): live capture -> raw verify -> clean gate -> pristine export
python -u scripts/data_record_raw.py --export-pristine

# 15m recording (4 windows = 1h) into isolated data/raw-15m/ and data/pristine-15m/
python -u scripts/data_record_raw.py --interval 15m --windows 4 --sessions 2 --export-pristine

# Multi-session (e.g. 2 sessions = 24w, or 6 sessions = 72w) with 15s gap
python -u scripts/data_record_raw.py --windows 12 --sessions 2 --gap-secs 15 --export-pristine --source-origin live-workload-20261203

# Manual stage & maintenance commands
python -u scripts/data_verify_raw.py
python -u scripts/data_clean_gate.py --input data/raw/<capture>.jsonl --verbose
python -u scripts/data_export_pristine.py --capture data/raw/<capture>.jsonl [--dry-run] [--delete-raw]
python scripts/data_guard.py --verify-pristine
python scripts/data_verify_gates.py
python scripts/data_inventory.py
```

**4-stage flow:** `1. Live Capture` (`data/raw/*.inprogress.jsonl`) → `2. Raw Verify` (`poly-as feeds --replay`, line/monotonicity scan, SHA-256 sidecar) → `3. Clean Gate` (300s edge/gap/health checks, explicit exclusion reasons) → `4. Pristine Export` (1-window `<YYYY-MM-DD>_<slug>_1w.jsonl` files + atomic `data/pristine/manifest.json`). `data/holdout-sealed/` is hard-blocked by `data_guard.py`.

| Flag (`data_record_raw.py`) | Default | Notes |
|---|---|---|
| `--interval <5m\|15m>` | `5m` | Epoch interval; `15m` isolates into `data/raw-15m/`, `data/quarantine-15m/`, `data/pristine-15m/` |
| `--windows N` | `12` (`5m`) / `4` (`15m`) | Windows per session |
| `--sessions N` | `1` | Sequential sessions per run |
| `--gap-secs N` | `0` | Cooldown seconds between sessions |
| `--export-pristine` | `false` | Enables Stages 3–4 (Clean Gate + Pristine Export) |
| `--keep-raw` | `false` | Keep raw capture + `.metadata.json` in `--out-dir` after `--export-pristine` (default auto-deletes verified raw files) |
| `--source-origin STR` | `live-record-raw` | Origin tag recorded in `data/pristine/manifest.json` |
| `--binary PATH` | auto | Auto-resolves `target/release/poly-as.exe` first |
| `--color auto\|always\|never` | `auto` | Themed ANSI + Unicode output (respects `NO_COLOR`; use `always` when piping) |

### Recomputing the pristine gate values

`data_guard.py --verify-pristine` hashes each file and checks that the recorded gate values sit inside the pristine bounds. It never reads a tape, so a wrong but plausible summary still passes. `scripts/data_verify_gates.py` re-runs `data_clean_gate.scan()` on every registered file and diffs the six recorded fields.

```powershell
python scripts/data_verify_gates.py
python scripts/data_verify_gates.py --json
python scripts/data_verify_gates.py --workers 4 --no-progress
```

| Exit | Meaning |
|---|---|
| `0` | Every window matches `manifest.json`. |
| `1` | A window disagrees. Each mismatch prints the slug, field, recorded value, and recomputed value. |
| `2` | A manifest or tape read failed. |

Fields recomputed: `out_of_order`, `partial_lines`, `head_ms`, `tail_ms`, `max_line_gap_ms`, `max_book_silence_ms`.

It proves three things beyond the guard:

- Each value is what the tape produces, not merely inside the bound.
- The recomputation calls the same `scan()` the exporter ran, so the definition cannot drift.
- A manifest edited after export is caught.

It does not re-run `poly-as feeds --replay`, re-hash files, or recompute `warn`.

Cost: the `769`-window pool reads `67.5` GB and takes about `6` minutes with `4` workers.

---

## Default log paths

| Feature | Default path |
|---|---|
| doctor | `logs/doctor/<stamp>.jsonl` |
| feeds (capture) | `data/raw/<stamp>_<dur>.inprogress.jsonl` |
| trace | `logs/trace/<stamp>.jsonl` |
| lifecycle | `logs/lifecycle/<stamp>.jsonl` |
| exec | `logs/exec/<stamp>.jsonl` |
| sweeps | `logs/sweeps/<stamp>_<N>runs_<capture>` (per-run `summary.txt`) |

`<stamp>` = UTC `DD-MM_HH-MM-SSZ`.

---

## Safety notes

- **`exec`** is dry-run only using synthetic books and ephemeral keys. `canary-live` is hard-gated off in this build (refused even with all latches passed).
- **`lifecycle --source sim-epoch`** and **`--source replay`** never touch real capital.
- Secrets (private keys, API keys) live only in `.env`; never commit them. `.env.example` documents every key with no secrets.
