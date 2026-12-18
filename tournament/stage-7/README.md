# Stage 7 — `Live-Readiness Tier 2`, Fill-Rate Audit & Relayer (`PLANNED`)

- **Status:** Planned (pre-registered `2026-12-18`; Stage 6 passed `GO_BOTH_20MS`). Not run.
- **Purpose & Gate:**
  - Live paper (`poly-as lifecycle --source live`) + `exec --mode dry-run` (`wire <= 100ms`, `0` clock-drift/signing/diff errors).
  - Transferred statistical confirmation gate (from Stage 6 Amendment 1): pool all Stage 6 virgin OOS and Stage 7 live-paper complete windows chronologically into balanced `~25w` blocks (`K = max(12, round(N / 25))`, `base, rem = divmod(N, K)` with first `rem` blocks taking `base + 1` windows), run `10,000` resamples (`random.Random(20261129 + 1)`) of the pooled per-window mean `sum(block_sum) / sum(block_len)`, and require lower `95%` bound `BLOCK_CI95_LO_USD_W > $0/w` before any Stage 8 live capital rollout (`canary-live` remains hard-gated off in `crates/cli/src/exec_cmd.rs`).
  - Live-vs-simulated maker `fill_ratio` audit (evaluating `paper-fill-print-test.md`'s observation that `20.23%` of trade-through fills had no earlier print at the exact price; magnitude and sign of any bias remain unmeasured).
  - Replace `RelayerClient::submit_merge` `"calldataPreview"` with signed ABI-encoded relayer transactions.
- **Subfolders:** `reports/`, `checklists/`.
