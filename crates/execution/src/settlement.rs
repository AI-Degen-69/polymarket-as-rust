//! Settlement worker: confirmed-balance merge dispatch, gasless relayer path,
//! pre-flight approval checks, and wallet-type verification.
//!
//! Plan refs: Phase 5 Slice 6 (`src/settlement.rs`, relayer + approval + wallet
//! checks, merge-before-CONFIRMED guard).

use std::str::FromStr;
use std::time::Duration;

use alloy::primitives::{Address, Bytes, FixedBytes, U256};
use alloy::sol;
use alloy::sol_types::SolCall;
use core_types::market::{MarketDescriptor, ProtocolVersion, WalletMode};
use secrecy::{ExposeSecret, SecretString};
use serde::{Deserialize, Serialize};

use crate::eip712::{Call, OrderSigner};
use crate::error::ExecutionError;
use crate::user_ws::OrderRegistrySnapshot;

sol! {
    function merge(bytes31 conditionId, uint256 amount);
    function mergePositions(
        address collateralToken,
        bytes32 parentCollectionId,
        bytes32 conditionId,
        uint256[] partition,
        uint256 amount
    );
}

/// Canonical Polygon contract addresses (plan §1.1, finding C12).
pub const ROUTER_ADDRESS: &str = "0x12121212006e4CD160D18e3f00711DA5c3372600";
/// Legacy CTF exchange contract.
pub const CTF_ADDRESS: &str = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045";
/// pUSD (Polygon) ERC-20 used by CTF `mergePositions`.
pub const PUSD_ADDRESS: &str = "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB";
/// Gasless relayer v2 base URL.
pub const DEFAULT_RELAYER_URL: &str = "https://relayer-v2.polymarket.com";
/// Relayer `to` entrypoint for Deposit Wallet batches.
pub const DEPOSIT_WALLET_RELAYER_ADDRESS: &str = "0x00000000000Fb5C9ADea0298D729A0CB3823Cc07";
/// Minimum merge batch in micro-shares (5 shares default).
pub const DEFAULT_MIN_BATCH_MICRO: u64 = 5_000_000;
/// Deposit Wallet batch deadline window in seconds.
const BATCH_DEADLINE_SECS: u64 = 600;

/// Merge dispatch target derived from [`MarketDescriptor::version`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MergeTarget {
    /// Protocol V2: `Router.merge(conditionId, amount)`.
    PolyV2Router {
        condition_id: String,
        amount_micro: u64,
    },
    /// Legacy CTF: `CTF.mergePositions(pUSD, 0, conditionId, [1,2], amount)`.
    CtfV1Merge {
        condition_id: String,
        amount_micro: u64,
    },
}

/// Selects the on-chain merge entrypoint for `market`.
#[must_use]
pub fn merge_target_for_market(market: &MarketDescriptor, amount_micro: u64) -> MergeTarget {
    match market.version {
        ProtocolVersion::PolyV2 => MergeTarget::PolyV2Router {
            condition_id: market.condition_id.clone(),
            amount_micro,
        },
        ProtocolVersion::CtfV1 => MergeTarget::CtfV1Merge {
            condition_id: market.condition_id.clone(),
            amount_micro,
        },
    }
}

/// Builds deterministic human-readable merge calldata for dry-run previews.
///
/// Real submission ABI-encodes the same target arguments; this preview keeps
/// the exact pair visible without requiring an RPC node.
#[must_use]
pub fn build_merge_calldata(target: &MergeTarget) -> String {
    match target {
        MergeTarget::PolyV2Router {
            condition_id,
            amount_micro,
        } => {
            format!(
                "Router.merge(conditionId={condition_id}, amount={amount_micro}) [{ROUTER_ADDRESS}]"
            )
        }
        MergeTarget::CtfV1Merge {
            condition_id,
            amount_micro,
        } => {
            format!(
                "CTF.mergePositions(pUSD={PUSD_ADDRESS}, conditionId={condition_id}, indexSets=[1,2], amount={amount_micro}) [{CTF_ADDRESS}]"
            )
        }
    }
}

fn address_hex(address: Address) -> String {
    format!("{address:#x}")
}

fn parse_v2_condition_id(raw: &str) -> Result<FixedBytes<31>, ExecutionError> {
    let trimmed = raw.trim();
    let hex_str = trimmed.strip_prefix("0x").ok_or_else(|| {
        ExecutionError::Settlement(format!("V2 condition_id missing 0x prefix: '{raw}'"))
    })?;
    let bytes = match hex_str.len() {
        62 => hex::decode(hex_str).map_err(|err| {
            ExecutionError::Settlement(format!("V2 condition_id invalid hex '{raw}': {err}"))
        })?,
        64 => {
            let word = hex::decode(hex_str).map_err(|err| {
                ExecutionError::Settlement(format!("V2 condition_id invalid hex '{raw}': {err}"))
            })?;
            if word.get(31).copied() != Some(0) {
                return Err(ExecutionError::Settlement(format!(
                    "V2 condition_id '{raw}' has non-zero trailing byte"
                )));
            }
            word.get(..31)
                .ok_or_else(|| {
                    ExecutionError::Settlement(format!("V2 condition_id wrong length '{raw}'"))
                })?
                .to_vec()
        }
        _ => {
            return Err(ExecutionError::Settlement(format!(
                "V2 condition_id '{raw}' must be 31 bytes (62 hex chars) or a 32-byte word with zero trailing byte"
            )));
        }
    };
    let raw_bytes = bytes.get(..31).ok_or_else(|| {
        ExecutionError::Settlement(format!("V2 condition_id wrong length '{raw}'"))
    })?;
    let mut out = [0u8; 31];
    out.copy_from_slice(raw_bytes);
    Ok(FixedBytes::from(out))
}

fn parse_ctf_condition_id(raw: &str) -> Result<FixedBytes<32>, ExecutionError> {
    let trimmed = raw.trim();
    let hex_str = trimmed.strip_prefix("0x").ok_or_else(|| {
        ExecutionError::Settlement(format!("CTF condition_id missing 0x prefix: '{raw}'"))
    })?;
    if hex_str.len() != 64 {
        return Err(ExecutionError::Settlement(format!(
            "CTF condition_id '{raw}' must be 32 bytes (64 hex chars)"
        )));
    }
    let bytes = hex::decode(hex_str).map_err(|err| {
        ExecutionError::Settlement(format!("CTF condition_id invalid hex '{raw}': {err}"))
    })?;
    let raw_bytes = bytes.get(..32).ok_or_else(|| {
        ExecutionError::Settlement(format!("CTF condition_id wrong length '{raw}'"))
    })?;
    let mut out = [0u8; 32];
    out.copy_from_slice(raw_bytes);
    Ok(FixedBytes::from(out))
}

fn merge_target_address(target: &MergeTarget) -> Result<Address, ExecutionError> {
    let raw = match target {
        MergeTarget::PolyV2Router { .. } => ROUTER_ADDRESS,
        MergeTarget::CtfV1Merge { .. } => CTF_ADDRESS,
    };
    raw.parse::<Address>()
        .map_err(|err| ExecutionError::Settlement(format!("invalid merge target '{raw}': {err}")))
}

/// ABI-encodes the real on-chain merge call for `target`.
fn encode_merge_calldata(target: &MergeTarget) -> Result<Vec<u8>, ExecutionError> {
    match target {
        MergeTarget::PolyV2Router {
            condition_id,
            amount_micro,
        } => {
            let call = mergeCall {
                conditionId: parse_v2_condition_id(condition_id)?,
                amount: U256::from(*amount_micro),
            };
            Ok(call.abi_encode())
        }
        MergeTarget::CtfV1Merge {
            condition_id,
            amount_micro,
        } => {
            let collateral_token = PUSD_ADDRESS.parse::<Address>().map_err(|err| {
                ExecutionError::Settlement(format!("invalid pUSD address '{PUSD_ADDRESS}': {err}"))
            })?;
            let call = mergePositionsCall {
                collateralToken: collateral_token,
                parentCollectionId: FixedBytes::ZERO,
                conditionId: parse_ctf_condition_id(condition_id)?,
                partition: vec![U256::from(1u64), U256::from(2u64)],
                amount: U256::from(*amount_micro),
            };
            Ok(call.abi_encode())
        }
    }
}

fn now_unix_secs() -> Result<u64, ExecutionError> {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs())
        .map_err(|err| ExecutionError::Settlement(format!("system clock before epoch: {err}")))
}

/// Decision emitted by [`decide_settlement`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SettlementDecision {
    /// `true` when a merge may proceed now.
    pub should_settle: bool,
    /// Pairable `CONFIRMED` amount in micro-shares.
    pub amount_micro: u64,
    /// Machine-readable reason (`ready`, `below-threshold`, `no-pairs`).
    pub reason: &'static str,
}

/// Decides whether confirmed balances are mergeable.
///
/// Only `CONFIRMED` fills count (`snapshot.pairable_confirmed()`), so a fill
/// stuck at `MATCHED`/`MINED` defers automatically (adversarial test 4).
#[must_use]
pub fn decide_settlement(
    snapshot: &OrderRegistrySnapshot,
    min_batch_micro: u64,
) -> SettlementDecision {
    let pairable = snapshot.pairable_confirmed();
    if pairable == 0 {
        return SettlementDecision {
            should_settle: false,
            amount_micro: 0,
            reason: "no-pairs",
        };
    }
    if pairable < min_batch_micro {
        return SettlementDecision {
            should_settle: false,
            amount_micro: pairable,
            reason: "below-threshold",
        };
    }
    SettlementDecision {
        should_settle: true,
        amount_micro: pairable,
        reason: "ready",
    }
}

/// Dynamic gas-batching floor: `N_min = ceil(10 * TxCost_gas / s_star)`.
///
/// Prevents dust merges where gas dwarfs the captured spread.
pub fn min_batch_for_gas(
    tx_cost_usdc_micro: u64,
    spread_star_usd: f64,
) -> Result<u64, ExecutionError> {
    if !spread_star_usd.is_finite() || spread_star_usd <= 0.0 {
        return Err(ExecutionError::Settlement(format!(
            "invalid s_star {spread_star_usd}"
        )));
    }
    let need = (10.0 * tx_cost_usdc_micro as f64 / spread_star_usd).ceil();
    if !need.is_finite() || need < 0.0 || need > u64::MAX as f64 {
        return Err(ExecutionError::Settlement(
            "gas batch floor out of range".to_string(),
        ));
    }
    Ok(need as u64)
}

/// Pre-flight ERC-20 / ERC-1155 approval state observed at startup.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ApprovalState {
    /// Observed pUSD allowance for the settlement spender (micro-USDC).
    pub pusd_allowance_micro: u64,
    /// Allowance required to cover the merge batch (micro-USDC).
    pub pusd_needed_micro: u64,
    /// Result of ERC-1155 `isApprovedForAll(operator)`.
    pub erc1155_approved: bool,
}

/// Verifies approvals before live quoting is enabled.
pub fn check_preflight(state: &ApprovalState) -> Result<(), ExecutionError> {
    if !state.erc1155_approved {
        return Err(ExecutionError::Settlement(
            "pre-flight: ERC-1155 isApprovedForAll == false".to_string(),
        ));
    }
    if state.pusd_allowance_micro < state.pusd_needed_micro {
        return Err(ExecutionError::Settlement(format!(
            "pre-flight: pUSD allowance {} < needed {}",
            state.pusd_allowance_micro, state.pusd_needed_micro
        )));
    }
    Ok(())
}

/// Verifies the configured [`WalletMode`] against read-only on-chain/profile data.
///
/// `eth_code_len` is the byte length returned by `eth_getCode(wallet)`;
/// `profile_sig_type` is the `sig_type` reported by the Polymarket profile API.
pub fn verify_wallet_type(
    expected: WalletMode,
    maker_address: &str,
    eth_code_len: usize,
    profile_sig_type: Option<u8>,
) -> Result<(), ExecutionError> {
    if maker_address.trim().is_empty() {
        return Err(ExecutionError::Settlement(
            "wallet verification: empty maker address".to_string(),
        ));
    }
    let is_contract = eth_code_len > 0;
    let expected_sig = expected.as_u8();

    match expected {
        WalletMode::Eoa => {
            if is_contract {
                return Err(ExecutionError::Settlement(
                    "wallet verification: EOA mode but eth_getCode is non-empty".to_string(),
                ));
            }
            if let Some(reported) = profile_sig_type
                && reported != expected_sig
            {
                return Err(ExecutionError::Settlement(format!(
                    "wallet type mismatch: configured EOA sig_type=0 but profile reports {reported}"
                )));
            }
        }
        WalletMode::PolyProxy | WalletMode::GnosisSafe | WalletMode::DepositWallet1271 => {
            if !is_contract {
                return Err(ExecutionError::Settlement(format!(
                    "wallet verification: {expected:?} expects contract code, got empty eth_getCode"
                )));
            }
            let Some(reported) = profile_sig_type else {
                return Err(ExecutionError::Settlement(format!(
                    "wallet verification: profile sig_type required for contract wallet {expected:?}"
                )));
            };
            if reported != expected_sig {
                return Err(ExecutionError::Settlement(format!(
                    "wallet type mismatch: configured sig_type={expected_sig} but profile reports {reported}"
                )));
            }
        }
    }
    Ok(())
}

/// Relayer transaction parameters fetched from
/// `GET /v1/account/transactions/params`.
#[derive(Debug, Clone, Deserialize)]
struct TxParamsResponse {
    #[serde(default)]
    nonce: String,
}

/// Relayer submit response (`submit` returns a tracking ID + state).
#[derive(Debug, Clone, Deserialize, Serialize)]
struct RelayerSubmitResponse {
    #[serde(alias = "transactionID", alias = "transactionId", alias = "id")]
    transaction_id: String,
    #[serde(default)]
    state: String,
}

/// Relayer transaction record from
/// `GET /v1/account/transactions/<transaction_id>`.
#[derive(Debug, Clone, Deserialize)]
struct RelayerTxRecord {
    #[serde(default, alias = "transactionID", alias = "transactionId")]
    transaction_id: String,
    #[serde(
        default,
        alias = "transactionHash",
        alias = "txHash",
        alias = "tx_hash"
    )]
    transaction_hash: Option<String>,
    #[serde(default)]
    state: String,
    #[serde(default, alias = "errorMsg", alias = "error")]
    error_msg: Option<String>,
}

/// Minimal gasless relayer v2 client (base URL is mockable in tests).
#[derive(Clone)]
pub struct RelayerClient {
    base_url: String,
    http: reqwest::Client,
    api_key: SecretString,
    signer: OrderSigner,
    signer_address: Address,
}

impl std::fmt::Debug for RelayerClient {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("RelayerClient([REDACTED])")
    }
}

impl RelayerClient {
    /// Creates a relayer client bound to `signer`. Secrets stay in [`SecretString`].
    pub fn new(
        base_url: impl Into<String>,
        api_key: SecretString,
        signer: OrderSigner,
    ) -> Result<Self, ExecutionError> {
        let http = reqwest::Client::builder()
            .tcp_nodelay(true)
            .connect_timeout(Duration::from_millis(2000))
            .timeout(Duration::from_millis(5000))
            .build()?;
        // Relayer auth/from/nonce use the EOA signer; depositWallet is the maker.
        let signer_address = signer.eoa_address();
        Ok(Self {
            base_url: base_url.into().trim_end_matches('/').to_string(),
            http,
            api_key,
            signer,
            signer_address,
        })
    }

    fn with_auth(&self, request: reqwest::RequestBuilder) -> reqwest::RequestBuilder {
        request
            .header("RELAYER_API_KEY", self.api_key.expose_secret())
            .header("RELAYER_API_KEY_ADDRESS", address_hex(self.signer_address))
    }

    async fn fetch_nonce(&self, wallet: Address) -> Result<String, ExecutionError> {
        let url = format!(
            "{}/v1/account/transactions/params?address={}&type=WALLET",
            self.base_url,
            address_hex(wallet)
        );
        let resp = self.with_auth(self.http.get(&url)).send().await?;
        let status = resp.status();
        let text = resp.text().await?;
        if !status.is_success() {
            return Err(ExecutionError::Rest {
                status_code: Some(status.as_u16()),
                detail: format!("relayer params failed: {text}"),
            });
        }
        let parsed: TxParamsResponse =
            serde_json::from_str(&text).map_err(|err| ExecutionError::Rest {
                status_code: Some(status.as_u16()),
                detail: format!("relayer params parse '{text}': {err}"),
            })?;
        let nonce = parsed.nonce.trim().to_string();
        if nonce.is_empty() {
            return Err(ExecutionError::Rest {
                status_code: Some(status.as_u16()),
                detail: "relayer params returned empty nonce".to_string(),
            });
        }
        Ok(nonce)
    }

    /// Submits a signed Deposit Wallet `Batch` merge and returns the tracking transaction ID.
    pub async fn submit_merge(&self, target: &MergeTarget) -> Result<String, ExecutionError> {
        let calldata = encode_merge_calldata(target)?;
        let target_address = merge_target_address(target)?;
        let deposit_wallet = self.signer.maker_address();
        let nonce = self.fetch_nonce(self.signer_address).await?;
        let nonce_value = U256::from_str(&nonce).map_err(|err| {
            ExecutionError::Settlement(format!("invalid relayer nonce '{nonce}': {err}"))
        })?;
        let deadline = now_unix_secs()?.saturating_add(BATCH_DEADLINE_SECS);
        let call = Call {
            target: target_address,
            value: U256::ZERO,
            data: Bytes::from(calldata.clone()),
        };
        let signature =
            self.signer
                .sign_deposit_wallet_batch(nonce_value, U256::from(deadline), vec![call])?;
        let body = serde_json::json!({
            "type": "WALLET",
            "from": address_hex(self.signer_address),
            "to": DEPOSIT_WALLET_RELAYER_ADDRESS,
            "nonce": nonce,
            "signature": signature,
            "metadata": "Merge positions",
            "depositWalletParams": {
                "depositWallet": address_hex(deposit_wallet),
                "deadline": deadline.to_string(),
                "calls": [{
                    "target": address_hex(target_address),
                    "value": "0",
                    "data": format!("0x{}", hex::encode(calldata)),
                }],
            },
        });
        let url = format!("{}/submit", self.base_url);
        let resp = self
            .with_auth(self.http.post(&url))
            .json(&body)
            .send()
            .await?;
        let status = resp.status();
        let text = resp.text().await?;
        if !status.is_success() {
            return Err(ExecutionError::Rest {
                status_code: Some(status.as_u16()),
                detail: format!("relayer submit failed: {text}"),
            });
        }
        let parsed: RelayerSubmitResponse =
            serde_json::from_str(&text).map_err(|err| ExecutionError::Rest {
                status_code: Some(status.as_u16()),
                detail: format!("relayer submit parse '{text}': {err}"),
            })?;
        if parsed.transaction_id.trim().is_empty() {
            return Err(ExecutionError::Rest {
                status_code: Some(status.as_u16()),
                detail: "relayer submit returned empty transaction ID".to_string(),
            });
        }
        Ok(parsed.transaction_id)
    }

    /// Polls `GET /v1/account/transactions/<transaction_id>` until `STATE_CONFIRMED` or timeout.
    /// Returns the onchain transaction hash.
    pub async fn poll_until_confirmed(
        &self,
        transaction_id: &str,
        max_wait: Duration,
    ) -> Result<String, ExecutionError> {
        let deadline = std::time::Instant::now() + max_wait;
        let url = format!("{}/v1/account/transactions/{transaction_id}", self.base_url);
        loop {
            let resp = self.with_auth(self.http.get(&url)).send().await?;
            let status = resp.status();
            let text = resp.text().await?;
            if !status.is_success() {
                return Err(ExecutionError::Rest {
                    status_code: Some(status.as_u16()),
                    detail: format!("relayer transaction poll failed: {text}"),
                });
            }
            let record: RelayerTxRecord =
                serde_json::from_str(&text).map_err(|err| ExecutionError::Rest {
                    status_code: Some(status.as_u16()),
                    detail: format!("relayer transaction parse '{text}': {err}"),
                })?;
            if !record.transaction_id.is_empty() && record.transaction_id != transaction_id {
                return Err(ExecutionError::Settlement(format!(
                    "relayer returned transaction_id {} for requested {transaction_id}",
                    record.transaction_id
                )));
            }
            let state = record.state.trim().to_ascii_uppercase();
            match state.as_str() {
                "STATE_CONFIRMED" => {
                    return record
                        .transaction_hash
                        .filter(|hash| !hash.trim().is_empty())
                        .ok_or_else(|| {
                            ExecutionError::Settlement(format!(
                                "relayer tx {transaction_id} confirmed without transaction_hash"
                            ))
                        });
                }
                "STATE_FAILED" | "STATE_INVALID" => {
                    let reason = record
                        .error_msg
                        .unwrap_or_else(|| "no error_msg".to_string());
                    return Err(ExecutionError::Settlement(format!(
                        "relayer tx {transaction_id} terminal failure: {state}: {reason}"
                    )));
                }
                _ => {}
            }
            if std::time::Instant::now() >= deadline {
                return Err(ExecutionError::Settlement(format!(
                    "relayer tx {transaction_id} not confirmed within {max_wait:?}"
                )));
            }
            tokio::time::sleep(Duration::from_millis(250)).await;
        }
    }
}

/// Settlement worker configuration.
#[derive(Debug, Clone)]
pub struct SettlementConfig {
    /// Minimum `CONFIRMED` pairable micro-shares before a merge is attempted.
    pub min_batch_micro: u64,
    /// Maximum relayer confirmation wait.
    pub max_poll: Duration,
    /// When true, enables direct settlement fallback checking dynamic gas floor.
    pub direct_mode: bool,
    /// Dynamic gas floor in micro-shares: N_min = ceil(10 * TxCost_gas / s*).
    pub min_batch_for_gas: u64,
}

impl Default for SettlementConfig {
    fn default() -> Self {
        Self {
            min_batch_micro: DEFAULT_MIN_BATCH_MICRO,
            max_poll: Duration::from_secs(30),
            direct_mode: false,
            min_batch_for_gas: DEFAULT_MIN_BATCH_MICRO,
        }
    }
}

/// Confirmed settlement receipt.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SettlementReceipt {
    /// Relayer tracking hash / transaction hash.
    pub tx_hash: String,
    /// Merged amount in micro-shares.
    pub amount_micro: u64,
    /// Human-readable merge target.
    pub target: String,
}

/// Background worker merging only `CONFIRMED` pairable balances.
pub struct SettlementWorker {
    config: SettlementConfig,
    market: MarketDescriptor,
    relayer: Option<RelayerClient>,
    in_flight_micro: std::sync::atomic::AtomicU64,
}

impl SettlementWorker {
    /// Creates a worker. `relayer` is `None` for dry-run previews.
    ///
    /// `_wallet` is retained for caller compatibility; the signed relayer derives
    /// `depositWallet` from its [`OrderSigner::maker_address`].
    #[must_use]
    pub fn new(
        config: SettlementConfig,
        market: MarketDescriptor,
        _wallet: String,
        relayer: Option<RelayerClient>,
    ) -> Self {
        Self {
            config,
            market,
            relayer,
            in_flight_micro: std::sync::atomic::AtomicU64::new(0),
        }
    }

    /// Current decision for `snapshot` (never settles `MATCHED`-only fills).
    /// Subtracts any in-flight merge amounts that have not yet confirmed.
    #[must_use]
    pub fn decision(&self, snapshot: &OrderRegistrySnapshot) -> SettlementDecision {
        let in_flight = self
            .in_flight_micro
            .load(std::sync::atomic::Ordering::SeqCst);
        let pairable = snapshot.pairable_confirmed();
        let available = pairable.saturating_sub(in_flight);
        if available < self.config.min_batch_micro {
            return SettlementDecision {
                should_settle: false,
                amount_micro: 0,
                reason: if in_flight > 0 && pairable >= self.config.min_batch_micro {
                    "in-flight-reservation"
                } else if pairable == 0 {
                    "no-pairs"
                } else {
                    "below-threshold"
                },
            };
        }
        SettlementDecision {
            should_settle: true,
            amount_micro: available,
            reason: "confirmed-threshold-met",
        }
    }

    /// Deterministic calldata preview for `amount_micro`.
    #[must_use]
    pub fn preview_calldata(&self, amount_micro: u64) -> String {
        build_merge_calldata(&merge_target_for_market(&self.market, amount_micro))
    }

    /// Attempts one merge if [`Self::decision`] is ready.
    ///
    /// Returns `Ok(None)` when below threshold (defer, including `MATCHED`-only
    /// fills). Dry-run workers without a relayer return a synthetic receipt so
    /// the exec trace can verify calldata without spending gas.
    pub async fn settle_once(
        &self,
        snapshot: &OrderRegistrySnapshot,
    ) -> Result<Option<SettlementReceipt>, ExecutionError> {
        let decision = self.decision(snapshot);
        if !decision.should_settle {
            return Ok(None);
        }

        if self.config.direct_mode && decision.amount_micro < self.config.min_batch_for_gas {
            return Err(ExecutionError::Settlement(format!(
                "Direct settlement batch {} < dynamic gas floor {}",
                decision.amount_micro, self.config.min_batch_for_gas
            )));
        }

        let amount = decision.amount_micro;
        self.in_flight_micro
            .fetch_add(amount, std::sync::atomic::Ordering::SeqCst);

        let target = merge_target_for_market(&self.market, amount);
        let preview = build_merge_calldata(&target);
        let Some(relayer) = self.relayer.as_ref() else {
            self.in_flight_micro
                .fetch_sub(amount, std::sync::atomic::Ordering::SeqCst);
            return Ok(Some(SettlementReceipt {
                tx_hash: "dry-run-no-relayer".to_string(),
                amount_micro: amount,
                target: preview,
            }));
        };

        let tx_id = match relayer.submit_merge(&target).await {
            Ok(id) => id,
            Err(e) => {
                self.in_flight_micro
                    .fetch_sub(amount, std::sync::atomic::Ordering::SeqCst);
                return Err(e);
            }
        };

        let tx_hash = match relayer
            .poll_until_confirmed(&tx_id, self.config.max_poll)
            .await
        {
            Ok(hash) => {
                self.in_flight_micro
                    .fetch_sub(amount, std::sync::atomic::Ordering::SeqCst);
                hash
            }
            Err(e) => {
                self.in_flight_micro
                    .fetch_sub(amount, std::sync::atomic::Ordering::SeqCst);
                return Err(e);
            }
        };

        Ok(Some(SettlementReceipt {
            tx_hash,
            amount_micro: amount,
            target: preview,
        }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::eip712::{
        Batch, DEPOSIT_WALLET_DOMAIN_NAME, DEPOSIT_WALLET_DOMAIN_VERSION, POLYGON_CHAIN_ID,
    };
    use alloy::primitives::Signature;
    use alloy::sol_types::{SolStruct, eip712_domain};
    use core_types::money::{FeeSchedule, MicroUsdc, SharesMicro};
    use secrecy::SecretString;
    use wiremock::matchers::{body_partial_json, header, method, path, query_param};
    use wiremock::{Mock, MockServer, Request, ResponseTemplate};

    type TestResult = Result<(), Box<dyn std::error::Error>>;

    fn test_market(version: ProtocolVersion) -> MarketDescriptor {
        MarketDescriptor {
            condition_id: match version {
                ProtocolVersion::PolyV2 => format!("0x{}", "ab".repeat(31)),
                ProtocolVersion::CtfV1 => format!("0x{}", "22".repeat(32)),
            },
            slug: "btc-5m".to_string(),
            question: "q".to_string(),
            version,
            neg_risk: false,
            asset_id_up: "111".to_string(),
            asset_id_dn: "222".to_string(),
            tick_size_micro: MicroUsdc::from_raw(10_000),
            min_order_size_micro: SharesMicro::from_raw(5_000_000),
            taker_delay_ms: 50,
            fee_schedule: FeeSchedule::btc_5m_default(),
            start_ts_ms: 1000,
            expiry_ts_ms: 301_000,
        }
    }

    fn confirmed_snapshot(up: i64, dn: i64) -> OrderRegistrySnapshot {
        OrderRegistrySnapshot {
            confirmed_up: up,
            confirmed_dn: dn,
            ..OrderRegistrySnapshot::default()
        }
    }

    fn test_wallet() -> Address {
        Address::from([0x11u8; 20])
    }

    fn test_signer() -> Result<OrderSigner, Box<dyn std::error::Error>> {
        let signer =
            OrderSigner::new_ephemeral(WalletMode::DepositWallet1271, Some(test_wallet()))?;
        assert_eq!(signer.maker_address(), test_wallet());
        assert_ne!(signer.eoa_address(), test_wallet());
        Ok(signer)
    }

    async fn received(server: &MockServer) -> Result<Vec<Request>, Box<dyn std::error::Error>> {
        server
            .received_requests()
            .await
            .ok_or("request recording disabled".into())
    }

    fn assert_auth(req: &Request, expected_key: &str, expected_signer: Address) -> TestResult {
        assert_eq!(
            req.headers
                .get("RELAYER_API_KEY")
                .and_then(|value| value.to_str().ok()),
            Some(expected_key)
        );
        let header_address = req
            .headers
            .get("RELAYER_API_KEY_ADDRESS")
            .ok_or("missing RELAYER_API_KEY_ADDRESS")?
            .to_str()?
            .parse::<Address>()?;
        assert_eq!(header_address, expected_signer);
        Ok(())
    }

    fn decode_hex_field(value: &serde_json::Value) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
        let raw = value.as_str().ok_or("expected hex string")?;
        let hex_part = raw.strip_prefix("0x").ok_or("missing 0x prefix")?;
        Ok(hex::decode(hex_part)?)
    }

    #[test]
    fn merge_dispatches_router_vs_ctf() -> TestResult {
        let v2 = merge_target_for_market(&test_market(ProtocolVersion::PolyV2), 7_000_000);
        let ctf = merge_target_for_market(&test_market(ProtocolVersion::CtfV1), 7_000_000);
        assert!(matches!(v2, MergeTarget::PolyV2Router { .. }));
        assert!(matches!(ctf, MergeTarget::CtfV1Merge { .. }));
        let v2_calldata = build_merge_calldata(&v2);
        let ctf_calldata = build_merge_calldata(&ctf);
        assert!(v2_calldata.contains("Router.merge"));
        assert!(ctf_calldata.contains("mergePositions"));
        assert!(v2_calldata.contains(&"ab".repeat(31)));
        Ok(())
    }

    #[test]
    fn matched_only_defers_until_confirmed() -> TestResult {
        // MATCHED fills land in unconfirmed_* and must NOT settle.
        let matched_only = OrderRegistrySnapshot {
            unconfirmed_up: 10_000_000,
            unconfirmed_dn: 10_000_000,
            ..OrderRegistrySnapshot::default()
        };
        let d = decide_settlement(&matched_only, DEFAULT_MIN_BATCH_MICRO);
        assert!(!d.should_settle);
        assert_eq!(d.reason, "no-pairs");

        let dust = confirmed_snapshot(1_000_000, 1_000_000);
        let d2 = decide_settlement(&dust, DEFAULT_MIN_BATCH_MICRO);
        assert!(!d2.should_settle);
        assert_eq!(d2.reason, "below-threshold");

        let ready = confirmed_snapshot(6_000_000, 8_000_000);
        let d3 = decide_settlement(&ready, DEFAULT_MIN_BATCH_MICRO);
        assert!(d3.should_settle);
        assert_eq!(d3.amount_micro, 6_000_000);
        Ok(())
    }

    #[test]
    fn gas_floor_and_preflight_and_wallet_checks() -> TestResult {
        let n = min_batch_for_gas(500_000, 0.04)?;
        assert!(n > 0);
        assert!(min_batch_for_gas(500_000, 0.0).is_err());
        assert!(min_batch_for_gas(500_000, f64::NAN).is_err());

        assert!(
            check_preflight(&ApprovalState {
                pusd_allowance_micro: 10_000_000,
                pusd_needed_micro: 5_000_000,
                erc1155_approved: true,
            })
            .is_ok()
        );
        assert!(
            check_preflight(&ApprovalState {
                pusd_allowance_micro: 1,
                pusd_needed_micro: 5_000_000,
                erc1155_approved: true,
            })
            .is_err()
        );
        assert!(
            check_preflight(&ApprovalState {
                pusd_allowance_micro: 10_000_000,
                pusd_needed_micro: 5_000_000,
                erc1155_approved: false,
            })
            .is_err()
        );

        assert!(
            verify_wallet_type(
                WalletMode::DepositWallet1271,
                "0xeE3B778A783510BC833384919F709e3d2fee1624",
                128,
                Some(3)
            )
            .is_ok()
        );
        assert!(
            verify_wallet_type(
                WalletMode::DepositWallet1271,
                "0xeE3B778A783510BC833384919F709e3d2fee1624",
                128,
                Some(2)
            )
            .is_err()
        );
        assert!(
            verify_wallet_type(
                WalletMode::DepositWallet1271,
                "0xeE3B778A783510BC833384919F709e3d2fee1624",
                128,
                None
            )
            .is_err()
        );
        assert!(verify_wallet_type(WalletMode::Eoa, "0xabc", 10, Some(0)).is_err());
        assert!(verify_wallet_type(WalletMode::Eoa, "0xabc", 0, Some(0)).is_ok());
        Ok(())
    }

    #[test]
    fn v2_bytes31_validation_rejects_bad_condition_ids() -> TestResult {
        let ok62 = format!("0x{}", "ab".repeat(31));
        assert_eq!(
            parse_v2_condition_id(&ok62)?,
            FixedBytes::<31>::from([0xab; 31])
        );
        let ok64 = format!("0x{}00", "ab".repeat(31));
        assert_eq!(
            parse_v2_condition_id(&ok64)?,
            FixedBytes::<31>::from([0xab; 31])
        );

        let bad_trailing = format!("0x{}01", "ab".repeat(31));
        assert!(parse_v2_condition_id(&bad_trailing).is_err());
        let bad_hex = format!("0x{}zz", "ab".repeat(30));
        assert!(parse_v2_condition_id(&bad_hex).is_err());
        let short = format!("0x{}", "ab".repeat(30));
        assert!(parse_v2_condition_id(&short).is_err());
        let long = format!("0x{}", "ab".repeat(33));
        assert!(parse_v2_condition_id(&long).is_err());
        assert!(parse_v2_condition_id(&"ab".repeat(31)).is_err());

        let bad_target = MergeTarget::PolyV2Router {
            condition_id: bad_trailing,
            amount_micro: 6_000_000,
        };
        assert!(encode_merge_calldata(&bad_target).is_err());
        Ok(())
    }

    #[tokio::test]
    async fn relayer_submit_and_confirm_flow() -> TestResult {
        let server = MockServer::start().await;
        let signer = test_signer()?;
        let signer_hex = address_hex(signer.eoa_address());
        let maker_hex = address_hex(signer.maker_address());

        Mock::given(method("GET"))
            .and(path("/v1/account/transactions/params"))
            .and(query_param("address", signer_hex.clone()))
            .and(query_param("type", "WALLET"))
            .and(header("RELAYER_API_KEY", "relay-key"))
            .and(header("RELAYER_API_KEY_ADDRESS", signer_hex.clone()))
            .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                "address": signer_hex.clone(),
                "nonce": "7"
            })))
            .mount(&server)
            .await;
        Mock::given(method("POST"))
            .and(path("/submit"))
            .and(header("RELAYER_API_KEY", "relay-key"))
            .and(header("RELAYER_API_KEY_ADDRESS", signer_hex.clone()))
            .and(body_partial_json(serde_json::json!({
                "type": "WALLET",
                "from": signer_hex.clone(),
                "to": DEPOSIT_WALLET_RELAYER_ADDRESS,
                "nonce": "7",
                "metadata": "Merge positions",
                "depositWalletParams": {
                    "depositWallet": maker_hex.clone(),
                }
            })))
            .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                "transactionID": "tx-relayer-123",
                "state": "STATE_NEW"
            })))
            .mount(&server)
            .await;
        Mock::given(method("GET"))
            .and(path("/v1/account/transactions/tx-relayer-123"))
            .and(header("RELAYER_API_KEY", "relay-key"))
            .and(header("RELAYER_API_KEY_ADDRESS", signer_hex.clone()))
            .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                "transaction_id": "tx-relayer-123",
                "transaction_hash": "0xrelay123",
                "state": "STATE_CONFIRMED",
                "error_msg": null
            })))
            .mount(&server)
            .await;

        let relayer = RelayerClient::new(
            server.uri(),
            SecretString::new("relay-key".into()),
            signer.clone(),
        )?;
        let worker = SettlementWorker::new(
            SettlementConfig::default(),
            test_market(ProtocolVersion::PolyV2),
            "0xwallet".to_string(),
            Some(relayer),
        );
        let before = now_unix_secs()?;
        let snap = confirmed_snapshot(6_000_000, 6_000_000);
        let receipt = worker.settle_once(&snap).await?.ok_or("expected receipt")?;
        let after = now_unix_secs()?;

        assert_eq!(receipt.tx_hash, "0xrelay123");
        assert_eq!(receipt.amount_micro, 6_000_000);
        assert!(receipt.target.contains("Router.merge"));

        let requests = received(&server).await?;
        assert_eq!(requests.len(), 3);

        let nonce_req = requests.first().ok_or("missing nonce request")?;
        assert_eq!(nonce_req.method.as_str(), "GET");
        assert_eq!(nonce_req.url.path(), "/v1/account/transactions/params");
        let params: Vec<(String, String)> = nonce_req
            .url
            .query_pairs()
            .map(|(k, v)| (k.into_owned(), v.into_owned()))
            .collect();
        assert!(params.contains(&("address".to_string(), signer_hex.clone())));
        assert!(params.contains(&("type".to_string(), "WALLET".to_string())));
        assert_auth(nonce_req, "relay-key", signer.eoa_address())?;

        let submit_req = requests.get(1).ok_or("missing submit request")?;
        assert_eq!(submit_req.method.as_str(), "POST");
        assert_eq!(submit_req.url.path(), "/submit");
        assert_auth(submit_req, "relay-key", signer.eoa_address())?;
        let body: serde_json::Value = submit_req.body_json()?;
        assert!(body.get("calldataPreview").is_none());
        assert_eq!(body["type"], "WALLET");
        assert_eq!(
            body["from"]
                .as_str()
                .ok_or("missing from")?
                .parse::<Address>()?,
            signer.eoa_address()
        );
        assert_eq!(
            body["to"]
                .as_str()
                .ok_or("missing to")?
                .parse::<Address>()?,
            DEPOSIT_WALLET_RELAYER_ADDRESS.parse::<Address>()?
        );
        assert_eq!(body["nonce"], "7");
        assert_eq!(
            body["metadata"].as_str().ok_or("missing metadata")?,
            "Merge positions"
        );
        let params_obj = &body["depositWalletParams"];
        assert_eq!(
            params_obj["depositWallet"]
                .as_str()
                .ok_or("missing depositWallet")?
                .parse::<Address>()?,
            signer.maker_address()
        );
        let deadline: u64 = params_obj["deadline"]
            .as_str()
            .ok_or("missing deadline")?
            .parse()?;
        assert!(deadline >= before.saturating_add(BATCH_DEADLINE_SECS));
        assert!(deadline <= after.saturating_add(BATCH_DEADLINE_SECS));

        let calls = params_obj["calls"].as_array().ok_or("missing calls")?;
        assert_eq!(calls.len(), 1);
        let call = calls.first().ok_or("missing call")?;
        assert_eq!(call["value"], "0");
        let call_target = call["target"]
            .as_str()
            .ok_or("missing target")?
            .parse::<Address>()?;
        assert_eq!(call_target, ROUTER_ADDRESS.parse::<Address>()?);
        let data_bytes = decode_hex_field(&call["data"])?;
        assert_eq!(data_bytes.get(..4), Some(&mergeCall::SELECTOR[..]));
        let decoded = mergeCall::abi_decode(&data_bytes)?;
        assert_eq!(decoded.conditionId, FixedBytes::<31>::from([0xab; 31]));
        assert_eq!(decoded.amount, U256::from(6_000_000u64));

        let sig_hex = body["signature"].as_str().ok_or("missing signature")?;
        let sig_bytes = decode_hex_field(&body["signature"])?;
        assert_eq!(sig_bytes.len(), 65);
        let batch = Batch {
            wallet: params_obj["depositWallet"]
                .as_str()
                .ok_or("missing depositWallet")?
                .parse::<Address>()?,
            nonce: U256::from_str(body["nonce"].as_str().ok_or("missing nonce")?)?,
            deadline: U256::from(deadline),
            calls: vec![Call {
                target: call_target,
                value: U256::ZERO,
                data: Bytes::from(data_bytes),
            }],
        };
        let domain = eip712_domain! {
            name: DEPOSIT_WALLET_DOMAIN_NAME,
            version: DEPOSIT_WALLET_DOMAIN_VERSION,
            chain_id: POLYGON_CHAIN_ID,
            verifying_contract: batch.wallet,
        };
        assert_eq!(batch.wallet, signer.maker_address());
        let digest = batch.eip712_signing_hash(&domain);
        let signature = Signature::try_from(sig_bytes.as_slice())?;
        let recovered = signature.recover_address_from_prehash(&digest)?;
        assert_eq!(recovered, signer.eoa_address());
        assert_eq!(
            recovered,
            body["from"]
                .as_str()
                .ok_or("missing from")?
                .parse::<Address>()?
        );
        assert!(sig_hex.starts_with("0x"));

        let poll_req = requests.get(2).ok_or("missing poll request")?;
        assert_eq!(poll_req.method.as_str(), "GET");
        assert_eq!(
            poll_req.url.path(),
            "/v1/account/transactions/tx-relayer-123"
        );
        assert_auth(poll_req, "relay-key", signer.eoa_address())?;
        Ok(())
    }

    #[tokio::test]
    async fn relayer_submit_ctf_abi_encodes_merge_positions() -> TestResult {
        let server = MockServer::start().await;
        let signer = test_signer()?;
        let signer_hex = address_hex(signer.eoa_address());
        let maker_hex = address_hex(signer.maker_address());

        Mock::given(method("GET"))
            .and(path("/v1/account/transactions/params"))
            .and(query_param("address", signer_hex.clone()))
            .and(query_param("type", "WALLET"))
            .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                "address": signer_hex,
                "nonce": "11"
            })))
            .mount(&server)
            .await;
        Mock::given(method("POST"))
            .and(path("/submit"))
            .and(body_partial_json(serde_json::json!({
                "type": "WALLET",
                "metadata": "Merge positions",
                "depositWalletParams": {
                    "depositWallet": maker_hex,
                }
            })))
            .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                "transactionID": "tx-ctf-1",
                "state": "STATE_NEW"
            })))
            .mount(&server)
            .await;

        let relayer = RelayerClient::new(
            server.uri(),
            SecretString::new("relay-key".into()),
            signer.clone(),
        )?;
        let condition_id = format!("0x{}", "22".repeat(32));
        let target = MergeTarget::CtfV1Merge {
            condition_id,
            amount_micro: 7_000_000,
        };
        let tx_id = relayer.submit_merge(&target).await?;
        assert_eq!(tx_id, "tx-ctf-1");

        let requests = received(&server).await?;
        assert_eq!(requests.len(), 2);
        let submit_req = requests.get(1).ok_or("missing submit request")?;
        assert_auth(submit_req, "relay-key", signer.eoa_address())?;
        let body: serde_json::Value = submit_req.body_json()?;
        let calls = body["depositWalletParams"]["calls"]
            .as_array()
            .ok_or("missing calls")?;
        assert_eq!(calls.len(), 1);
        let call = calls.first().ok_or("missing call")?;
        assert_eq!(
            call["target"]
                .as_str()
                .ok_or("missing target")?
                .parse::<Address>()?,
            CTF_ADDRESS.parse::<Address>()?
        );
        assert_eq!(call["value"], "0");
        let data_bytes = decode_hex_field(&call["data"])?;
        assert_eq!(data_bytes.get(..4), Some(&mergePositionsCall::SELECTOR[..]));
        let decoded = mergePositionsCall::abi_decode(&data_bytes)?;
        assert_eq!(decoded.collateralToken, PUSD_ADDRESS.parse::<Address>()?);
        assert_eq!(decoded.parentCollectionId, FixedBytes::<32>::ZERO);
        assert_eq!(decoded.conditionId, FixedBytes::<32>::from([0x22; 32]));
        assert_eq!(decoded.partition, vec![U256::from(1u64), U256::from(2u64)]);
        assert_eq!(decoded.amount, U256::from(7_000_000u64));
        Ok(())
    }

    #[tokio::test]
    async fn relayer_poll_states_errors_and_timeout() -> TestResult {
        let server = MockServer::start().await;
        let signer = test_signer()?;
        let signer_hex = address_hex(signer.eoa_address());
        let client = RelayerClient::new(
            server.uri(),
            SecretString::new("poll-key".into()),
            signer.clone(),
        )?;

        // Sequence: STATE_NEW -> STATE_MINED -> STATE_EXECUTED -> STATE_CONFIRMED.
        for body in [
            serde_json::json!({
                "transaction_id": "tx-seq",
                "transaction_hash": null,
                "state": "STATE_NEW",
                "error_msg": null
            }),
            serde_json::json!({
                "transaction_id": "tx-seq",
                "transaction_hash": null,
                "state": "STATE_MINED",
                "error_msg": null
            }),
            serde_json::json!({
                "transaction_id": "tx-seq",
                "transaction_hash": "0xseq123",
                "state": "STATE_EXECUTED",
                "error_msg": null
            }),
            serde_json::json!({
                "transaction_id": "tx-seq",
                "transaction_hash": "0xseq123",
                "state": "STATE_CONFIRMED",
                "error_msg": null
            }),
        ] {
            Mock::given(method("GET"))
                .and(path("/v1/account/transactions/tx-seq"))
                .and(header("RELAYER_API_KEY", "poll-key"))
                .and(header("RELAYER_API_KEY_ADDRESS", signer_hex.clone()))
                .respond_with(ResponseTemplate::new(200).set_body_json(body))
                .up_to_n_times(1)
                .mount(&server)
                .await;
        }
        let hash = client
            .poll_until_confirmed("tx-seq", Duration::from_secs(5))
            .await?;
        assert_eq!(hash, "0xseq123");
        let seq_requests = received(&server).await?;
        assert_eq!(seq_requests.len(), 4);
        for req in &seq_requests {
            assert_eq!(req.url.path(), "/v1/account/transactions/tx-seq");
            assert_auth(req, "poll-key", signer.eoa_address())?;
        }

        for (tx_id, state, error_msg) in [
            ("tx-failed", "STATE_FAILED", "boom failed"),
            ("tx-invalid", "STATE_INVALID", "bad batch signature"),
        ] {
            Mock::given(method("GET"))
                .and(path(format!("/v1/account/transactions/{tx_id}")))
                .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                    "transaction_id": tx_id,
                    "transaction_hash": null,
                    "state": state,
                    "error_msg": error_msg
                })))
                .mount(&server)
                .await;
            let err = client
                .poll_until_confirmed(tx_id, Duration::from_secs(2))
                .await
                .err()
                .ok_or("expected terminal failure error")?;
            let rendered = err.to_string();
            assert!(rendered.contains(state), "missing state in: {rendered}");
            assert!(
                rendered.contains(error_msg),
                "missing error_msg in: {rendered}"
            );
        }

        Mock::given(method("GET"))
            .and(path("/v1/account/transactions/tx-stuck"))
            .respond_with(ResponseTemplate::new(200).set_body_json(serde_json::json!({
                "transaction_id": "tx-stuck",
                "transaction_hash": null,
                "state": "STATE_NEW",
                "error_msg": null
            })))
            .mount(&server)
            .await;
        let err = client
            .poll_until_confirmed("tx-stuck", Duration::ZERO)
            .await
            .err()
            .ok_or("expected timeout error")?;
        assert!(err.to_string().contains("not confirmed"));
        Ok(())
    }

    #[tokio::test]
    async fn dry_run_worker_returns_synthetic_receipt_without_http() -> TestResult {
        let server = MockServer::start().await;
        let worker = SettlementWorker::new(
            SettlementConfig::default(),
            test_market(ProtocolVersion::PolyV2),
            "0xwallet".to_string(),
            None,
        );
        let snap = confirmed_snapshot(6_000_000, 6_000_000);
        let receipt = worker.settle_once(&snap).await?.ok_or("expected receipt")?;
        assert_eq!(receipt.tx_hash, "dry-run-no-relayer");
        assert_eq!(receipt.amount_micro, 6_000_000);
        assert!(receipt.target.contains("Router.merge"));
        let requests = received(&server).await?;
        assert!(requests.is_empty());

        worker
            .in_flight_micro
            .store(6_000_000, std::sync::atomic::Ordering::SeqCst);
        let d = worker.decision(&snap);
        assert!(!d.should_settle);
        assert_eq!(d.reason, "in-flight-reservation");

        let worker_direct = SettlementWorker::new(
            SettlementConfig {
                direct_mode: true,
                min_batch_for_gas: 10_000_000,
                ..SettlementConfig::default()
            },
            test_market(ProtocolVersion::PolyV2),
            "0xwallet".to_string(),
            None,
        );
        assert!(worker_direct.settle_once(&snap).await.is_err());

        let dry = SettlementWorker::new(
            SettlementConfig::default(),
            test_market(ProtocolVersion::CtfV1),
            "0xwallet".to_string(),
            None,
        );
        let deferred = dry.settle_once(&OrderRegistrySnapshot::default()).await?;
        assert!(deferred.is_none());
        Ok(())
    }

    #[test]
    fn relayer_client_debug_redacts_secret() -> TestResult {
        let signer = test_signer()?;
        let client = RelayerClient::new(
            "http://localhost",
            SecretString::new("SECRET_SENTINEL_RELAY".into()),
            signer,
        )?;
        let rendered = format!("{client:?}");
        assert!(!rendered.contains("SECRET_SENTINEL_RELAY"));
        assert_eq!(rendered, "RelayerClient([REDACTED])");
        Ok(())
    }
}
