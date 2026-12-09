# Stage 7 — `Live-Readiness Tier 2`, Fill-Rate Audit & Relayer (`PLANNED`)

- **Status:** Planned (awaits Stage 6 Clean OOS pass).
- **Purpose & Gate:**
  - Live paper (`poly-as lifecycle --source live`) + `exec --mode dry-run` (`wire <= 100ms`, `0` clock-drift/signing/diff errors).
  - Live-vs-simulated maker `fill_ratio` audit (evaluating `paper-fill-print-test.md`'s observation that `20.23%` of trade-through fills had no earlier print at the exact price; magnitude and sign of any bias remain unmeasured).
  - Replace `RelayerClient::submit_merge` `"calldataPreview"` with signed ABI-encoded relayer transactions.
- **Subfolders:** `reports/`, `checklists/`.
