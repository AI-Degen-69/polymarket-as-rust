# End-to-End Tournament Roadmap (`Stages 0–8a/8b`)

> **Epistemic labels:** **[Verified Fact]** checked against repository state; **[Decision]** binding rule; **[Draft]** Stages 3–8 blueprint subject to refinement after Stage 2–3 results.
>
> **Visual companion:** [index.html](../tournament-hub.html)

## Dual-Track Architecture

1. **Track A (Canary-Compatible Non-Kelly, `VMax <= $25–$50`):**
   - Eligible for **Stage 8a Canary Live (`<= $25`)** to prove real-money order execution, fills, and signed relayer merges.
   - Tail reporting (not a gate, amended 2026-12-11): `WorstWin` reported per row. A single bad window never blocks advancement.
2. **Track B (Scaled Capital Kelly, `Bankroll $250–$1000`):**
   - Eligible for **Stage 8b Scale-Up (`Bankroll >= $500`)** only *after* Stage 8a proves live plumbing.
   - Tail reporting (not a gate, amended 2026-12-11): bankroll-relative `WorstWin` as % of starting bankroll, reported per row.

## Stages `0–8a/8b` Overview

| Stage | Name | Status | Scope, Dataset & Key Gate |
| :--- | :--- | :--- | :--- |
| **Stage 0** | Code & Clean Data | **Done** | `cargo test --workspace`, `data_guard.py --verify-pristine`, `data_verify_gates.py`. `988w` pristine verified; `data/holdout-sealed/` (`60w`, `1` UTC day) stays permanently sealed. |
| **Stage 1** | Split A Tournament | **Done** | `43` sweeps (`425` configs, `377` unique) across `350w` union (`5` UTC dates), `QueueDecay=conservative`, `IS_NET_0_USD`, `OOS_NET_0_USD`, `CHRON_RET_PCT`, `MAX_DD_PCT` deferred. [Dashboard](../stage-1/dashboard/stage-1-dashboard.html) |
| **Stage 2** | Holdback Validation | **Done** | `49` configs (`21` Tier A + `28` Tier B) on `553` unseen windows ([stage1-unseen-553w.txt](../stage-2/inputs/stage1-unseen-553w.txt), `7` UTC dates, `0%` overlap). `5/49` passed gates; `10/49` advanced (`5` gate approvals + `5` owner-selected metric leaders). [Dashboard](../stage-2/dashboard/stage-2-dashboard.html) · [Plan](../stage-2/plan.md) |
| **Stage 3** | Full Chronological Confirmation | **Done (`0` new OOS)** | `26` rows (`10` named + `16` neighbors) across `903` pristine windows (`11` contiguous UTC dates `Nov 28–Dec 08`). `15/26` approved and advanced (`11` `TAIL-REVIEW`, `0` Track A). [Dashboard](../stage-3/dashboard/stage-3-dashboard.html) · [Results](../stage-3/ledger/results.md) |
| **Stage 4** | Targeted Mechanism Ablation | **Done** | `9` blocks (`62`–`70`), `41` rows on `903w`: cap `$100`, toxic neighbor, `100 ms` stress. `22` passed gates, `10` flags cleared, `1` held, and `14/15` advanced (`12` unique + `46-b` carry-in). [Dashboard](../stage-4/dashboard/stage-4-dashboard.html) · [Results](../stage-4/ledger/results.md) |
| **Stage 5** | Delay Envelope & Benchmark | **Done — Frozen (`2026-12-15`)** | `15` blocks (`71`–`85`, `48` runs, `43,344` replays) on `903w` across `5 ms` London (`eu-west-2`), `20 ms` Ireland (`eu-west-1` smoke test), `40 ms` Stage 4 anchor, and `60 ms` stress. `41/48` `APPROVED` in block gates; `0/13` strict `20 ms DAY_CI95_LO > $0` (`65-b` missed by `-$0.0129/w` on `11` UTC days). Operator waived the boundary miss and froze **`65-b`** (`Cap $300`) + **`46-b`** (`Cap $100`) + **`44-c`** (`DEFAULTS.json`) into Stage 6. [Plan](../stage-5/PLAN.md) · [Results](../stage-5/ledger/results.md) · [Dashboard](../stage-5/dashboard/stage-5-dashboard.html) |
| **Stage 6** | Pre-Registered Clean OOS (`Protocol Stage 2`) | **Locked — Pool Frozen (`321/300`, 9 UTC dates), Ready to Run** | Frozen blocks `86`–`89` (`65-b` + `46-b` + `44-c` control at `20 ms` Ireland & `5 ms` London). Requires `>= 300` **virgin** pristine windows across `>= 7` UTC dates (pool frozen `2026-12-17`: `321/300` across `9` dates, `SHA-256` `5488B1C7…0F44`). `7` strict `AND` gates (`VIRGIN_POOL_OK`, `LOG_SYNC_N`, `EXEC_INTEGRITY`, `NET_0_USD > $0`, `BLOCK_BOOT_POS_PCT >= 60%` on `~25w` equal chronological blocks, `MAX_DD_PCT <= 25%`, `BEATS_BENCH_NET`) with **zero waiver** (`BLOCK_CI95_LO` & `DAY_CI95_LO` report-only). [Plan](../stage-6/PLAN.md) · [README](../stage-6/README.md) |
| **Stage 7** | `Live-Readiness Tier 2`, Fill-Rate Audit & Relayer | **Broad Plan** | Live paper (`poly-as lifecycle --source live`) + `exec --mode dry-run` (`wire <= 100ms`, `0` clock-drift/signing/diff errors), `fill_ratio` audit, and signed ABI-encoded `RelayerClient::submit_merge`. |
| **Stage 8a** | Operator Approval & `Canary Live` (Track A) | **Hard-Gated** | Sync `DEFAULTS.json`, obtain explicit human sign-off, implement runtime exposure limits and lift latch in [exec_cmd.rs](../../crates/cli/src/exec_cmd.rs), and run **Track A Non-Kelly (`VMax <= $25`)** live. |
| **Stage 8b** | Scaled Capital Rollout (Track B Kelly) | **Post-8a Gate** | Only after Stage 8a proves live execution and fill-rate parity, enable **Track B Kelly (`Bankroll >= $500`)** under explicit capital-tier sign-off and live drawdown monitoring. |
