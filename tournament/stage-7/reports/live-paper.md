# Stage 7 Live Paper — Binary Pin & Readiness Record

- **Date:** `2026-12-18`
- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Binary pinned, host gates `S7_EXEC_DRY_RUN` and `S7_WIRE_LATENCY` passed. No live window run yet.
- **Lead:** `46-b` (permanent candidate ID, no new block/config IDs)

## Binary Pin (Step 2)

| Field | Value |
| :--- | :--- |
| Target triple | `x86_64-unknown-linux-gnu` |
| Binary SHA-256 | `326f8c92749999613957d8ced9a350da11a1b0e8491e31d20b89a73bf778b51a` |
| Size (bytes) | `8906344` |
| Machine | `62` (`x86-64`) |
| Source commit | `aa2b958` (feature commit, PR #330, merged as `80f8086` on `main` with identical tree) |
| Format check | `ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), dynamically linked, interpreter /lib64/ld-linux-x86-64.so.2, for GNU/Linux 2.0.0, stripped` (WSL `file` + `sha256sum`, identical hash on Windows and WSL) |
| Max GLIBC symbol needed | `GLIBC_2.39` (Ubuntu 24.04 `x86_64` ships glibc 2.39, so the pinned target fits the host) |
| Build command | `cargo zigbuild --release --target x86_64-unknown-linux-gnu -p cli` |
| Verification before build | `cargo fmt --all -- --check` clean, `cargo clippy --workspace --all-targets -- -D warnings` clean, `cargo test --workspace` `358` passed / `0` failed / `0` ignored. GitHub Actions on PR #330 all green (`Format, Clippy & Test (Windows)` pass). |

**Rule:** do not rebuild or upgrade this binary during the campaign. If the binary must change, record a new pin here before the first live window.

**Not yet verified:** the x86_64 binary executes locally on `c7i.large` (Ubuntu 24.04) and passes `S7_EXEC_DRY_RUN` there. The remaining host evidence is `S7_WIRE_LATENCY` (`24h` probe on the same host), still running.

**Host amendment (2026-12-18, pre-run):** the first host was Ubuntu 24.04 ARM64 `t4g.medium` with auto-created `aarch64` binary `1eccf126…f1c8` (`7958960` bytes). That host failed `S7_EXEC_DRY_RUN` at `P50 = 249us` (four runs, stable, also with CPU credits set to `unlimited`) against the `100us` budget. Host and binary were then replaced by `c7i.large` + the pinned `x86_64` binary above. `S7_EXEC_DRY_RUN` on the new host: exit `0`, three consecutive runs, `P50 = 67us`, `P99 = 79.487 / 79.487 / 80.063us`, `1002` signing samples. The ARM pin is superseded, kept here as history only.

## Readiness Gates (in order)

1. `S7_EXEC_DRY_RUN` — **PASSED** (2026-12-19). `poly-as exec --mode dry-run` on the x86 host, exit `0`, three runs, `P50 = 67us`, `P99 = 79.487 / 79.487 / 80.063us`.
2. `S7_WIRE_LATENCY` — **PASSED** (2026-12-19). `24h` probe on the same host: REST `p95 = 26.9ms`, WS `PING/PONG p95 = 81.9ms`, clock offset `+0.0032ms`. See the table below.
3. `S7_LIVE_SESSION` — full `345600s` `46-b` run, `windows_complete >= 1151`, zero flatten/reconciliation/breaker errors. **Not started.**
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
- `292` WS disconnects in `24h` on both probes (one per `4.9min`), all clean, with no error detail. This is exchange or edge behaviour, not probe behaviour. **The live run must survive a WS reconnect every ~5 minutes.** This is a resilience requirement, not a gate failure.
- An earlier `120s` peek reported WS `p95 = 148.2ms`. With `24` samples that number was noise. The `24h` sample is the evidence.
- Raw evidence archived outside git in `logs/aws-eu-west-1-latency/stage7-24h/{full,noparse}/`: `summary.json` SHA-256 `0F03C832EE169C064544044CE4339CEE62A1098BBCE2DDD56BDEABBEF656A183` (`full`) and `7D33C6B55D1A9B5FB1C9AF7EC24ED0286EBB6D5567ED67D0BF8054252C14BF38` (`noparse`).

## Campaign Summary (fill after the gated run)

- Binary SHA-256 pinned above: `326f8c92749999613957d8ced9a350da11a1b0e8491e31d20b89a73bf778b51a`
- Manifest hashes, readiness evidence, live summary, pooled bootstrap table, reproducibility input hashes: `pending — run has not started`.
