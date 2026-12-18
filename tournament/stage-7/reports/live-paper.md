# Stage 7 Live Paper — Binary Pin & Readiness Record

- **Date:** `2026-12-18`
- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Binary pinned. No live window run yet.
- **Lead:** `46-b` (permanent candidate ID, no new block/config IDs)

## Binary Pin (Step 2)

| Field | Value |
| :--- | :--- |
| Target triple | `aarch64-unknown-linux-gnu.2.39` |
| Binary SHA-256 | `1eccf126491750ecfaf4a6916f4caae964646ad06a82e25c2457ed48aff3f1c8` |
| Size (bytes) | `7958960` |
| Source commit | `aa2b958` (feature commit, PR #330, merged as `80f8086` on `main` with identical tree) |
| Format check | `ELF 64-bit LSB pie executable, ARM aarch64, dynamically linked, interpreter /lib/ld-linux-aarch64.so.1, stripped` (WSL `file` + `sha256sum`, identical hash on Windows and WSL) |
| Max GLIBC symbol needed | `GLIBC_2.39` (Ubuntu 24.04 ARM64 ships glibc 2.39, so the pinned target fits the host) |
| Build command | `cargo zigbuild --release --target aarch64-unknown-linux-gnu.2.39 -p cli` (zig 0.17.1 via `ziglang`, `cargo-zigbuild` 0.25.0) |
| Verification before build | `cargo fmt --all -- --check` clean, `cargo clippy --workspace --all-targets -- -D warnings` clean, `cargo test --workspace` `358` passed / `0` failed / `0` ignored. GitHub Actions on PR #330 all green (`Format, Clippy & Test (Windows)` pass). |

**Rule:** do not rebuild or upgrade this binary during the campaign. If the binary must change, record a new pin here before the first live window.

**Not yet verified:** the ARM binary has not been executed on ARM hardware. First execution check is `S7_EXEC_DRY_RUN` on the AWS host (60s dry-run, signing `P50 <= 100us` / `P99 <= 500us`).

## Pending Readiness Gates (in order)

1. `S7_EXEC_DRY_RUN` — `poly-as exec --mode dry-run` on AWS `eu-west-1`, exits `0`.
2. `S7_WIRE_LATENCY` — `24h` probe on the same host, REST/WS `p95 <= 100ms`, clock offset `< 1000ms`.
3. `S7_LIVE_SESSION` — full `345600s` `46-b` run, `windows_complete >= 1151`, zero flatten/reconciliation/breaker errors.
4. `S7_POOLED_CONFIRM` — Stage 6 `321w` + live windows, `BLOCK_CI95_LO_USD_W > $0/w`, zero waiver.
5. `S7_FILL_AUDIT` — live-vs-replay `fill_ratio` and print-classification audit.

`S7_RELAYER_SIGNED` is done locally and merged (PR #330), see [relayer-implementation.md](relayer-implementation.md).

## Campaign Summary (fill after the gated run)

- Binary SHA-256 pinned above: `1eccf126491750ecfaf4a6916f4caae964646ad06a82e25c2457ed48aff3f1c8`
- Manifest hashes, readiness evidence, live summary, pooled bootstrap table, reproducibility input hashes: `pending — run has not started`.
