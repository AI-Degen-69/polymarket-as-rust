# Stage 7 Signed Relayer Implementation (`S7_RELAYER_SIGNED`)

- **Date:** `2026-12-18`
- **Branch:** `feat/stage7-signed-relayer`
- **Scope:** Stage 7 preparation only ([PLAN.md](../PLAN.md) §8). Stage 7 stays `LOCKED - PRE-REGISTERED (2026-12-18)`. No live order, no real capital, no wallet keys or relayer API keys used.
- **Sources checked:** Polymarket docs `/trading/wallets-auth` (fetch `WALLET` nonce, sign `DepositWallet` EIP-712 `Batch`, `POST /submit`, poll `GET /v1/account/transactions/<id>`), `/trading/positions/manage` (V2 `merge(bytes31,uint256)` and CTF `mergePositions(...)`), and Alloy 1.6/1.7 `sol!`, `SolCall`, `SolStruct`, `eip712_domain!` (workspace requirement `1.6`, lock resolves `1.8.3`).

## Change Summary

| File | Change |
| :--- | :--- |
| `crates/execution/src/eip712.rs` | Added EIP-712 `Call { target, value, data }` and `Batch { wallet, nonce, deadline, calls }` structs. Added `chain_id` to `DepositWalletConstants`. Added `OrderSigner::sign_deposit_wallet_batch`, signing under domain `{name: "DepositWallet", version: "1", chainId: 137, verifyingContract: maker_address}` with the EOA signer key and returning a `65`-byte `0x`-hex signature. |
| `crates/execution/src/settlement.rs` | Replaced preview submission with signed ABI calldata and Deposit Wallet batch submission. Added `sol!` ABI calls `merge(bytes31,uint256)` and `mergePositions(address,bytes32,bytes32,uint256[],uint256)`. Added strict V2 `bytes31` validation (31 bytes / 62 hex chars, or 64 chars with zero trailing byte). `RelayerClient` now takes the `OrderSigner`. Nonce fetch uses `GET /v1/account/transactions/params?address=<eoa>&type=WALLET`; submit uses `POST /submit` with the `WALLET` envelope and `depositWalletParams`; poll uses `GET /v1/account/transactions/<transaction_id>`. All three requests send `RELAYER_API_KEY` and `RELAYER_API_KEY_ADDRESS`. Poll returns `transaction_hash` on `STATE_CONFIRMED`, continues on `STATE_NEW`/`STATE_EXECUTED`/`STATE_MINED`, and fails on `STATE_FAILED`/`STATE_INVALID` with `error_msg`. `build_merge_calldata` remains only as a display/dry-run preview helper. |
| `crates/execution/src/lib.rs` | Re-exported `Batch`, `Call`, and `DEPOSIT_WALLET_RELAYER_ADDRESS`. |

**Address role note:** The relayer `from`, nonce query `address`, and `RELAYER_API_KEY_ADDRESS` use the EOA signer address (`OrderSigner::eoa_address()`). `depositWallet` and the signed `Batch.wallet` / `verifyingContract` use the maker/deposit wallet address (`OrderSigner::maker_address()`). For `WalletMode::DepositWallet1271`, `OrderSigner::signer_address()` returns the deposit wallet (maker), so using it as the relayer `from` would conflate the EOA signer with the deposit wallet and contradict the relayer docs. The signature recovery test confirms `recovered == eoa_address() == from`.

**Dry-run unchanged:** `SettlementWorker` with `relayer: None` still returns the synthetic `dry-run-no-relayer` receipt and makes no HTTP request (`crates/cli/src/exec_cmd.rs` dry-run wiring unchanged).

## Required Test Coverage

All PLAN §8 test items live in `crates/execution/src/settlement.rs` under `mod tests`:

1. `relayer_submit_and_confirm_flow` — asserts nonce method/path/query/auth headers/parsing, submit envelope and auth headers, `depositWalletParams.depositWallet == maker`, `from == signer`, `to == DEPOSIT_WALLET_RELAYER_ADDRESS`, message metadata, `deadline` within `now + 600`, no `calldataPreview`, V2 selector and ABI decode `(conditionId, amount)`, EIP-712 `Batch` signature recovery, and poll route/auth.
2. `relayer_submit_ctf_abi_encodes_merge_positions` — asserts CTF target, selector, and ABI decode `(pUSD, 0, conditionId, [1, 2], amount)`.
3. `relayer_poll_states_errors_and_timeout` — asserts `STATE_NEW -> STATE_MINED -> STATE_EXECUTED -> STATE_CONFIRMED` returns `transaction_hash`, `STATE_FAILED` and `STATE_INVALID` errors include `error_msg`, timeout errors, and auth headers on every poll.
4. `v2_bytes31_validation_rejects_bad_condition_ids` — rejects invalid hex, wrong length, missing prefix, and non-zero trailing byte; encoder rejects the malformed target.
5. `dry_run_worker_returns_synthetic_receipt_without_http` — asserts `dry-run-no-relayer`, zero HTTP requests, in-flight reservation, direct-mode gas floor guard, and deferred empty snapshot.
6. Existing merge dispatch, confirmed-only threshold, gas/preflight/wallet checks, and secret-redaction tests remain green.

## Verification Gate

Run in `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust` on `2026-12-18`:

| Command | Exit | Result |
| :--- | :--- | :--- |
| `cargo fmt --all -- --check` | `0` | Clean |
| `cargo clippy --workspace --all-targets -- -D warnings` | `0` | Clean |
| `cargo test --workspace` | `0` | `358` passed, `0` failed, `0` ignored across all workspace test binaries and doc-tests |

Execution crate relayer/settlement tests specifically: `9` passed, `0` failed.

Note: Remote GitHub Actions CI on the pull request is the final `S7_RELAYER_SIGNED` confirmation; Stage 7 remains locked until the relayer PR merges and later readiness gates run.
