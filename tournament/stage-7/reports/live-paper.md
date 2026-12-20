# Stage 7 Live Paper — Binary Pin & Readiness Record

- **Date:** `2026-12-18`
- **Status:** `RUNNING (launched 2026-12-20T02:30Z)`. Binary re-pinned pre-run (2026-12-19, rollover fix). Host gates `S7_EXEC_DRY_RUN` and `S7_WIRE_LATENCY` passed. Full `345600s` `46-b` run in flight, ends `2026-12-24T02:30Z`.
- **Lead:** `46-b` (permanent candidate ID, no new block/config IDs)

## Binary Pin (Step 2)

| Field | Value |
| :--- | :--- |
| Target triple | `x86_64-unknown-linux-gnu` |
| Binary SHA-256 | `ea3bb4d861f3a054d16de913cca9146f53b376da2863e7b70cb62ae5601c4b26` |
| Size (bytes) | `8912040` |
| Machine | `62` (`x86-64`) |
| Source commit | `8414ca4` (rollover fix, PR #334, merged as `ac90551` on `main` with identical tree) |
| Format check | `ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), dynamically linked, interpreter /lib64/ld-linux-x86-64.so.2, for GNU/Linux 2.0.0, stripped` (WSL `file`; `sha256sum` identical on Windows and on the host: `ea3bb4d8…4b26`) |
| Max GLIBC symbol needed | `GLIBC_2.30` (`objdump -T`; Ubuntu 24.04 `x86_64` ships glibc 2.39, so the target fits the host) |
| Build command | `cargo zigbuild --release --target x86_64-unknown-linux-gnu -p cli` (zig 0.17.1 via `ziglang`) |
| Verification before build | `cargo fmt --all -- --check` clean, `cargo clippy --workspace --all-targets -- -D warnings` clean, `cargo test --workspace` `358` passed / `0` failed / `0` ignored. GitHub Actions on PR #334 green (`Format, Clippy & Test (Windows)` pass). |

**Rule:** do not rebuild or upgrade this binary during the campaign. If the binary must change, record a new pin here before the first live window.

**Pre-run re-pin (2026-12-19):** the first x86 pin `326f8c92749999613957d8ced9a350da11a1b0e8491e31d20b89a73bf778b51a` (`8906344` bytes) is **superseded**. It carried the planned-rollover breaker fault below. No strategy parameter, candidate ID, window, duration, threshold, or gate rule changed.

**Not yet verified:** the dedicated `800 GiB` capture volume (`vol-0d00ccd093c616c25`, `eu-west-1b`) is attached at `/data/raw-stage7`.

**Host amendment (2026-12-18, pre-run):** the first host was Ubuntu 24.04 ARM64 `t4g.medium` with auto-created `aarch64` binary `1eccf126…f1c8` (`7958960` bytes). That host failed `S7_EXEC_DRY_RUN` at `P50 = 249us` (four runs, stable, also with CPU credits set to `unlimited`) against the `100us` budget. Host and binary were then replaced by `c7i.large` + the `x86_64` binary. `S7_EXEC_DRY_RUN` on the new host: exit `0`, three consecutive runs, `P50 = 67us`, `P99 = 79.487 / 79.487 / 80.063us`, `1002` signing samples. The ARM pin is superseded, kept here as history only.

## Planned Rollover Breaker Fix (2026-12-19, pre-run)

- **Symptom:** a `600s` live smoke on the old x86 pin produced `Breaker ticks = 1`, `Disconnects = 0`. The trip fired at `19:40:00.396Z`, exactly at the `300s` window boundary, and cleared by `.496Z`.
- **Root cause:** the rollover command does not disconnect. `apply_rollover` sends `unsubscribe` and `subscribe` on the same socket, then `on_command` always called `resync_rest_books`, which emitted `FeedHealthEvent::ResyncingRest` and reset `ready_emitted`. The risk lifecycle maps `ResyncingRest` to `on_feed_resyncing` and arms the breaker as `PolymarketFeedDisconnected` until the REST resync returns.
- **Impact if unfixed:** one breaker trip per window, about `1,152` in four days, which fails the `breaker_trips == 0` requirement of `S7_LIVE_SESSION`.
- **Fix (PR #334, `8414ca4`):** `resync_rest_books(..., planned_rollover: bool)`. The planned rollover path refreshes both books from REST without emitting `ResyncingRest` and without clearing `ready_emitted`, so a healthy stream stays `Ready` and emits no duplicate `Ready`. Reconnect, sustained-cross, watchdog-cross, and invalid-snapshot paths still pass `false` and emit the fault. New assertion in `clob_rollover_acknowledges_and_stamps_new_epoch_events` fails on the old call path with `["connected", "ready", "resyncing_rest", "ready"]` and passes on the fix.
- **Verification on the new binary:**
  - `S7_EXEC_DRY_RUN` re-check: three `exec --mode dry-run` runs exit `0`, `P50 = 66us`, `P99 = 79.167 / 78.271 / 77.631us`.
  - Live smoke `1800s` on `c7i.large` (`20:20:00Z → 20:50:00Z`, `~/stage7/rollfix-smoke/`): `7` windows started, `6` complete, `6 / 6` epoch rollovers. `Breaker ticks = 0`, `Disconnects = 0`, `Feed stale = 0`, `Flatten failures = 0`, `Out-of-order = 18,413`, `session_valid = true`, reconciliation diff `0us`, Net P&L `+$1.94`. No `[BREAKER]` line in the log.

## Readiness Gates (in order)

1. `S7_EXEC_DRY_RUN` — **PASSED** (2026-12-19). `poly-as exec --mode dry-run` on the x86 host, exit `0`, three runs, `P50 = 67us`, `P99 = 79.487 / 79.487 / 80.063us`.
2. `S7_WIRE_LATENCY` — **PASSED** (2026-12-19). `24h` probe on the same host: REST `p95 = 26.9ms`, WS `PING/PONG p95 = 81.9ms`, clock offset `+0.0032ms`. See the table below.
3. `S7_LIVE_SESSION` - full `345600s` `46-b` run, `windows_complete >= 1151`, zero flatten/reconciliation/breaker errors. **Running since `2026-12-20T02:30Z`.**
4. `S7_POOLED_CONFIRM` — Stage 6 `321w` + live windows, `BLOCK_CI95_LO_USD_W > $0/w`, zero waiver. **Waiting on gate 3.**
5. `S7_FILL_AUDIT` — live-vs-replay `fill_ratio` and print-classification audit. **Waiting on gate 3.**

`S7_RELAYER_SIGNED` is done locally and merged (PR #330), see [relayer-implementation.md](relayer-implementation.md).

## `S7_WIRE_LATENCY` Measurement (2026-12-18T17:36Z → 2026-12-19T17:36Z)

Two `24h` probes ran in parallel on the same host. `A` is the standard probe. `B` is the low-load control (`--no-stream-parse`), added to test whether the probe's own JSON parse loop inflates the tail.

| Metric | Gate | `A` (full parse) | `B` (no parse) | Verdict |
| :--- | :--- | ---: | ---: | :--- |
| CLOB REST warm `GET` `p95` | `<= 100ms` | `26.883ms` (`p50 22.522`) | `27.507ms` (`p50 22.788`) | pass |
| CLOB WS `PING/PONG` `p95` | `<= 100ms` | `81.894ms` (`p50 12.534`, `n 8697`) | `69.975ms` (`p50 12.445`, `n 8699`) | pass |
| Clock offset at end | `< 1000ms` | `+0.0032ms` | `-0.0011ms` | pass |
| Samples per probe | — | `8640` REST, `8697` WS, `715115` stream | `8640` REST, `8699` WS, `696213` stream | — |

Reading:
- The parse loop costs about `12ms` at `p95` (`81.9` vs `70.0`), so the ruler did bias the tail slightly. It did not decide the gate, because both pass.
- The chart tail is real but small in proportion: `p50` is `12.5ms` and `p99` is `396-424ms`. Heavy tails exist, but they sit outside the gate percentile.
- `292` WS disconnects in `24h` on both probes. ~~This is exchange or edge behaviour, not probe behaviour.~~ **Correction (2026-12-19):** the disconnects are caused by the probe.
  - `290 / 292` per probe are a server `CLOSE` frame. They come `20.1s` to `51.6s` after a `300s` epoch boundary (median `27.7s`, `284` and `283` inside `20-40s`).
  - The probe never sends `unsubscribe`. At each boundary it adds the new pair and keeps the old pair, which then resolves. The server closes the socket about `28s` later.
  - `poly-as` sends `unsubscribe` for the old pair at rollover (`apply_rollover`, `crates/feeds/src/clob_ws.rs`). The live smokes covered `6 / 6` rollovers (`1800s`) plus the `600s` smoke with `Disconnects = 0`. At the probe rate of `~1` close per epoch, zero closes in `6` rollovers is not chance.
  - The other `2 / 292` per probe are `The read operation timed out`. The two probes ran at the same time but their timeouts never match (`03:48:33Z`, `04:32:50Z` vs `21:12:25Z`, `03:11:00Z`). `recv_frame` applies its `0.5s` poll timeout to the payload read too, so a slow frame tail raises. This is a probe defect, not a wire event.
  - Residual risk: a real network drop during the run still trips the breaker and invalidates the session by the locked rule. The probes give no evidence that such drops happen at a fixed rate.
- An earlier `120s` peek reported WS `p95 = 148.2ms`. With `24` samples that number was noise. The `24h` sample is the evidence.
- Raw evidence archived outside git in `logs/aws-eu-west-1-latency/stage7-24h/{full,noparse}/`: `summary.json` SHA-256 `0F03C832EE169C064544044CE4339CEE62A1098BBCE2DDD56BDEABBEF656A183` (`full`) and `7D33C6B55D1A9B5FB1C9AF7EC24ED0286EBB6D5567ED67D0BF8054252C14BF38` (`noparse`).

## Live Campaign Launch (2026-12-20)

- **Attempt 1 (`00:50Z`):** invalidated and deleted. The output directory was not a git clone, so the manifest read `git_dirty: true` and `git_commit_sha: unknown`. Never pooled.
- **Attempt 2 (`01:00Z`):** invalidated and deleted. Both processes ran inside interactive SSH sessions and died at SSH disconnect (`live` at `01:00:11Z`, `capture` at `01:01:52Z`) after about `3` windows. No kernel, OOM, or reboot event. Never pooled.
- **Attempt 3 (`02:30Z`, in flight):** fresh clone at `8414ca4` (`git_dirty: false`), binary `ea3bb4d8.4b26`, capture `--out-dir /data/raw-stage7` at `02:28:24Z`. Both processes run as `systemd --user` units (`stage7-live`, `stage7-capture`) with `Linger=yes` and `Restart=no`, so SSH disconnect or closing PowerShell does not stop them. A process death still invalidates the run by the locked rule. End `2026-12-24T02:30Z`; `345600s` fixed; zero waiver. Manifest `46-b-live.manifest.json` at `logs/stage-7/live/46-b/` on the host.

## Campaign Summary (fill after the gated run)

- Binary SHA-256 pinned above: `ea3bb4d861f3a054d16de913cca9146f53b376da2863e7b70cb62ae5601c4b26`
- Manifest hashes, live summary, pooled bootstrap table, reproducibility input hashes: `pending - run in flight (ends 2026-12-24T02:30Z)`.
