# Stage 7 Live-Readiness Checklist

- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Binary pinned, host gates pending.
- **Binary SHA-256:** `1eccf126491750ecfaf4a6916f4caae964646ad06a82e25c2457ed48aff3f1c8` (see [../reports/live-paper.md](../reports/live-paper.md))

## Pre-flight (before the first gated live window)

- [x] Fresh `aarch64-unknown-linux-gnu.2.39` release binary built from the Stage 7 commit, SHA-256 pinned in `reports/live-paper.md`.
- [ ] Host up on AWS `eu-west-1`: Ubuntu 24.04 ARM64, `t4g.medium` or larger, dedicated `gp3 >= 800 GiB`, `chrony` synchronized (offset `< 1ms`), custom SSH port `29417`, port `22` closed.
- [ ] `S7_EXEC_DRY_RUN`: `poly-as exec --mode dry-run --duration 60s` exits `0`, signing `P50 <= 100us`, `P99 <= 500us`, `0` violations.
- [ ] `S7_WIRE_LATENCY`: `24h` probe, REST and WS `p95 <= 100ms`, `|clock offset| < 1000ms` at start and end.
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
