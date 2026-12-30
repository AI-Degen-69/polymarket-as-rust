# Stage 7 - Pre-Registered Live-Readiness Tier 2, Fill-Rate Audit & Signed Relayer: Pre-Registration

- **Status:** `LOCKED - PRE-REGISTERED (2026-12-18)`. Not run. No Stage 7 live window captured yet.
- **Single gated lead (`1` candidate, zero real capital):** `46-b` - Kelly `$1000`, `c = 0.25`, `Cap = $100`, `EP = 0.7`, `Tox = $0.02`, `AdmitCxl = false`, `QueueDecay = conservative`, simulated wire latency `20 ms`.
- **Stage 6 prerequisite (met):** Stage 6 Clean Virgin OOS ended `GO_BOTH_20MS` (`2026-12-17`). `46-b` passed all `7` gates at `20 ms` and `5 ms`; `65-b` passed at `20 ms` only. Stage 7 advances `46-b` alone on the deployable AWS Ireland (`eu-west-1`) arm.
- **Diagnostic-only live variations (`3`, never promote, never pooled):** `46-b-toxoff`, `46-b-ep08`, `46-b-optimistic`.
- **Hard safety rule:** Zero real capital. `poly-as exec --mode canary-live` stays hard-gated off in `crates/cli/src/exec_cmd.rs`. Live paper never submits an order.
- **Binding rule:** Single-shot for the gated lead. No parameter change, candidate substitution, window dropping, duration extension, or threshold relaxation after the first Stage 7 live window. **Zero waiver on every Stage 7 blocking gate.** Do not read the pooled gate until the fixed `345600s` run ends.
- **Subfolders:** `reports/` and `checklists/` exist with `.gitkeep` in each.

> **Labels:** **[Decision]** locked rule. **[Verified Fact]** checked against repository state or prior stage records. **[Assumption]** power illustration or estimate, not evidence. **[Plan]** execution step not yet run.

---

## 1. Stage 6 -> 7 Transition & Disclosed Live Risk

**[Verified Fact - Stage 6 closeout (`2026-12-17`)]** Stage 6 Clean Virgin OOS pooled `321` virgin pristine windows across `9` UTC dates (`0` overlap, `0` sealed Holdout). Evidence from [`../stage-6/dashboard/record.json`](../stage-6/dashboard/record.json) and [`../../docs/strategy-ledger/ledger.md`](../../docs/strategy-ledger/ledger.md):

| Config | Arm | Net `0%` (USD) | `BLOCK_BOOT_POS_PCT` | `BLOCK_CI95` (`$/w`) | Fills | Merge / Settle (USD) | Win | MaxDD |
| :--- | :--- | ---: | ---: | :--- | ---: | :--- | ---: | ---: |
| **`46-b`** | **`20 ms` Ireland** | **`+$79.36`** | **`92.97%`** | `[-$0.0768, +$0.5956]` | `243` | `+$124.34 / -$44.98` | `67%` | `2%` |
| `46-b` | `5 ms` London | `+$66.87` | `88.48%` | `[-$0.1211, +$0.5623]` | `233` | `+$120.73 / -$53.86` | `69%` | `3%` |
| `65-b` | `20 ms` Ireland | `+$48.61` | `76.29%` | `[-$0.2442, +$0.5891]` | `294` | `+$153.48 / -$104.75` | `59%` | `3%` |
| `65-b` | `5 ms` London | `+$14.14` | `57.42%` | `[-$0.3741, +$0.5091]` | `273` | `+$127.69 / -$113.43` | `61%` | `5%` |
| `44-c` | `20 ms` / `5 ms` | `+$18.52` / `+$20.11` | report only | report only | - | - | - | - |

`46-b` at `20 ms`: `0` flatten failures, `reconDiffAbsSum = 0`, `logN = 321`, `logDiff = 0.0017`, per-window mean `+$0.2472`, sd `$2.4695`. Ledger recommends `46-b` as the Stage 7 lead.

**[Decision - Lead selection]** Advance **`46-b`** only, on the `20 ms` Ireland arm. `46-b` passed both delay arms and carries the smaller cap (`$100`) and drawdown (`2%`). Do not run live `65-b`: it passed only `20 ms` and a prior `12 h` live-paper run already showed depressed live fills. Do not select candidates on the Stage 6 pool again: those `321` windows stay frozen and enter Stage 7 only as the pre-registered chronological prefix of the pooled confirmation series.

**[Verified Fact - Live-readiness Tier 2 contract]** [`../../docs/specs/strategy-verification-spec.md`](../../docs/specs/strategy-verification-spec.md) requires `poly-as lifecycle --source live` (live paper against real feeds, no order submission) plus `poly-as exec --mode dry-run` (synthetic ephemeral-key signing, no CLOB order endpoints). Wire and cancel latency must measure `<= 100 ms` to the CLOB (the `769`-window stress ceiling). `canary-live` stays hard-gated off.

**[Verified Fact - Prior live-paper reference, not gate input]** External `12 h` AWS Ireland `65-b` live-paper run (`aws-server/65b-live-paper-15-12`): `144` complete windows, Net `-$55.13` (`-$0.383/w`), `73` fills (`0.51/w` vs `3.11/w` Stage 5 replay), `37` merges `+$19.74`, settlement `-$74.77`. It is a small, different candidate and is not pooled. It does establish one risk: live fill density can be far below replay, so live PnL can differ sharply from Stage 6 replay economics.

**[Assumption - Power illustration, not evidence]** If live windows resemble Stage 6 `46-b` (`+$0.25/w`, sd `$2.47/w`), a fixed `4`-day live run (`~1,152` windows, pooled with `321` Stage 6 windows) reaches `P(BLOCK_CI95_LO_USD_W > $0/w) ~0.96-0.97`. At `+$0.15/w` it is `~0.71`; at `+$0.10/w` it is `~0.51-0.64`; at `$0/w` it is `~0.10`. A positive Stage 6 backtest does not guarantee a positive live gate.

---

## 2. Frozen Lead Specification (`46-b`, Immutable)

All parameters not listed take `DEFAULTS.json` (`VarProb=true`, `MaxPair=$0.98`, `Gamma=0.12`, `BaseSize=20 sh`).

| Parameter | Value |
| :--- | :--- |
| Candidate ID | `46-b` (permanent; unchanged from Stage 6, no run-slot alias) |
| Bankroll tier / Kelly | `large` (`$1000`), `c = 0.25` |
| Kelly hard cap | `$100` |
| Max entry probability | `0.7` (`--max-entry-prob 0.7`) |
| Entry toxicity gate | spread `$0.02` (`20000` micro-USDC), mode `admit` |
| Admit-cancel orders | `false` (default; do not pass `--exp-entry-toxic-mode admit-cancel`) |
| Queue decay | `conservative` |
| Simulated wire latency | `20 ms` (Ireland network arm) |
| Duration | `345600s` (`4` days = `96 h`; `~1,152` complete `5m` windows) |

**Exact gated command (`[Decision]`):**

```bash
poly-as lifecycle --source live \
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
  --kelly-state logs/stage-7/live/46-b/kelly-state.json \
  --jsonl logs/stage-7/live/46-b/46-b-live.jsonl
```

- `parse_duration_arg` accepts `ms`, `s`, or `m` only. `345600s` is valid; hour suffixes are rejected.
- Do not pass `--allow-mid-window`. The run waits for the next fresh `5m` boundary.
- `--exp-entry-toxic-spread-micro` omitted means the toxicity gate is disabled (used only by the `toxoff` diagnostic variant).
- Each run uses its own `--kelly-state` and `--jsonl`. The lifecycle manifest sidecar refuses to overwrite an existing manifest.

### Host & Binary Requirements

**[Plan]**
- Host: AWS **`eu-west-1`**, Ubuntu 24.04 **`x86_64`**, **`c7i.large` (`2 vCPU / 4 GiB`)** or larger, plus a **dedicated `gp3` volume `>= 800 GiB`** for raw capture. Measured `poly-as` runtime footprint is tiny (`10.28 MB` peak RSS, `1.233 s` CPU per `300s` window), so `large` covers live paper, raw capture, and the `24 h` probe together.
- Build: fresh Linux **`x86_64-unknown-linux-gnu`** release binary from the Stage 7 code commit (contains the signed relayer change). Run full Rust verification before building. Record `git_commit_sha` and `binary_sha256` (manifest writes both). Pin the release SHA-256 in `tournament/stage-7/reports/live-paper.md` before the first live window. Do not rebuild or upgrade during the campaign.

**[Amendment - 2026-12-18, pre-run host architecture change]** The original host line named Ubuntu 24.04 ARM64 on `t4g.medium`. That host failed `S7_EXEC_DRY_RUN` on measurement, before any live window: `P50 = 249us` and `P99 = 258-259us` across four runs, against the `P50 <= 100us` gate. CPU-credit mode was changed from `standard` to `unlimited` and the result did not move, so the cause is Graviton2 single-core signing speed, not CPU throttling. The host is changed to `c7i.large` (`Intel Xeon Platinum 8488C`) on Ubuntu 24.04 `x86_64`. The same binary source commit, the same three commands, and the same machine image family are used. On `c7i.large` the gate passes on three consecutive runs: `P50 = 67us`, `P99 = 79.487us / 79.487us / 80.063us`, exit `0`. No strategy parameter, candidate ID, window, duration, threshold, or gate rule changes. The `24 h` probe restarts on the x86 host because the ARM probe host was terminated and a probe from a different host cannot support `S7_WIRE_LATENCY`. This amendment is recorded before the first Stage 7 live window.
- Clock: `chrony` active and synchronized. The existing Ireland feasibility run measured sub-millisecond offset. The lifecycle startup drift check tolerates `1000 ms`; a drift error aborts or invalidates the run.
- Linux caveat: `poly-as` preflight prints a `sc.exe` w32time hint on Linux; this is a display-only hint, not a clock failure. Do not pin cores on a `2 vCPU` host unless needed.

---

## 3. Diagnostic-Only Live Variations (Isolated, Never Pooled)

These runs measure the sensitivity of live fill behavior to one setting change. They are **not** promotion candidates, **not** part of the `46-b` gate, and never enter the pooled bootstrap series. Each runs after the gated lead campaign finishes (or on a separate instance), so it cannot perturb the lead's latency, fills, or telemetry.

| Candidate ID | Exact change from `46-b` command | Purpose |
| :--- | :--- | :--- |
| `46-b-toxoff` | Omit `--exp-entry-toxic-spread-micro 20000` (gate `None`) | Measure toxicity gate's live effect on fills and net. |
| `46-b-ep08` | `--max-entry-prob 0.8` | Compare the `EP = 0.7` entry cap against `EP = 0.8` live. |
| `46-b-optimistic` | `--queue-decay optimistic` | Fill-model upper bound only. Never a promotion path (promotion requires `conservative`). |

- All other flags and the `20 ms` delay arm stay identical to `46-b`.
- Each diagnostic run uses `--duration 86400s` (`24 h`, `~288` windows) and its own isolated `--kelly-state` / `--jsonl` paths under `logs/stage-7/diag/<candidate-id>/`.
- Diagnostic results are labeled `diagnostic-only` in every report. They cannot override or rescue a failed `46-b` gate.

---

## 4. Stage 7 Runs (No New IDs)

Stage 7 mints no new configuration or block numbers. Per [`../README.md`](../README.md) §Block and configuration IDs, a configuration keeps its permanent candidate ID across stages and arms. `46-b` stays `46-b`. A run slot is physical-directory metadata, not a configuration name.

| Run | Role | Candidate IDs | Gated? |
| :--- | :--- | :--- | :--- |
| **Lead live paper** | `4`-day AWS `eu-west-1` live paper (`345600s`) | `46-b` | **Yes. Sole gated arm and only source of Stage 7 gate windows.** |
| **Diagnostic live paper** | `24 h` live-paper variations (`86400s`) | `46-b-toxoff`, `46-b-ep08`, `46-b-optimistic` | No. Diagnostic only. Never pooled, never promotes. |

`exec --mode dry-run` and the `24 h` latency probe are readiness checks, not tournament runs.

---

## 5. Readiness & Collection Protocol

### 5.1 Pre-Flight Readiness (before the first gated live window)

**`[Plan]`** Record every command and artifact under `tournament/stage-7/reports/` and `tournament/stage-7/checklists/live-readiness.md`.

1. **Binary pin:** fresh release build from the Stage 7 commit; record `git_commit_sha` and `binary_sha256` (also in lifecycle manifest).
2. **Dry-run execution check:**
   ```bash
   poly-as exec --mode dry-run --duration 60s --jsonl logs/stage-7/readiness/exec-dry-run.jsonl
   ```
   - Must exit `0`. Synthetic signing budget: `50` warmup (excluded) + `1,000` measured signatures. Require `P50 <= 100us`, `P99 <= 500us`, and no `signing_budget_violation`.
   - Dry-run never connects to live CLOB order endpoints. Record the `exec_summary` evidence.
3. **`24 h` latency probe:**
   ```bash
   python scripts/latency_probe.py --label aws-eu-west-1-stage7 --duration-secs 86400 \
     --out-dir logs/aws-eu-west-1-latency/ireland-stage7 --compat-check
   ```
   - Require `polymarket_clob_rest` `p95 <= 100 ms`, `polymarket_clob_ws` `p95 <= 100 ms`, and `|clock_offset_ms| < 1000 ms` at start and end.
   - **Measurement limit (`[Verified Fact]`):** `lifecycle --source live` sends no orders and `exec --mode dry-run` makes no CLOB order calls. The probe measures network round-trip latency to Polymarket REST/WS endpoints. It does not measure real order placement. The gate claims only what is measured: probe `p95 <= 100 ms` plus simulated `20 ms` wire latency inside the paper lifecycle. Report live lifecycle `pricing/risk/total` latency summaries as diagnostics.
4. **Fresh capture hygiene:** verify `git status` clean, binary pinned, `chrony` offset `< 1 ms`, empty raw output directory, fresh `--kelly-state` and `--jsonl` paths.

### 5.2 Gated Lead Live Campaign (`46-b`)

**`[Plan]`**
1. Start raw capture alongside the lead run in four `24 h` sessions (`~288` windows each), keeping raw files on the dedicated volume:
   ```bash
   python scripts/data_record_raw.py --windows 288 --sessions 4 --out-dir <raw-vol-dir> --keep-raw --source-origin stage7-live-lead
   ```
   Observed capture size is variable: one current 12-window raw capture is `2,811,114,125` bytes (`~234 MB/window`), while recent single pristine windows are `374-444 MB`. The older feasibility figure (`65.34 MB/300s`, `18.7 GB/day`) is lower than current observed captures. Size the `gp3` volume for the larger observed rate (`>= 800 GiB`), compress each completed session, and verify the capture sidecar before removing raw after audit export.
2. Run the exact `46-b` command from section 2 under `tmux`/`nohup`, capturing console output. Never run diagnostic variants concurrently.
3. Run the full `345600s` without peeking at per-window PnL for stopping decisions. Do not stop early on bad results.
4. At shutdown, confirm `<jsonl>.manifest.json` and `<jsonl>.finalization.json` exist and record their SHA-256 hashes.
5. Export pristine `300s` windows for the live run for replay and fill audit:
   ```bash
   python scripts/data_export_pristine.py --source-dir <raw-vol-dir> --pristine-dir <stage7-pristine-dir> --source-origin stage7-live-lead
   ```
   Keep exported windows in a separate directory (not merged into `data/pristine/` used by frozen pools).
6. Run the Stage 6-style log sync and `data_guard.py` checks on the run. Record all counts.

### 5.3 Live Session Integrity Rules

- The analysis series uses only `window_end` events with `complete: true`.
- The terminal incomplete window (`~1` per run) is excluded by rule; it is not an ad-hoc drop. Report its `incomplete_window_mtm_pnl_micro` separately.
- A completed run must record the full `345600s` duration and `windows_complete >= 1151` (1152 windows minus at most one boundary-alignment window). More than one missing complete window, or any `session_valid == false`, invalidates the run.
- If the run is invalidated (crash, drift, corruption, `reconciliation_diff_micro != 0`, `flatten_failures > 0`, `breaker_trips > 0`), do not pool any part of it. Fix the cause and rerun a fresh full `345600s` campaign with a new output path.
- Required zero-error checks: `0` clock-drift errors (startup check passes and `breaker_trips == 0`), `0` dry-run signing budget errors, `0` reconciliation diffs, `0` flatten failures.

---

## 6. Pooled Confirmation Gate (`NO WAIVER`)

**`[Decision]`** Pool the frozen Stage 6 `46-b` `20 ms` series (`321` complete virgin windows from `logs/sweeps/stage-6/S6-01-cand-lat20/86-b_46-b/`) with the Stage 7 `46-b` live complete-window series (`window_end.net_pnl_micro` where `complete: true`, sorted chronologically).

- **Series order:** chronological by window start timestamp. Stage 6 windows (`2026-12-09` to `2026-12-17`) precede Stage 7 live windows. Every window is a `5m` `BTC up/down` window. Deduplicate exact window slugs; overlap must be `0`.
- **Exact bootstrap (inherited Stage 6 Amendment 1 formula):**
  - `N = len(pooled_series)` (expected `~1,472-1,473` with `1,151-1,152` live windows).
  - `K = max(12, round(N / 25))`; clamp `K` to `N` if needed.
  - `base, rem = divmod(N, K)`; the first `rem` blocks take `base + 1` consecutive windows and the remaining blocks take `base` consecutive windows. `0` windows dropped.
  - For each of `10,000` draws with `random.Random(20261129 + 1)`: sample `K` block indices uniformly with replacement (`rng.randrange(K)`), and compute `pooled_mean = sum(block_sum) / sum(block_len)`.
  - Sort the `10,000` means. Report lower/upper `95%` bounds and the positive draw fraction.
- **Blocking threshold:** **`BLOCK_CI95_LO_USD_W > $0/w`** (zero waiver). Compute on the actual captured complete-window count `N`; `K` is fixed by the formula, never chosen to favor a result.
- **Report-only diagnostics:** Stage 7 live-only Net and per-window mean/sd; pooled `BLOCK_BOOT_POS_PCT`; positive blocks fraction; worst window; `Win%`; MaxDD (`<= 25%` diagnostic); Stage 6-only vs Stage 7-only split; paired per-window comparison against live-replay windows; `N_live`, `N_pool`, `K`, `base`, `rem`.
- **Reproducibility:** publish the exact ordered window series (slugs + `net_pnl_micro` + source path/hash) and a read-only analysis output in `tournament/stage-7/reports/`. A fresh reviewer verifies every number from the pinned artifacts.

### Blocking Gate Summary (All Required, `AND`)

| Gate ID | Requirement | Scope |
| :--- | :--- | :--- |
| `S7_EXEC_DRY_RUN` | `exec --mode dry-run` exits `0`; synthetic signing `P50 <= 100us`, `P99 <= 500us`; `0` violations; no live order endpoints | Readiness |
| `S7_WIRE_LATENCY` | `24 h` probe REST `p95 <= 100 ms` and WS `p95 <= 100 ms`; clock `|offset| < 1000 ms` | Readiness |
| `S7_LIVE_SESSION` | Full `345600s` duration; `windows_complete >= 1151`; `session_valid == true`; `invalidation_reasons == []`; `reconciliation_ok == true`; `reconciliation_diff_micro == 0`; `flatten_failures == 0`; `breaker_trips == 0`; `0` clock-drift/signing errors; unique non-overlapping complete windows | Gated lead `46-b` |
| `S7_POOLED_CONFIRM` | Pool Stage 6 `46-b` `20 ms` (`321w`) + Stage 7 live complete windows; exact equal-block bootstrap; **`BLOCK_CI95_LO_USD_W > $0/w`** | Pooled series (**NO WAIVER**) |
| `S7_RELAYER_SIGNED` | Signed ABI-encoded Deposit Wallet relayer replaces `calldataPreview`; full Rust CI green; dry-run unchanged | Engineering |
| `S7_FILL_AUDIT` | Published live-vs-replay `fill_ratio` and print-classification audit with all required metrics (no numeric threshold) | Report deliverable |

---

## 7. Fill-Rate Audit Specification (`[Plan]`)

**Goal:** Compare live maker fills against the paper simulator on the same windows, and classify live fills against recorded tape prints. This follows [`../../docs/forward-testing/paper-fill-print-test.md`](../../docs/forward-testing/paper-fill-print-test.md), which measured `22` captures / `1,778` fills on campaign `fwd-20261128-cand_b_v1`:
- `542` (`30.48%`) at-price fills, `1,236` (`69.52%`) trade-through fills.
- Among trade-through fills: `726` (`58.74%`) had an earlier print at the exact price, `510` (`41.26%`) had no earlier print at the exact price, `250` (`20.23%`) never printed at the exact price anywhere, `643` (`52.02%`) printed later.
- Both arms behaved the same (`41.52%` vs `40.97%` no earlier print). That test did not size or sign any bias.

**Required metrics (`[Decision]`):**
1. **Run-level `fill_ratio`:** `summary.filled_shares_micro / summary.posted_shares_micro` for live and for same-window replay (with `--queue-decay conservative` and `20 ms`). Raw `fill_ratio` is a posted-shares-weighted ratio, not a per-order fill probability. Report `posted_shares_micro`, `filled_shares_micro`, `partial_fills_count`, `full_fills_count`, `fills_count`, fills per window, and shares per fill.
2. **Per-window comparison:** per-window `fills_count` and filled shares from live and replay `window_end` events on the same complete window slugs. Report live/replay ratio, mean/median per-window difference, percent of windows with `0` live fills, and distribution quantiles.
3. **Fill print classification (live):** reproduce the `paper-fill-print-test.md` method on live `fill` events + raw capture:
   - Match each fill's `fill_ts_ms` to its triggering print using the capture sim clock (not `ts_unix_ms`).
   - Classify the triggering print as at-price or trade-through.
   - For trade-through fills, check all prints at the exact price (same outcome, opposite aggressor side, exact micro-USDC), and classify earlier print / no earlier print / never printed / later print.
   - Report counts and shares overall and by outcome/side. Report Wilson `95%` intervals for the no-earlier-print and never-printed shares; no threshold.
4. **Markouts:** report live `markout_1s_bps` and `markout_5s_bps` with sample counts, and the same for replay, plus `Merge$` vs `Settle$`.

**Output:** `tournament/stage-7/reports/fill-ratio-audit.md`, written only after the gated lead run and replay complete. Any conclusion must state clearly whether live fills skew toward trade-through or never-printed levels. The audit has no numeric pass/fail threshold; it is a required report for Stage 8 review.

---

## 8. Signed ABI Relayer Specification (`[Plan]`)

**[Verified Fact - Current code]** In `crates/execution/src/settlement.rs`:
- `RelayerClient::submit_merge(wallet, target, calldata_preview)` fetches `GET /v1/account/transactions/params?address=<wallet>` without auth headers and without `type=WALLET`.
- It posts `{wallet, nonce, calldataPreview, conditionId, amount}` to `/submit`. `"calldataPreview"` is a human-readable string, not a transaction.
- `poll_until_confirmed` calls `GET /transaction?id=<id>` (wrong route for the Deposit Wallet flow).
- `build_merge_calldata` produces human-readable preview strings. `SettlementWorker::settle_once` with `relayer: None` returns the synthetic `dry-run-no-relayer` receipt.
- `crates/execution/src/eip712.rs` already provides `OrderSigner` (`DepositWallet1271`, `signer_address()`, `maker_address()`), EIP-712 helpers, and alloy `sol!`/`SolStruct` support. No new dependency is needed.

**[Decision - Target behavior]** Replace preview submission with signed Deposit Wallet `Batch` transactions (route verified against Polymarket docs: `trading/wallets-auth#execute-gasless-transactions`, `trading/positions/manage#solidity-3`, `migrate/polymarket-v2/contract-integrations`):

1. **Calldata ABI encoding (`alloy::sol!`):**
   - Protocol V2 (`PolyV2Router`): call `function merge(bytes31 conditionId, uint256 amount)` on `ROUTER_ADDRESS` (`0x12121212006e4CD160D18e3f00711DA5c3372600`). `conditionId` is `bytes31`: hex `0x` + `62` hex chars (32-byte word with zero final byte); reject malformed or non-zero trailing byte. `amount` is `amount_micro` in `6`-decimal base units. Selector = `keccak256("merge(bytes31,uint256)")[0..4]`.
   - Legacy CTF (`CtfV1Merge`): call `function mergePositions(address collateralToken, bytes32 parentCollectionId, bytes32 conditionId, uint256[] partition, uint256 amount)` on `CTF_ADDRESS` (`0x4D97DCd97eC945f40cF65F87097ACe5EA0476045`), with `collateralToken = PUSD_ADDRESS` (`0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB`), `parentCollectionId = 0`, `conditionId`, `partition = [1, 2]`, `amount = amount_micro`.
   - Keep a human-readable preview helper only for display/receipts. `submit_merge` must not accept or send `calldataPreview`.
2. **EIP-712 Deposit Wallet `Batch` signing:**
   - Domain: `{name: "DepositWallet", version: "1", chainId: 137, verifyingContract: <deposit_wallet_address>}`. Reuse `DEPOSIT_WALLET_DOMAIN_NAME`, `DEPOSIT_WALLET_DOMAIN_VERSION`, and `POLYGON_CHAIN_ID`.
   - Types: `Call{target:address, value:uint256, data:bytes}`, `Batch{wallet:address, nonce:uint256, deadline:uint256, calls:Call[]}`; primary type `Batch`.
   - Message: `wallet = <deposit wallet / maker>`, `nonce = <nonce from relayer>`, `deadline = now_unix_secs + 600` (`10` minutes), `calls = [{target: ROUTER_ADDRESS or CTF_ADDRESS, value: 0, data: <ABI calldata>}]`.
   - Sign with the EOA signer key. Add a minimal `OrderSigner` signing method for the `Batch` EIP-712 digest, and expose the signer address. Signature is `65`-byte `0x`-hex.
3. **HTTP flow (all three calls send `RELAYER_API_KEY` and `RELAYER_API_KEY_ADDRESS` headers):**
   - **Nonce:** `GET {base}/v1/account/transactions/params?address=<signer_address>&type=WALLET`. Parse `{address, nonce}`; require a valid non-empty nonce.
   - **Submit:** `POST {base}/submit` with JSON body:
     ```json
     {
       "type": "WALLET",
       "from": "<signer_address>",
       "to": "0x00000000000Fb5C9ADea0298D729A0CB3823Cc07",
       "nonce": "<nonce>",
       "signature": "0x<65-byte sig>",
       "metadata": "Merge positions",
       "depositWalletParams": {
         "depositWallet": "<maker_address>",
         "deadline": "<unix_seconds>",
         "calls": [{"target": "<router_or_ctf>", "value": "0", "data": "0x<abi_calldata>"}]
       }
     }
     ```
     Parse `{transactionID, state}` (accept `transaction_id` alias); reject an empty transaction ID.
   - **Poll:** `GET {base}/v1/account/transactions/<transaction_id>`. Parse `{transaction_id, transaction_hash, state, error_msg}`. Success on `STATE_CONFIRMED` (return `transaction_hash`). Continue on `STATE_NEW`, `STATE_EXECUTED`, `STATE_MINED`. Terminal error on `STATE_FAILED`, `STATE_INVALID` (include `error_msg`). Timeout after `SettlementConfig::max_poll` (`30s` default). Sleep `250 ms` between polls.
4. **API shape changes:** `RelayerClient` takes the signer (or a signer-derived signer key + addresses) at construction. `submit_merge(&self, target: &MergeTarget)` derives `from = signer_address`, `depositWallet = maker_address`. `SettlementWorker::settle_once` dry-run path (`relayer: None`) stays byte-for-byte unchanged. Note: a real merge requires the Deposit Wallet to have `PositionManager.setApprovalForAll(ROUTER, true)`; this is an operational pre-flight requirement for any future live wallet, not part of Stage 7 (zero real capital).

**Required tests (`wiremock`, `crates/execution/src/settlement.rs`):**
1. Nonce request asserts method, path `/v1/account/transactions/params`, query `address=<signer>&type=WALLET`, auth headers present, and parses nonce.
2. Submit request asserts `POST /submit`, auth headers, and the full JSON envelope: `type == "WALLET"`, `from == signer`, `to == 0x00000000000Fb5C9ADea0298D729A0CB3823Cc07`, `nonce`, `metadata` string, `depositWalletParams.depositWallet == maker`, `deadline` near `now + 600`, one call with `value == "0"`, `target` correct per protocol version, and `data` starts with the correct selector and ABI-decodes back to `(conditionId, amount)` / `(pUSD, 0, conditionId, [1,2], amount)`.
3. Recovered signature matches the signer address and verifies against the `DepositWallet` EIP-712 `Batch` digest with `verifyingContract == maker` (deposit wallet).
4. Poll flow: `STATE_NEW` -> `STATE_EXECUTED` -> `STATE_CONFIRMED` returns `transaction_hash`; `STATE_FAILED` and `STATE_INVALID` return errors including `error_msg`; timeout returns an error; poll sends auth headers and uses `/v1/account/transactions/<id>`.
5. V2 `bytes31` validation rejects invalid hex, wrong length, and non-zero trailing byte.
6. Dry-run `settle_once` still returns `dry-run-no-relayer` and issues no HTTP request.

**Verification gate for the relayer PR:** `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace`. Record results in `tournament/stage-7/reports/relayer-implementation.md`.

---

## 9. Decision Matrix (Post-Read, No Waiver)

| Outcome | Action |
| :--- | :--- |
| **All `6` blocking gates pass**, including pooled `BLOCK_CI95_LO_USD_W > $0/w`, signed relayer merged, and fill audit published | **Stage 7 PASS.** Candidate `46-b` is confirmed for Stage 8 design review. `canary-live` remains hard-gated off until a separate operator-approved Tier 3 contract. |
| **Readiness gates pass, pooled `BLOCK_CI95_LO_USD_W <= $0/w`** | **Stage 7 NO_GO for live confirmation.** Do not extend the run or re-tune `46-b` after seeing live data. Do not lift `canary-live`. Return to research with a new pre-registered hypothesis. |
| **Any readiness/integrity gate fails** (`S7_EXEC_DRY_RUN`, `S7_WIRE_LATENCY`, `S7_LIVE_SESSION`) | Fix the infrastructure or engineering defect and rerun full pre-flight + a fresh `345600s` campaign. No partial session data enters the pool. |
| **Relayer or fill audit incomplete** | Stage 7 stays open. Do not merge an unsigned preview relayer or skip the audit. |

---

## 10. Deliverables & Deferred Items

**Reports (`reports/`):**
- `live-paper.md`: binary SHA-256, manifest hashes, readiness gate evidence, `46-b` live summary, pooled bootstrap table, reproducibility input hashes.
- `fill-ratio-audit.md`: metrics from section 7.
- `relayer-implementation.md`: change summary and Rust verification output.

**Checklist (`checklists/`):**
- `live-readiness.md`: pre-flight items from section 5.1 with evidence paths and pass/fail marks.

**Deferred (out of scope for Stage 7):**
1. AWS `eu-west-2` London `5 ms` arm: blocked until Polymarket KYC/KYB approval. Stage 7 runs Ireland `20 ms` only.
2. Live `65-b` run: skipped. Offline replay of Stage 7 windows can measure `65-b` later as a diagnostic only; it cannot change the `46-b` gate.
3. `canary-live` real-capital deployment (Stage 8/Tier 3): requires a new operator-approved plan, wallet funding, `setApprovalForAll(ROUTER, true)`, and explicit authorization. Still hard-gated off in `crates/cli/src/exec_cmd.rs`.
4. Real relayer transaction execution against a funded wallet: the Stage 7 relayer work is verified offline with mocked HTTP and signed calldata only (zero real capital).
