# Stage 7 Live-Paper — Session Handoff

- **Written:** `2026-12-19T21:40Z`
- **Repo:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust`
- **Branch / HEAD:** `main` at `de8d149` or later docs-only commits (state verified at `de8d149`)
- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Pre-flight gates `S7_EXEC_DRY_RUN` and `S7_WIRE_LATENCY` passed. Binary re-pinned pre-run. `S7_LIVE_SESSION` not started.
- **Operator directive at handoff:** **STOP.** The operator declined spend approval for now ("עצור כאן"). Do not attach a volume, do not start the run, until the operator gives explicit approval in a new message.

---

## 1. Mission and Hard Boundaries

Build and validate the Stage 7 live-paper campaign for candidate `46-b` on Polymarket crypto prediction markets.

Always apply these rules:

1. **Zero real capital.** Live paper never submits an order. `canary-live` stays hard-gated off.
2. **Stage 7 is locked.** Do not change a gate, threshold, window, duration, or candidate after seeing a result. A pre-run change must be written down before the run starts.
3. **One gated lead: `46-b`** (permanent candidate ID). Mint no new block or configuration IDs.
4. **Diagnostics are isolated.** `46-b-toxoff`, `46-b-ep08`, `46-b-optimistic` never enter the gate. They run only after the lead campaign, on separate paths.
5. **Explicit operator approval for spend.** Attaching the `800 GiB` volume and starting the `4`-day instance are billable. Ask first.
6. **Git:** every change goes through a short branch and a PR. Never commit or push to `main` directly. Merge with `gh pr merge --merge --delete-branch`.
7. **Do not touch `docs/plans/` or `tasks/`.** They are untracked local operator files (`clob-ws-handover-v2-handoff.md`, `plan.md`, `todo.md`). Also leave local worktree branch `fix/stage6-and-words` alone.
8. **Capture safety:** before any build or clean, check `Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"`. Never disturb a running capture.
9. **Hebrew replies** to the operator: short plain sentences, `צריך` + infinitive, hyphen before Latin text or digits, no `;`.
10. **Plain-language core:** state facts directly, keep sentences short, cite the evidence file for every number.

---

## 2. Verified Current State

| Gate | Status | Evidence |
| :--- | :--- | :--- |
| `S7_RELAYER_SIGNED` | **PASSED**, merged | PR #330, [relayer-implementation.md](relayer-implementation.md) |
| `S7_EXEC_DRY_RUN` | **PASSED** | `c7i.large`, 3 runs, exit `0`, `P50 = 67us`, `P99 = 79.487 / 79.487 / 80.063us` (old pin); new pin 3 runs `P50 = 66us`, `P99 = 79.167 / 78.271 / 77.631us` |
| `S7_WIRE_LATENCY` | **PASSED** | `24h` probe on the same host: REST `p95 = 26.883ms`, WS `PING/PONG p95 = 81.894ms`, end offset `+0.0032ms`; no-parse control `27.507ms` / `69.975ms` / `-0.0011ms` |
| `S7_LIVE_SESSION` | **NOT STARTED** | Needs `345600s` run; gates in PLAN §5.3 |
| `S7_POOLED_CONFIRM` | Waiting on `S7_LIVE_SESSION` | Stage 6 `321w` + live windows, `BLOCK_CI95_LO_USD_W > $0/w` |
| `S7_FILL_AUDIT` | Waiting on `S7_LIVE_SESSION` | Live-vs-replay `fill_ratio` and print audit |

### Pinned binary (current)

| Field | Value |
| :--- | :--- |
| Target | `x86_64-unknown-linux-gnu` |
| SHA-256 | `ea3bb4d861f3a054d16de913cca9146f53b376da2863e7b70cb62ae5601c4b26` |
| Size | `8912040` bytes |
| Max GLIBC | `GLIBC_2.30` |
| Source | commit `8414ca4` (PR #334, merged as `ac90551`) |
| Server copy | `/home/ubuntu/poly-as-rollfix` (hash matches) |

The old pin `326f8c92…b51a` (`/home/ubuntu/poly-as`) is **superseded**. It has the planned-rollover breaker fault. Do not run it for the campaign.

### Host

| Field | Value |
| :--- | :--- |
| Instance | AWS `i-0e9222708730d87fc`, `c7i.large` (`2 vCPU / 4 GiB`), `eu-west-1b` |
| Profile / Region | `poly-bot` / `eu-west-1` |
| Public IP / SSH | `108.129.166.66`, port `29417`, user `ubuntu`, port `22` closed |
| Key | `C:\Users\Tiger\.ssh\poly-as-stage7-eu-west-1.pem` |
| OS | Ubuntu 24.04 `x86_64`, `chrony` offset `11ns`, Python `3.12.3` |
| Disk | root `16G`, `13G` free. Dedicated `gp3 800 GiB` volume `vol-0d00ccd093c616c25` **exists** (created `2026-12-18T15:26Z`, `eu-west-1b`, `3000` IOPS, `125 MB/s`, state `available`) but is **not attached**. |
| Server paths | `~/poly-as` (old pin), `~/poly-as-rollfix` (current pin), `~/stage7/{readiness,smoke,rollfix-dry,rollfix-smoke,soak,probe-24h,probe-24h-noparse}` |
| Repo on server | **None.** `scripts/data_record_raw.py` and the other capture scripts are not deployed there yet. |

### Cost (estimate, needs operator approval)

- `c7i.large`: about `$0.18` per hour, about `$17` for `96 h`.
- `gp3 800 GiB`: about `$64` per month, about `$9` for `4` days.
- Total about `$26` for the campaign.
- **Correction (2026-12-19T22:00Z, read-only `describe-*`):** the instance is `running` since `2026-12-18T16:03Z` and the `800 GiB` volume already exists. Both bill while idle: about `$4.3/day` (instance) plus about `$2.1/day` (volume), about `$6.4/day` total. Stopping the instance or deleting the volume needs operator approval.

---

## 3. What Was Done This Session

All merged to `main`, CI green, branches deleted.

| PR | Merge commit | Scope |
| :--- | :--- | :--- |
| #330 | `80f8086` | Signed Deposit Wallet EIP-712 relayer (`S7_RELAYER_SIGNED`) |
| #331 | `b5cd533` | x86 binary pin amendment |
| #334 | `ac90551` | `fix(feeds): keep planned rollover Ready without REST fault` (commit `8414ca4`) |
| #333 | `1f9aea3` | `BoundedSeries` in `scripts/latency_probe.py` (caps memory at `1,000,000` samples) |
| #332 | `de8d149` | x86 docs amendment, rollover fix record, pre-run binary re-pin, dashboard rebuild (commit `1c2ef44`) |

### Planned-rollover breaker fix (PR #334)

- **Symptom:** `600s` live smoke on the old pin gave `Breaker ticks = 1`, `Disconnects = 0`, trip at `19:40:00.396Z`, cleared at `.496Z`.
- **Root cause:** `apply_rollover` does not disconnect. It sends `unsubscribe`/`subscribe` on the same socket. Then `on_command` called `resync_rest_books`, which emitted `FeedHealthEvent::ResyncingRest` and cleared `ready_emitted`. `crates/risk-lifecycle/src/breakers.rs` maps `ResyncingRest` to `on_feed_resyncing` and arms the breaker until the REST resync returns. One trip per `300s` window would give about `1,152` trips in `4` days and fail `breaker_trips == 0`.
- **Fix:** `resync_rest_books(..., planned_rollover: bool)` in `crates/feeds/src/clob_ws.rs`. The planned rollover path skips `ResyncingRest` and keeps `ready_emitted`. Real fault paths (`reconnect`, sustained cross, watchdog cross, invalid snapshot replay) still pass `false` and emit the fault.
- **Test:** `clob_rollover_acknowledges_and_stamps_new_epoch_events` in `crates/feeds/src/lib.rs`. With the old call path it fails with `["connected", "ready", "resyncing_rest", "ready"]`. With the fix it passes and asserts one `ready`, no `resyncing_rest`, no `disconnected`.
- **Verification:** `cargo fmt --all -- --check` clean, `cargo clippy --workspace --all-targets -- -D warnings` clean, `cargo test --workspace` `358` passed, `cargo test -p feeds` `35` passed.

### Live smoke on the re-pinned binary

Run on the host in `~/stage7/rollfix-smoke/`, `2026-12-19T20:20:00Z → 20:50:00Z`, command pattern: same `46-b` flags with `--duration 1800s`.

| Metric | Value |
| :--- | :--- |
| Windows complete / all | `6 / 7` |
| Epochs / Rollover | `6 / 6` |
| Breaker ticks | `0` |
| Disconnects | `0` |
| Feed stale | `0` |
| Flatten failures | `0` |
| Out-of-order events | `18,413` |
| Reconciliation | `ok`, diff `0us` |
| `session_valid` | `true`, `invalidation_reasons = []` |
| Net P&L (no rebate) | `+$1.94` |
| Fill ratio | `0.0%` (`5.02 / 27,627 sh`) |

Artifacts: `~/stage7/rollfix-smoke/{smoke.out,rollfix-live.jsonl,rollfix-live.manifest.json,rollfix-live.finalization.json}`.

---

## 4. Blocking Decision

The operator said **"עצור כאן"** to the spend request. Do not attach the volume and do not start the run now.

When the operator returns and gives approval, proceed with section 5. If the operator asks for status, report section 2 and the `~$26` estimate.

---

## 5. Next Steps (after explicit operator approval)

1. **Attach the `800 GiB` `gp3` volume** in `eu-west-1b` to `i-0e9222708730d87fc`. Format `ext4`, mount (for example `/data/raw-stage7`), `chown ubuntu:ubuntu`, add to `/etc/fstab` with `nofail`. Verify with `df -h`.
2. **Deploy the capture scripts on the host.** Copy or clone the repo at `de8d149` (for example to `/home/ubuntu/polymarket-as-rust`), or copy `scripts/` only. `scripts/data_record_raw.py` uses stdlib plus sibling scripts in `scripts/`.
3. **Place the pinned binary at a clean path** (for example `~/poly-as-stage7`, copied from `~/poly-as-rollfix`) and verify `sha256sum` equals `ea3bb4d861f3a054d16de913cca9146f53b376da2863e7b70cb62ae5601c4b26`. Do not run `~/poly-as`.
4. **Fresh capture hygiene** (PLAN §5.1 item 4):
   - workspace `git status` clean, `main` at `de8d149` or later docs-only commits;
   - empty raw output directory on the new volume;
   - fresh `--kelly-state` and `--jsonl` paths under a new directory, for example `~/stage7/live-46-b/`;
   - `chrony` offset `< 1ms`;
   - host clock check at startup.
5. **Start raw capture** (four `24h` sessions, `~288` windows each) alongside the lead run:
   ```bash
   python3 scripts/data_record_raw.py --windows 288 --sessions 4 \
     --out-dir <raw-vol-dir> --keep-raw --source-origin stage7-live-lead
   ```
   Observed capture size is variable (`~234 MB/window` to `~444 MB/window`). Compress completed sessions and verify sidecars before removing raw after audit export.
6. **Start the gated `46-b` run** with the exact command from PLAN §2, under `nohup`/`tmux`, in its own directory:
   ```bash
   ~/poly-as-stage7 lifecycle --source live \
     --duration 345600s \
     --latency-ms 20 \
     --bankroll large \
     --kelly-fraction 0.25 \
     --kelly-hard-cap 100 \
     --max-entry-prob 0.7 \
     --exp-entry-toxic-spread-micro 20000 \
     --exp-entry-toxic-mode admit \
     --queue-decay conservative \
     --candidate-id 46-b \
     --kelly-state <run-dir>/kelly-state.json \
     --jsonl <run-dir>/46-b-live.jsonl > <run-dir>/live.out 2>&1
   ```
   Do not pass `--allow-mid-window`. Never run the diagnostic variants concurrently.
7. **Do not peek** at per-window PnL for stopping decisions. Do not stop early on bad results.
8. **At shutdown**, record SHA-256 of `<jsonl>.manifest.json` and `<jsonl>.finalization.json`, and the `run-dir` summary. Required checks: `windows_complete >= 1151`, `session_valid == true`, `invalidation_reasons == []`, `reconciliation_ok == true`, `reconciliation_diff_micro == 0`, `flatten_failures == 0`, `breaker_trips == 0`, `0` clock-drift or signing errors, unique non-overlapping complete windows.
9. **Export pristine windows** (`scripts/data_export_pristine.py --source-origin stage7-live-lead`) and run the post-run gates: `S7_LIVE_SESSION`, `S7_POOLED_CONFIRM`, `S7_FILL_AUDIT`.
10. **Update documentation:** [live-paper.md](live-paper.md) campaign summary, [live-readiness.md](../checklists/live-readiness.md), `PROJECT_STATE.md`, [build_dashboard.py](../dashboard/build_dashboard.py) + HTML rebuild, and a ledger entry if a decision point is reached.

If the gated run is invalidated (`crash`, `drift`, `corruption`, `reconciliation_diff_micro != 0`, `flatten_failures > 0`, `breaker_trips > 0`), do not pool any part of it. Fix the cause and rerun a fresh full `345600s` run with a new output path.

---

## 6. Open Risks and Not-Yet-Verified Items

1. **~~WS reconnect every `~5 min`~~ — resolved as a probe artefact (2026-12-19).** `290 / 292` probe disconnects are server `CLOSE` frames `20-52s` after an epoch boundary (median `27.7s`). The probe never unsubscribes the resolved pair. `poly-as` unsubscribes at rollover and saw `0` disconnects across `6 / 6` rollovers. The other `2` per probe are a probe `recv_frame` timeout defect. Remaining risk: a real network drop still trips the breaker and invalidates the run by the locked rule. Details in [live-paper.md](live-paper.md).
2. **Root disk is only `16G` with `13G` free.** Raw capture needs the dedicated `800 GiB` volume.
3. **`~$26` spend** needs explicit operator approval.
4. **`docs/plans/` and `tasks/` are untracked.** Leave them untouched.
5. **Diagnostic variants** (`46-b-toxoff`, `46-b-ep08`, `46-b-optimistic`) are not run and must not pollute the `46-b` gate.

---

## 7. File Index

| Path | Purpose |
| :--- | :--- |
| `tournament/stage-7/PLAN.md` | Locked pre-registration, exact command, gate definitions |
| `tournament/stage-7/reports/live-paper.md` | Binary pin history, gates, rollover fix, measurement record |
| `tournament/stage-7/checklists/live-readiness.md` | Pre-flight and post-run checklist |
| `tournament/stage-7/dashboard/build_dashboard.py` | Dashboard builder; run after status changes |
| `tournament/stage-7/dashboard/stage-7-dashboard.html` | Dashboard output |
| `PROJECT_STATE.md` | Current project state and verified facts (append at the end) |
| `crates/feeds/src/clob_ws.rs` | `resync_rest_books`, `on_command` rollover path |
| `crates/feeds/src/lib.rs` | `clob_rollover_acknowledges_and_stamps_new_epoch_events` test |
| `crates/risk-lifecycle/src/breakers.rs` | `on_disconnected` / `on_resyncing` breaker logic |
| `scripts/data_record_raw.py` | Raw capture recorder |
| `scripts/latency_probe.py` | Latency probe with `--no-stream-parse` and `BoundedSeries` |
| `scripts/data_export_pristine.py` | Pristine window export |
| `logs/aws-eu-west-1-latency/stage7-24h/{full,noparse}/` | Archived probe evidence (outside git) |
