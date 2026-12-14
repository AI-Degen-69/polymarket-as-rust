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
| **Stage 2** | Holdback Validation | **Next (Locked)** | Run `49` configs (`21` Tier A + `28` Tier B) on `553` unseen windows ([stage1-unseen-553w.txt](../stage-2/inputs/stage1-unseen-553w.txt), `7` UTC dates, `0%` overlap) by running the `S2-01..S2-05` blocks in [Stage 2 Plan](../stage-2/plan.md) with `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt`. Promote **all** qualifying configs that clear the locked Tier A / Tier B gates (no headcount cap) across Track A & Track B. See [Stage 2 Plan](../stage-2/plan.md). |
| **Stage 3** | Full Chronological Confirmation | **Broad Plan (`0` new OOS)** | Replay **all** Stage 2 qualifiers (uncapped) across all `903` pristine windows (`11` contiguous UTC dates `Nov 28–Dec 08`). Tests unbroken chronological path (`MAX_DD_PCT <= 25%`, `CHRON_RET_PCT >= 50%`, continuous Kelly `Warmup -> Active` curve, `score_sweep.py`) and advances all approved rows (amended 2026-12-11; no tail drop, no one-winner cap). |
| **Stage 4** | Targeted Mechanism Ablation | **Broad Plan** | Single-variable ablation vs the Stage 3 winners (only unresolved high-value interactions) under pre-registered rules. |
| **Stage 5** | Delay Envelope & Benchmark | **Locked (`2026-12-14`)** | `15` blocks (`71`–`85`, `48` runs) on `903w` across `5 ms` London (`eu-west-2`), `20 ms` Ireland (`eu-west-1` smoke test), `40 ms` Stage 4 anchor, and `60 ms` stress (`13` unique Kelly configs: `12` unique Stage 4 eligible + `46-b`, plus `2` Benchmark controls `DEFAULTS.json` & `Flat EP=0.7`). `9` blocking gates (`DAY_CI95_LO > $0/w` at `20` and `40 ms`, `NET > $0` and `MaxDD <= 25%` across `5–60 ms`), `G5`/`G7` report-only. Freeze selection decided by operator after reading Stage 5 results. `181` virgin windows (`2026-12-09`..`2026-12-14`) remain untouched for Stage 6. [Plan](../stage-5/PLAN.md) · [Dashboard](../stage-5/dashboard/stage-5-dashboard.html) |
| **Stage 6** | Pre-Registered Clean OOS (`Protocol Stage 2`) | **Broad Plan (Needs Fresh Data)** | Capture `>= 300` **virgin** pristine windows (never seen, replayed, or used for selection by any configuration, stage, or sweep; capture date relative to the Stage 5 freeze is not a condition, amended `2026-12-13`) across `>= 3` UTC dates. Single-shot evaluation (`NET_0_USD > $0`, `DAY_CI95_LO_USD_W > $0/w` at `40` and `100 ms`, `MAX_DD_PCT <= 25%`, `LOG_SYNC_N` window integrity, `0` diffs). `WorstWin` is reported beside `NET_0_USD` and never blocks (retired `G7`, amended `2026-12-14`). The `100 ms` retention ratio is retired (`2026-12-13`). |
| **Stage 7** | `Live-Readiness Tier 2`, Fill-Rate Audit & Relayer | **Broad Plan** | Live paper (`poly-as lifecycle --source live`) + `exec --mode dry-run` (`wire <= 100ms`, `0` clock-drift/signing/diff errors), `fill_ratio` audit, and signed ABI-encoded `RelayerClient::submit_merge`. |
| **Stage 8a** | Operator Approval & `Canary Live` (Track A) | **Hard-Gated** | Sync `DEFAULTS.json`, obtain explicit human sign-off, implement runtime exposure limits and lift latch in [exec_cmd.rs](../../crates/cli/src/exec_cmd.rs), and run **Track A Non-Kelly (`VMax <= $25`)** live. |
| **Stage 8b** | Scaled Capital Rollout (Track B Kelly) | **Post-8a Gate** | Only after Stage 8a proves live execution and fill-rate parity, enable **Track B Kelly (`Bankroll >= $500`)** under explicit capital-tier sign-off and live drawdown monitoring. |
