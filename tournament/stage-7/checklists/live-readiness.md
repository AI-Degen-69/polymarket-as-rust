# Stage 7 Live-Readiness Checklist

- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Binary pinned, host gates pending.
- **Binary SHA-256:** `326f8c92749999613957d8ced9a350da11a1b0e8491e31d20b89a73bf778b51a` (see [../reports/live-paper.md](../reports/live-paper.md))

## Pre-flight (before the first gated live window)

- [x] Fresh `x86_64-unknown-linux-gnu` release binary built from the Stage 7 commit, SHA-256 pinned in `reports/live-paper.md`. (Superseded `aarch64` pin kept as history in the same report.)
- [x] Host up on AWS `eu-west-1`: Ubuntu 24.04 `x86_64`, `c7i.large`, `chrony` synchronized (offset `11ns`), custom SSH port `29417`, port `22` closed, IMDSv2 required, encrypted `gp3` root. Dedicated `gp3 >= 800 GiB` capture volume: `[ ]` not yet attached (added before the campaign).
- [x] `S7_EXEC_DRY_RUN`: `poly-as exec --mode dry-run --duration 60s` exits `0`, signing `P50 <= 100us`, `P99 <= 500us`, `0` violations. Measured `P50 = 67us` and `P99 = 79.487 / 79.487 / 80.063us` on three consecutive runs (`1002` signing samples each).
- [x] `S7_WIRE_LATENCY`: `24h` probe, REST and WS `p95 <= 100ms`, `|clock offset| < 1000ms` at start and end. Measured REST `p95 = 26.883ms`, WS `PING/PONG p95 = 81.894ms`, end offset `+0.0032ms`, `292` clean WS reconnects. A no-parse control probe gave WS `p95 = 69.975ms`, so the parse loop cost `~12ms` of the tail and did not decide the gate. Raw evidence: `reports/live-paper.md` §`S7_WIRE_LATENCY`.
- [ ] Fresh capture hygiene: clean `git status`, empty raw output directory, fresh `--kelly-state` and `--jsonl` paths, manifest refuses overwrite.

## Gated campaign (`46-b`, single shot)

- [ ] Raw capture alongside (four `24h` sessions, `--source-origin stage7-live-lead`).
- [ ] Exact `46-b` command from PLAN §2, full `345600s`, no peeking for stopping decisions.
- [ ] Shutdown artifacts `<jsonl>.manifest.json` + `<jsonl>.finalization.json` present, SHA-256 recorded.
- [ ] Pristine export, log sync, `data_guard.py` checks recorded.

## Post-run gates (zero waiver)

- [ ] `S7_LIVE_SESSION`: `windows_complete >= 1151`, `session_valid`, `0` flatten/recon/breaker errors.
- [ ] `S7_POOLED_CONFIRM`: `BLOCK_CI95_LO_USD_W > $0/w` on Stage 6 `321w` + live complete windows.
- [ ] `S7_FILL_AUDIT`: live-vs-replay `fill_ratio` audit in `reports/fill-ratio-audit.md`.
