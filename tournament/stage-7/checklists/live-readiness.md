# Stage 7 Live-Readiness Checklist

- **Status:** `RUNNING (launched 2026-12-20T02:30Z)`. Binary pinned, host gates passed. Two earlier launch attempts were invalidated and deleted; one full run is in flight.
- **Binary SHA-256:** `ea3bb4d861f3a054d16de913cca9146f53b376da2863e7b70cb62ae5601c4b26` (see [../reports/live-paper.md](../reports/live-paper.md))

## Pre-flight (before the first gated live window)

- [x] Fresh `x86_64-unknown-linux-gnu` release binary built from the Stage 7 commit, SHA-256 pinned in `reports/live-paper.md`. Re-pinned `2026-12-19` pre-run (`ea3bb4d8…4b26`, includes the planned-rollover breaker fix, PR #334). Superseded `aarch64` and first `x86_64` pins kept as history in the same report.
- [x] Host up on AWS `eu-west-1`: Ubuntu 24.04 `x86_64`, `c7i.large`, `chrony` synchronized (offset `11ns`), custom SSH port `29417`, port `22` closed, IMDSv2 required, encrypted `gp3` root. Dedicated `gp3 >= 800 GiB` capture volume: attached as `/data/raw-stage7` (`nvme1n1`, ext4, `746 GiB` free at launch).
- [x] `S7_EXEC_DRY_RUN`: `poly-as exec --mode dry-run --duration 60s` exits `0`, signing `P50 <= 100us`, `P99 <= 500us`, `0` violations. Measured `P50 = 67us` and `P99 = 79.487 / 79.487 / 80.063us` on three consecutive runs (`1002` signing samples each).
- [x] `S7_WIRE_LATENCY`: `24h` probe, REST and WS `p95 <= 100ms`, `|clock offset| < 1000ms` at start and end. Measured REST `p95 = 26.883ms`, WS `PING/PONG p95 = 81.894ms`, end offset `+0.0032ms`, `292` clean WS reconnects. A no-parse control probe gave WS `p95 = 69.975ms`, so the parse loop cost `~12ms` of the tail and did not decide the gate. Raw evidence: `reports/live-paper.md` §`S7_WIRE_LATENCY`.
- [x] Planned-rollover breaker fix (PR #334): live smoke `1800s` on the re-pinned binary gave `6 / 6` epoch rollovers, `Breaker ticks = 0`, `Disconnects = 0`, `Feed stale = 0`, `Flatten failures = 0`, `session_valid = true`.
- [x] Process isolation: both processes run as `systemd --user` units (`stage7-live`, `stage7-capture`) with `Linger=yes` and `Restart=no`, not in an SSH-tied session.
- [x] Fresh capture hygiene: clean clone at `8414ca4` (`git_dirty: false`), empty `/data/raw-stage7`, fresh `--kelly-state` and `--jsonl` paths, manifest written `02:30:00Z`. Both earlier attempts were invalidated and their files deleted (see [../reports/live-paper.md](../reports/live-paper.md)).

## Gated campaign (`46-b`, single shot)

- [ ] Raw capture alongside (four `24h` sessions, `--source-origin stage7-live-lead`). Started `02:28:24Z`; session 1 in progress (`Win 9/288` at `03:13Z`).
- [ ] Exact `46-b` command from PLAN §2, full `345600s`, no peeking for stopping decisions. Running since `02:30:00Z`; `8` complete windows at `03:13Z`.
- [ ] Shutdown artifacts `<jsonl>.manifest.json` + `<jsonl>.finalization.json` present, SHA-256 recorded.
- [ ] Pristine export, log sync, `data_guard.py` checks recorded.

## Post-run gates (zero waiver)

- [ ] `S7_LIVE_SESSION`: `windows_complete >= 1151`, `session_valid`, `0` flatten/recon/breaker errors.
- [ ] `S7_POOLED_CONFIRM`: `BLOCK_CI95_LO_USD_W > $0/w` on Stage 6 `321w` + live complete windows.
- [ ] `S7_FILL_AUDIT`: live-vs-replay `fill_ratio` audit in `reports/fill-ratio-audit.md`.
