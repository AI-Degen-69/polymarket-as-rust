# Stage 7 — `Live-Readiness Tier 2`, Fill-Rate Audit & Signed Relayer (`LOCKED`)

- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Not run. No Stage 7 live window captured yet.
- **Lead (single gated arm, zero real capital):** `46-b` — Kelly `$1000`, `c = 0.25`, `Cap $100`, `EP 0.7`, `Tox $0.02`, `AdmitCxl false`, `QueueDecay conservative`, `20 ms` Ireland, `345600s`.
- **Stage 6 prerequisite (met):** `GO_BOTH_20MS` (`2026-12-17`). Stage 7 advances `46-b` alone. `65-b` passed only `20 ms`; `44-c` is benchmark only.
- **Diagnostics (isolated, never pooled or promoted):** `46-b-toxoff`, `46-b-ep08`, `46-b-optimistic` (`86400s` each, identical other flags).
- **Blocking gates (all `AND`, zero waiver):**
  - `S7_EXEC_DRY_RUN` — `exec --mode dry-run` exits `0`; signing `P50 <= 100us`, `P99 <= 500us`; `0` violations; no live order endpoints.
  - `S7_WIRE_LATENCY` — `24 h` probe: REST and WS `p95 <= 100ms`; `|clock offset| < 1000ms`.
  - `S7_LIVE_SESSION` — full `345600s`; `windows_complete >= 1151`; `session_valid == true`; `invalidation_reasons == []`; `reconciliation_ok == true`; `reconciliation_diff_micro == 0`; `flatten_failures == 0`; `breaker_trips == 0`; `0` clock-drift/signing errors.
  - `S7_POOLED_CONFIRM` — chronological pool of `321` Stage 6 `46-b` `20 ms` windows plus Stage 7 live complete windows; equal-block bootstrap (`K = max(12, round(N/25))`, clamped to `N`, first `rem` blocks take `base + 1`, `10,000` draws, `random.Random(20261129 + 1)`); require `BLOCK_CI95_LO_USD_W > $0/w`. Zero waiver.
  - `S7_RELAYER_SIGNED` — signed Deposit Wallet EIP-712 `Batch` and ABI calldata replace `calldataPreview`; full Rust CI green; dry-run unchanged.
  - `S7_FILL_AUDIT` — `fill-ratio-audit.md` reports live vs replay `fill_ratio`, fills/window, print classification, and markouts. No numeric threshold.
- **Hard safety rule:** Zero real capital. `canary-live` remains hard-gated off in `crates/cli/src/exec_cmd.rs`. Live paper never submits an order.
- **Subfolders:** `reports/`, `checklists/` (deliverables: `reports/live-paper.md`, `reports/fill-ratio-audit.md`, `reports/relayer-implementation.md`, `checklists/live-readiness.md`).
- **Source of truth:** [PLAN.md](PLAN.md).
- **Dashboard:** [stage-7-dashboard.html](dashboard/stage-7-dashboard.html) (source: `dashboard/page.html`, `dashboard/page.js`, `dashboard/build_dashboard.py`). Rebuild with `py -3 tournament/stage-7/dashboard/build_dashboard.py`.
