use std::error::Error;
use std::fs::{File, OpenOptions};
use std::io::{BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::Command;

use chrono::{SecondsFormat, Utc};
use core_types::{EngineConfig, FeeSchedule};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::lifecycle_cmd::{CliFaultMode, ExpEntryToxicMode, LifecycleArgs};
use crate::lifecycle_report::LifecycleReportStats;

/// Schema version for immutable experiment manifests and finalization records.
pub(crate) const MANIFEST_SCHEMA_VERSION: u32 = 1;

/// Identifier of the execution simulator queue/fill model.
pub(crate) const QUEUE_MODEL_VERSION: &str = "fifo-v2-full-depth-conservative-unknown";

/// Sentinel written when a manifest identity field could not be resolved (e.g. `git` or the
/// running binary was unreadable). Two sentinels must never be treated as a matched pair.
const UNRESOLVED_IDENTITY: &str = "unknown";

/// Canonical strategy configuration fingerprint excluding secrets and operator wallet addresses.
#[derive(Debug, Clone, Serialize)]
struct StrategyConfigFingerprint {
    execution_mode: String,
    dry_run: bool,
    gamma_bits: u64,
    max_notional_per_leg_micro: u64,
    base_order_size_shares: u64,
    min_combined_spread_micro: u64,
    min_spread_ticks: u32,
    max_combined_bid_micro: u64,
    hysteresis_tick_buffer_bits: u64,
    variance_mode: String,
    kappa_mode: String,
    sg_mode: String,
    include_variance_spread: bool,
    enforce_fee_floor: bool,
    max_cross_tick_loss_micro: Option<u64>,
    max_entry_prob_bits: Option<u64>,
    max_entry_price_bits: Option<u64>,
    lead_lag_cancel_threshold_bits: u64,
    lead_lag_window_ms: u64,
    lead_lag_cooldown_ms: u64,
    lead_lag_directional: bool,
    hedge_skew_mult_bits: u64,
    cap_tier1_reducing_to_delta: bool,
    tier1_hedge_trigger_price_bits: Option<u64>,
    entry_open_delay_secs: u64,
    entry_cutoff_secs: Option<u64>,
    clock_drift_max_ms: i64,
    polybolt_enabled: bool,
}

impl StrategyConfigFingerprint {
    fn from_engine_config(cfg: &EngineConfig) -> Self {
        Self {
            execution_mode: format!("{:?}", cfg.execution_mode),
            dry_run: cfg.dry_run,
            gamma_bits: cfg.gamma.to_bits(),
            max_notional_per_leg_micro: cfg.max_notional_per_leg_micro.0,
            base_order_size_shares: cfg.base_order_size_shares.0,
            min_combined_spread_micro: cfg.min_combined_spread_micro.0,
            min_spread_ticks: cfg.min_spread_ticks,
            max_combined_bid_micro: cfg.max_combined_bid_micro.0,
            hysteresis_tick_buffer_bits: cfg.hysteresis_tick_buffer.to_bits(),
            variance_mode: format!("{:?}", cfg.variance_mode),
            kappa_mode: format!("{:?}", cfg.kappa_mode),
            sg_mode: format!("{:?}", cfg.sg_mode),
            include_variance_spread: cfg.include_variance_spread,
            enforce_fee_floor: cfg.enforce_fee_floor,
            max_cross_tick_loss_micro: cfg.max_cross_tick_loss_micro,
            max_entry_prob_bits: cfg.max_entry_prob.map(f64::to_bits),
            max_entry_price_bits: cfg.max_entry_price.map(f64::to_bits),
            lead_lag_cancel_threshold_bits: cfg.lead_lag_cancel_threshold.to_bits(),
            lead_lag_window_ms: cfg.lead_lag_window_ms,
            lead_lag_cooldown_ms: cfg.lead_lag_cooldown_ms,
            lead_lag_directional: cfg.lead_lag_directional,
            hedge_skew_mult_bits: cfg.hedge_skew_mult.to_bits(),
            cap_tier1_reducing_to_delta: cfg.cap_tier1_reducing_to_delta,
            tier1_hedge_trigger_price_bits: cfg.tier1_hedge_trigger_price.map(f64::to_bits),
            entry_open_delay_secs: cfg.entry_open_delay_secs,
            entry_cutoff_secs: cfg.entry_cutoff_secs,
            clock_drift_max_ms: cfg.clock_drift_max_ms,
            polybolt_enabled: cfg.polybolt_enabled,
        }
    }
}

/// Canonical Kelly sizing configuration captured when `--bankroll` is enabled.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct KellySettingsManifest {
    pub(crate) bankroll_label: String,
    pub(crate) initial_bankroll_micro: u64,
    pub(crate) kelly_fraction_c_bits: u64,
    pub(crate) hard_cap_micro: u64,
    pub(crate) slice_alpha_bits: u64,
    pub(crate) min_sample_windows: usize,
    pub(crate) recalibration_interval: usize,
}

impl KellySettingsManifest {
    pub(crate) fn from_args(args: &LifecycleArgs) -> Option<Self> {
        let (spec, cfg, _) = args.kelly.resolve().ok().flatten()?;
        Some(Self {
            bankroll_label: spec.label(),
            initial_bankroll_micro: cfg.initial_bankroll_micro.0,
            kelly_fraction_c_bits: cfg.kelly_fraction_c.to_bits(),
            hard_cap_micro: cfg.hard_cap_micro.0,
            slice_alpha_bits: cfg.slice_alpha.to_bits(),
            min_sample_windows: cfg.min_sample_windows,
            recalibration_interval: cfg.recalibration_interval,
        })
    }
}

/// Canonical simulator configuration fingerprint.
#[derive(Debug, Clone, Serialize)]
struct SimulatorConfigFingerprint {
    runtime_mode: String,
    v_max_usd: u64,
    base_size_shares: u64,
    latency_ms: u64,
    taker_delay_ms: u64,
    queue_decay: String,
    feed_health_policy: String,
    queue_model_version: String,
    fault_mode: String,
    allow_mid_window: bool,
    fast_forward: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    kelly: Option<KellySettingsManifest>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct FeeConfigManifest {
    pub(crate) fee_rate_e6: u64,
    pub(crate) maker_fee_zero: bool,
    pub(crate) maker_rebate_floor_bps: u64,
    pub(crate) estimated_rebate_info_bps: u64,
}

impl From<FeeSchedule> for FeeConfigManifest {
    fn from(fs: FeeSchedule) -> Self {
        Self {
            fee_rate_e6: fs.fee_rate_e6,
            maker_fee_zero: fs.maker_fee_zero,
            maker_rebate_floor_bps: 0,
            estimated_rebate_info_bps: 300,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct CandidateSettingsManifest {
    pub(crate) enabled: bool,
    pub(crate) mode: Option<String>,
    pub(crate) spread_threshold_micro: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) usd_flow_threshold_micro: Option<u64>,
    pub(crate) flow_window_ms: u64,
    #[serde(default)]
    pub(crate) flat_tol_micro: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) leg1_max_notional_micro: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) leg2_profit_cross_min_edge_micro: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) leg2_profit_cross_mode: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) leg2_profit_cross_max_tau_secs: Option<u64>,
}

impl CandidateSettingsManifest {
    pub(crate) fn from_args(args: &LifecycleArgs) -> Self {
        let flat_tol_micro = args.exp_entry_toxic_flat_tol_micro;
        let leg1_max_notional_micro = args.exp_leg1_max_notional_micro;
        let leg2_profit_cross_min_edge_micro = args.exp_leg2_profit_cross_min_edge_micro;
        let leg2_profit_cross_mode = leg2_profit_cross_min_edge_micro
            .map(|_| args.exp_leg2_profit_cross_mode.as_str().to_string());
        let leg2_profit_cross_max_tau_secs =
            leg2_profit_cross_min_edge_micro.and(args.exp_leg2_profit_cross_max_tau_secs);
        let gate_active = args.exp_entry_toxic_spread_micro.is_some()
            || args.exp_entry_toxic_usd_flow_micro.is_some();
        let mode = gate_active.then_some(
            match args.exp_entry_toxic_mode {
                ExpEntryToxicMode::Admit => "admit",
                ExpEntryToxicMode::AdmitCancel => "admit-cancel",
            }
            .to_string(),
        );
        Self {
            enabled: gate_active
                || leg1_max_notional_micro.is_some()
                || leg2_profit_cross_min_edge_micro.is_some(),
            mode,
            spread_threshold_micro: args.exp_entry_toxic_spread_micro,
            usd_flow_threshold_micro: args.exp_entry_toxic_usd_flow_micro,
            flow_window_ms: args.exp_entry_toxic_flow_window_ms,
            flat_tol_micro,
            leg1_max_notional_micro,
            leg2_profit_cross_min_edge_micro,
            leg2_profit_cross_mode,
            leg2_profit_cross_max_tau_secs,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct ExperimentRunManifest {
    pub(crate) schema_version: u32,
    pub(crate) experiment_id: String,
    /// Operator-supplied candidate label (`--candidate-id`); display/identity only.
    pub(crate) candidate_id: Option<String>,
    pub(crate) runtime_mode: String,
    pub(crate) git_commit_sha: String,
    pub(crate) git_dirty: bool,
    pub(crate) binary_sha256: String,
    pub(crate) strategy_config_sha256: String,
    pub(crate) simulator_config_sha256: String,
    pub(crate) dataset_or_session_id: String,
    pub(crate) input_capture_sha256: Option<String>,
    pub(crate) start_utc: String,
    pub(crate) feed_health_policy: String,
    pub(crate) queue_model_version: String,
    pub(crate) latency_model: String,
    pub(crate) fee_config: FeeConfigManifest,
    pub(crate) candidate_settings: CandidateSettingsManifest,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_settings: Option<KellySettingsManifest>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_start_state_sha256: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct ExperimentFinalizationRecord {
    pub(crate) schema_version: u32,
    pub(crate) experiment_id: String,
    pub(crate) manifest_sha256: String,
    pub(crate) end_utc: String,
    pub(crate) output_jsonl_sha256: String,
    pub(crate) windows_total: usize,
    pub(crate) windows_complete: usize,
    pub(crate) windows_incomplete: usize,
    pub(crate) reconciliation_ok: bool,
    pub(crate) reconciliation_diff_micro: i64,
    pub(crate) feed_stale_trips: usize,
    pub(crate) feed_disconnect_events: usize,
    pub(crate) out_of_order_events: u64,
    pub(crate) session_valid: bool,
    pub(crate) invalidation_reasons: Vec<String>,
}

pub(crate) struct ManifestBuildContext<'a> {
    pub(crate) runtime_mode: &'a str,
    pub(crate) dataset_or_session_id: &'a str,
    pub(crate) input_capture_path: Option<&'a Path>,
    pub(crate) feed_health_policy: &'a str,
    pub(crate) fee_schedule: FeeSchedule,
    pub(crate) taker_delay_ms: u64,
    pub(crate) cfg: &'a EngineConfig,
    pub(crate) args: &'a LifecycleArgs,
}

pub(crate) struct ActiveManifestReceipt {
    pub(crate) experiment_id: String,
    pub(crate) runtime_mode: String,
    pub(crate) manifest_sha256: String,
    pub(crate) finalization_path: PathBuf,
}

/// Computes `<jsonl_stem>.manifest.json` alongside a lifecycle JSONL output file.
pub(crate) fn manifest_path_for_jsonl(jsonl_path: &Path) -> PathBuf {
    sidecar_path_for_jsonl(jsonl_path, "manifest.json")
}

/// Computes `<jsonl_stem>.finalization.json` alongside a lifecycle JSONL output file.
pub(crate) fn finalization_path_for_jsonl(jsonl_path: &Path) -> PathBuf {
    sidecar_path_for_jsonl(jsonl_path, "finalization.json")
}

fn sidecar_path_for_jsonl(jsonl_path: &Path, ext: &str) -> PathBuf {
    if jsonl_path
        .extension()
        .is_some_and(|e| e.eq_ignore_ascii_case("jsonl"))
    {
        jsonl_path.with_extension(ext)
    } else {
        let mut os = jsonl_path.as_os_str().to_os_string();
        os.push(".");
        os.push(ext);
        PathBuf::from(os)
    }
}

/// Computes lowercase hex SHA-256 of an in-memory byte slice.
pub(crate) fn sha256_bytes(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

/// Computes lowercase hex SHA-256 of a file using buffered streaming I/O.
pub(crate) fn sha256_file(path: &Path) -> Result<String, Box<dyn Error>> {
    let file = File::open(path)?;
    let mut reader = BufReader::new(file);
    let mut hasher = Sha256::new();
    let mut buf = [0_u8; 64 * 1024];
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        if let Some(chunk) = buf.get(..n) {
            hasher.update(chunk);
        }
    }
    Ok(hex::encode(hasher.finalize()))
}

/// Computes stable SHA-256 over canonical strategy configuration (excluding all credentials/secrets).
pub(crate) fn hash_strategy_config(cfg: &EngineConfig) -> Result<String, Box<dyn Error>> {
    let fp = StrategyConfigFingerprint::from_engine_config(cfg);
    let bytes = serde_json::to_vec(&fp)?;
    Ok(sha256_bytes(&bytes))
}

fn fault_mode_str(mode: CliFaultMode) -> &'static str {
    match mode {
        CliFaultMode::None => "none",
        CliFaultMode::Stale => "stale",
        CliFaultMode::Tier4 => "tier4",
        CliFaultMode::TickChange => "tick_change",
        CliFaultMode::Disconnect => "disconnect",
    }
}

/// Computes stable SHA-256 over simulator behavior parameters.
pub(crate) fn hash_simulator_config(
    ctx: &ManifestBuildContext<'_>,
) -> Result<String, Box<dyn Error>> {
    let fp = SimulatorConfigFingerprint {
        runtime_mode: ctx.runtime_mode.to_string(),
        v_max_usd: ctx.args.v_max,
        base_size_shares: ctx.args.base_size,
        latency_ms: ctx.args.latency_ms,
        taker_delay_ms: ctx.taker_delay_ms,
        queue_decay: format!("{:?}", ctx.args.queue_decay),
        feed_health_policy: ctx.feed_health_policy.to_string(),
        queue_model_version: QUEUE_MODEL_VERSION.to_string(),
        fault_mode: fault_mode_str(ctx.args.fault).to_string(),
        allow_mid_window: ctx.args.allow_mid_window,
        fast_forward: ctx.args.fast_forward,
        kelly: KellySettingsManifest::from_args(ctx.args),
    };
    let bytes = serde_json::to_vec(&fp)?;
    Ok(sha256_bytes(&bytes))
}

fn resolve_git_metadata() -> (String, bool) {
    let sha = Command::new("git")
        .args(["rev-parse", "HEAD"])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "unknown".to_string());
    let dirty = Command::new("git")
        .args(["status", "--porcelain"])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .is_none_or(|o| !String::from_utf8_lossy(&o.stdout).trim().is_empty());
    (sha, dirty)
}

fn resolve_binary_sha256() -> String {
    std::env::current_exe()
        .ok()
        .and_then(|p| sha256_file(&p).ok())
        .unwrap_or_else(|| "unknown".to_string())
}

fn format_utc_now() -> String {
    Utc::now().to_rfc3339_opts(SecondsFormat::Secs, true)
}

fn build_latency_model_label(args: &LifecycleArgs, taker_delay_ms: u64) -> String {
    let wire = args.latency_ms;
    let effective_taker = if wire == 0 {
        0
    } else {
        wire.saturating_add(taker_delay_ms)
    };
    format!(
        "wire={wire}ms,cancel={wire}ms,fak_flatten={effective_taker}ms(taker_delay={taker_delay_ms}ms),queue_decay={:?}",
        args.queue_decay
    )
}

/// Builds an `ExperimentRunManifest` from live runtime context and configuration.
pub(crate) fn build_run_manifest(
    ctx: &ManifestBuildContext<'_>,
) -> Result<ExperimentRunManifest, Box<dyn Error>> {
    let (git_commit_sha, git_dirty) = resolve_git_metadata();
    let binary_sha256 = resolve_binary_sha256();
    let strategy_config_sha256 = hash_strategy_config(ctx.cfg)?;
    let simulator_config_sha256 = hash_simulator_config(ctx)?;
    let input_capture_sha256 = match ctx.input_capture_path {
        Some(p) => Some(sha256_file(p)?),
        None => None,
    };
    let stem = ctx
        .args
        .jsonl
        .file_stem()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "session".to_string());
    let candidate = CandidateSettingsManifest::from_args(ctx.args);
    let mut label = if candidate.enabled {
        candidate.mode.as_deref().unwrap_or("cand").to_string()
    } else {
        "baseline".to_string()
    };
    if let Some(usd_thr) = candidate.usd_flow_threshold_micro {
        label.push_str(&format!("-usdflow{usd_thr}"));
    }
    if candidate.flat_tol_micro > 0 {
        label.push_str(&format!("-tol{}", candidate.flat_tol_micro));
    }
    if let Some(cap) = candidate.leg1_max_notional_micro {
        label.push_str(&format!("-cap{cap}"));
    }
    if let Some(edge) = candidate.leg2_profit_cross_min_edge_micro {
        let mode_short = match candidate.leg2_profit_cross_mode.as_deref() {
            Some("always") => "all",
            _ => "cb",
        };
        label.push_str(&format!("-px{edge}-{mode_short}"));
        if let Some(max_tau) = candidate.leg2_profit_cross_max_tau_secs {
            label.push_str(&format!("-tau{max_tau}"));
        }
    }
    let short_strat: String = strategy_config_sha256.chars().take(12).collect();
    let experiment_id = format!("{}-{label}-{stem}-{short_strat}", ctx.runtime_mode);

    let kelly_settings = KellySettingsManifest::from_args(ctx.args);
    let kelly_start_state_sha256 = match ctx.args.kelly.resolve() {
        Ok(Some((_spec, k_cfg, k_state))) => {
            let sizer = match &k_state {
                Some(path) => risk_lifecycle::KellySizer::load_or_init(path, k_cfg)?,
                None => risk_lifecycle::KellySizer::new(k_cfg)?,
            };
            let canonical = sizer.canonical_state_json()?;
            Some(sha256_bytes(canonical.as_bytes()))
        }
        Ok(None) => None,
        Err(err) => return Err(err.into()),
    };

    Ok(ExperimentRunManifest {
        schema_version: MANIFEST_SCHEMA_VERSION,
        experiment_id,
        candidate_id: ctx.args.candidate_id.clone(),
        runtime_mode: ctx.runtime_mode.to_string(),
        git_commit_sha,
        git_dirty,
        binary_sha256,
        strategy_config_sha256,
        simulator_config_sha256,
        dataset_or_session_id: ctx.dataset_or_session_id.to_string(),
        input_capture_sha256,
        start_utc: format_utc_now(),
        feed_health_policy: ctx.feed_health_policy.to_string(),
        queue_model_version: QUEUE_MODEL_VERSION.to_string(),
        latency_model: build_latency_model_label(ctx.args, ctx.taker_delay_ms),
        fee_config: FeeConfigManifest::from(ctx.fee_schedule),
        candidate_settings: candidate,
        kelly_settings,
        kelly_start_state_sha256,
    })
}

/// Writes JSON atomically with `create_new(true)` so existing manifests cannot be overwritten.
pub(crate) fn write_immutable_json<T: Serialize>(
    path: &Path,
    value: &T,
) -> Result<String, Box<dyn Error>> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        std::fs::create_dir_all(parent)?;
    }
    let bytes = serde_json::to_vec_pretty(value)?;
    let mut file = OpenOptions::new().write(true).create_new(true).open(path)?;
    if let Err(err) = file.write_all(&bytes).and_then(|()| file.flush()) {
        // Never leave a partial immutable record behind: a retry would hit `create_new`.
        drop(file);
        let _ = std::fs::remove_file(path);
        return Err(err.into());
    }
    Ok(sha256_bytes(&bytes))
}

/// Writes the immutable start-of-run manifest sidecar and returns its receipt.
pub(crate) fn write_run_manifest_sidecar(
    ctx: &ManifestBuildContext<'_>,
) -> Result<ActiveManifestReceipt, Box<dyn Error>> {
    let manifest = build_run_manifest(ctx)?;
    let manifest_path = manifest_path_for_jsonl(&ctx.args.jsonl);
    let finalization_path = finalization_path_for_jsonl(&ctx.args.jsonl);
    let manifest_sha256 = write_immutable_json(&manifest_path, &manifest)?;
    Ok(ActiveManifestReceipt {
        experiment_id: manifest.experiment_id,
        runtime_mode: manifest.runtime_mode,
        manifest_sha256,
        finalization_path,
    })
}

/// Refuses to start a run whose immutable manifest sidecar already exists.
///
/// `JsonlWriter::create` truncates its output file, so this guard must run before the writer is
/// opened. A repeated run that reuses a `--jsonl` path then fails without clearing earlier output.
pub(crate) fn ensure_run_output_available(jsonl_path: &Path) -> Result<(), Box<dyn Error>> {
    let manifest_path = manifest_path_for_jsonl(jsonl_path);
    if manifest_path.exists() {
        return Err(format!(
            "refusing to overwrite existing experiment manifest `{}`; rerun with a new --jsonl path",
            manifest_path.display()
        )
        .into());
    }
    Ok(())
}

/// Writes the immutable end-of-run finalization sidecar after `jsonl.close()`.
pub(crate) fn write_finalization_sidecar(
    receipt: &ActiveManifestReceipt,
    output_jsonl_path: &Path,
    stats: &LifecycleReportStats,
) -> Result<(), Box<dyn Error>> {
    let output_jsonl_sha256 = sha256_file(output_jsonl_path)?;
    let reconciliation_ok = stats.reconciliation_diff_micro == 0;
    let mut invalidation_reasons = Vec::new();
    if !reconciliation_ok {
        invalidation_reasons.push(format!(
            "reconciliation_diff_micro={} != 0",
            stats.reconciliation_diff_micro
        ));
    }
    if receipt.runtime_mode != "sim_epoch" && stats.windows_total == 0 {
        invalidation_reasons.push("zero_windows_recorded".to_string());
    }
    let record = ExperimentFinalizationRecord {
        schema_version: MANIFEST_SCHEMA_VERSION,
        experiment_id: receipt.experiment_id.clone(),
        manifest_sha256: receipt.manifest_sha256.clone(),
        end_utc: format_utc_now(),
        output_jsonl_sha256,
        windows_total: stats.windows_total,
        windows_complete: stats.windows_complete,
        windows_incomplete: stats.windows_incomplete,
        reconciliation_ok,
        reconciliation_diff_micro: stats.reconciliation_diff_micro,
        feed_stale_trips: stats.feed_stale_trips,
        feed_disconnect_events: stats.feed_disconnect_events,
        out_of_order_events: stats.out_of_order_events,
        session_valid: invalidation_reasons.is_empty(),
        invalidation_reasons,
    };
    write_immutable_json(&receipt.finalization_path, &record)?;
    Ok(())
}

/// Verifies that a paired Baseline and Candidate run matched on environment, binary, input, and simulator rules.
#[cfg_attr(not(test), allow(dead_code))]
pub(crate) fn compare_paired_manifests(
    baseline: &ExperimentRunManifest,
    candidate: &ExperimentRunManifest,
) -> Vec<String> {
    let mut mismatches = Vec::new();
    if baseline.git_commit_sha != candidate.git_commit_sha {
        mismatches.push(format!(
            "git_commit_sha mismatch: `{}` vs `{}`",
            baseline.git_commit_sha, candidate.git_commit_sha
        ));
    } else if baseline.git_commit_sha == UNRESOLVED_IDENTITY {
        mismatches
            .push("git_commit_sha unverifiable: both manifests recorded `unknown`".to_string());
    }
    if baseline.git_dirty || candidate.git_dirty {
        mismatches.push(format!(
            "git_dirty flagged: baseline={}, candidate={}",
            baseline.git_dirty, candidate.git_dirty
        ));
    }
    if baseline.binary_sha256 != candidate.binary_sha256 {
        mismatches.push(format!(
            "binary_sha256 mismatch: `{}` vs `{}`",
            baseline.binary_sha256, candidate.binary_sha256
        ));
    } else if baseline.binary_sha256 == UNRESOLVED_IDENTITY {
        mismatches
            .push("binary_sha256 unverifiable: both manifests recorded `unknown`".to_string());
    }
    if baseline.runtime_mode != candidate.runtime_mode {
        mismatches.push(format!(
            "runtime_mode mismatch: `{}` vs `{}`",
            baseline.runtime_mode, candidate.runtime_mode
        ));
    }
    if baseline.dataset_or_session_id != candidate.dataset_or_session_id {
        mismatches.push(format!(
            "dataset_or_session_id mismatch: `{}` vs `{}`",
            baseline.dataset_or_session_id, candidate.dataset_or_session_id
        ));
    }
    if baseline.input_capture_sha256 != candidate.input_capture_sha256 {
        mismatches.push("input_capture_sha256 mismatch".to_string());
    }
    if baseline.simulator_config_sha256 != candidate.simulator_config_sha256 {
        mismatches.push("simulator_config_sha256 mismatch".to_string());
    }
    if baseline.kelly_start_state_sha256 != candidate.kelly_start_state_sha256 {
        mismatches.push("kelly_start_state_sha256 mismatch".to_string());
    }
    if baseline.strategy_config_sha256 != candidate.strategy_config_sha256 {
        mismatches.push("strategy_config_sha256 mismatch".to_string());
    }
    if baseline.feed_health_policy != candidate.feed_health_policy {
        mismatches.push("feed_health_policy mismatch".to_string());
    }
    if baseline.queue_model_version != candidate.queue_model_version {
        mismatches.push("queue_model_version mismatch".to_string());
    }
    if baseline.latency_model != candidate.latency_model {
        mismatches.push("latency_model mismatch".to_string());
    }
    if baseline.fee_config != candidate.fee_config {
        mismatches.push("fee_config mismatch".to_string());
    }
    mismatches
}

/// Re-hashes the manifest and output JSONL files on disk and checks them against the finalization record.
#[cfg_attr(not(test), allow(dead_code))]
pub(crate) fn verify_finalization_integrity(
    manifest_path: &Path,
    finalization_path: &Path,
    output_jsonl_path: &Path,
) -> Result<Vec<String>, Box<dyn Error>> {
    let manifest_bytes = std::fs::read(manifest_path)?;
    let manifest: ExperimentRunManifest = serde_json::from_slice(&manifest_bytes)?;
    let actual_manifest_sha = sha256_bytes(&manifest_bytes);

    let fin_bytes = std::fs::read(finalization_path)?;
    let fin: ExperimentFinalizationRecord = serde_json::from_slice(&fin_bytes)?;

    let actual_output_sha = sha256_file(output_jsonl_path)?;
    let mut errors = Vec::new();
    if fin.experiment_id != manifest.experiment_id {
        errors.push(format!(
            "experiment_id mismatch: manifest=`{}` finalization=`{}`",
            manifest.experiment_id, fin.experiment_id
        ));
    }
    if fin.manifest_sha256 != actual_manifest_sha {
        errors.push("manifest_sha256 mismatch".to_string());
    }
    if fin.output_jsonl_sha256 != actual_output_sha {
        errors.push("output_jsonl_sha256 mismatch".to_string());
    }
    if !fin.reconciliation_ok || fin.reconciliation_diff_micro != 0 {
        errors.push(format!(
            "reconciliation failed: ok={}, diff={}",
            fin.reconciliation_ok, fin.reconciliation_diff_micro
        ));
    }
    Ok(errors)
}

#[cfg(test)]
mod tests {
    use super::*;
    use core_types::{ExecutionMode, MicroUsdc};
    use secrecy::SecretString;
    use std::path::PathBuf;

    fn sample_args(jsonl: PathBuf, exp_spread: Option<u64>) -> LifecycleArgs {
        LifecycleArgs {
            source: crate::lifecycle_cmd::LifecycleSourceMode::Replay,
            display: crate::lifecycle_report::LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: None,
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: risk_lifecycle::CorePinning::default(),
            exp_entry_toxic_spread_micro: exp_spread,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::AdmitCancel,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl,
        }
    }

    fn temp_path(tag: &str, ext: &str) -> PathBuf {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        std::env::temp_dir().join(format!("poly_as_manifest_{tag}_{nanos}.{ext}"))
    }

    #[test]
    fn manifest_generation_and_immutability_refuses_overwrite() {
        let jsonl_path = temp_path("immut", "jsonl");
        let input_path = temp_path("immut_in", "jsonl");
        std::fs::write(&input_path, "{\"event\":\"dummy\"}\n").unwrap();
        std::fs::write(&jsonl_path, "{\"event\":\"summary\"}\n").unwrap();

        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let args = sample_args(jsonl_path.clone(), None);
        let ctx = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_01",
            input_capture_path: Some(&input_path),
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &args,
        };
        let receipt = write_run_manifest_sidecar(&ctx).unwrap();
        // Second write to the same manifest path must fail closed!
        assert!(write_run_manifest_sidecar(&ctx).is_err());

        let stats = LifecycleReportStats {
            windows_total: 2,
            windows_complete: 2,
            reconciliation_diff_micro: 0,
            ..Default::default()
        };
        write_finalization_sidecar(&receipt, &jsonl_path, &stats).unwrap();
        assert!(write_finalization_sidecar(&receipt, &jsonl_path, &stats).is_err());

        let manifest_path = manifest_path_for_jsonl(&jsonl_path);
        let fin_path = finalization_path_for_jsonl(&jsonl_path);
        let errs = verify_finalization_integrity(&manifest_path, &fin_path, &jsonl_path).unwrap();
        assert!(errs.is_empty(), "unexpected errors: {errs:?}");

        let _ = std::fs::remove_file(&jsonl_path);
        let _ = std::fs::remove_file(&input_path);
        let _ = std::fs::remove_file(&manifest_path);
        let _ = std::fs::remove_file(&fin_path);
    }

    #[test]
    fn manifest_records_explicit_candidate_id() {
        let jsonl_path = temp_path("cand_id", "jsonl");
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let mut args = sample_args(jsonl_path, Some(30_000));
        args.candidate_id = Some("cand_b_admit_cancel".to_string());
        let ctx = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_01",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &args,
        };
        let manifest = build_run_manifest(&ctx).unwrap();
        assert_eq!(
            manifest.candidate_id.as_deref(),
            Some("cand_b_admit_cancel")
        );
        assert!(manifest.experiment_id.contains("admit-cancel"));
    }

    #[test]
    fn manifest_records_ablation_controls_and_distinguishes_experiment_ids() {
        let jsonl_path = temp_path("ablation_ctrl", "jsonl");
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();

        let base_args = sample_args(jsonl_path.clone(), Some(30_000));
        let mut ab_args = sample_args(jsonl_path, Some(30_000));
        ab_args.exp_entry_toxic_flat_tol_micro = 1_000_000;
        ab_args.exp_leg1_max_notional_micro = Some(8_000_000);

        let build_for = |args: &LifecycleArgs| {
            build_run_manifest(&ManifestBuildContext {
                runtime_mode: "replay",
                dataset_or_session_id: "cap_01",
                input_capture_path: None,
                feed_health_policy: "organic",
                fee_schedule: FeeSchedule::btc_5m_default(),
                taker_delay_ms: 50,
                cfg: &cfg,
                args,
            })
            .unwrap()
        };
        let m_base = build_for(&base_args);
        let m_ab = build_for(&ab_args);

        assert_eq!(m_ab.candidate_settings.flat_tol_micro, 1_000_000);
        assert_eq!(
            m_ab.candidate_settings.leg1_max_notional_micro,
            Some(8_000_000)
        );
        assert_ne!(m_base.experiment_id, m_ab.experiment_id);
        assert!(m_ab.experiment_id.contains("tol1000000"));

        let mut usd_args = sample_args(temp_path("usd_flow_ctrl", "jsonl"), Some(30_000));
        usd_args.exp_entry_toxic_usd_flow_micro = Some(100_000_000);
        let m_usd = build_for(&usd_args);
        assert_eq!(
            m_usd.candidate_settings.usd_flow_threshold_micro,
            Some(100_000_000)
        );
        assert_ne!(m_base.experiment_id, m_usd.experiment_id);
        assert!(m_usd.experiment_id.contains("usdflow100000000"));
        assert!(m_ab.experiment_id.contains("cap8000000"));
    }

    #[test]
    fn manifest_records_profitable_cross_flags_and_omits_when_disabled() {
        let jsonl_path = temp_path("px_manifest", "jsonl");
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();

        let base_args = sample_args(jsonl_path.clone(), Some(30_000));
        let mut cb_args = sample_args(jsonl_path.clone(), Some(30_000));
        cb_args.exp_leg2_profit_cross_min_edge_micro = Some(20_000);
        cb_args.exp_leg2_profit_cross_mode = risk_lifecycle::ProfitableCrossMode::OnCrossesBook;

        let mut cb_tau_args = sample_args(jsonl_path.clone(), Some(30_000));
        cb_tau_args.exp_leg2_profit_cross_min_edge_micro = Some(20_000);
        cb_tau_args.exp_leg2_profit_cross_mode = risk_lifecycle::ProfitableCrossMode::OnCrossesBook;
        cb_tau_args.exp_leg2_profit_cross_max_tau_secs = Some(90);

        let mut all_args = sample_args(jsonl_path, Some(30_000));
        all_args.exp_leg2_profit_cross_min_edge_micro = Some(40_000);
        all_args.exp_leg2_profit_cross_mode = risk_lifecycle::ProfitableCrossMode::Always;

        let build_for = |args: &LifecycleArgs| {
            build_run_manifest(&ManifestBuildContext {
                runtime_mode: "replay",
                dataset_or_session_id: "cap_01",
                input_capture_path: None,
                feed_health_policy: "organic",
                fee_schedule: FeeSchedule::btc_5m_default(),
                taker_delay_ms: 50,
                cfg: &cfg,
                args,
            })
            .unwrap()
        };
        let m_base = build_for(&base_args);
        let m_cb = build_for(&cb_args);
        let m_cb_tau = build_for(&cb_tau_args);
        let m_all = build_for(&all_args);

        let base_json = serde_json::to_string(&m_base.candidate_settings).unwrap();
        assert!(!base_json.contains("leg2_profit_cross"));
        let cb_json = serde_json::to_string(&m_cb.candidate_settings).unwrap();
        assert!(!cb_json.contains("leg2_profit_cross_max_tau_secs"));

        assert_eq!(
            m_cb.candidate_settings.leg2_profit_cross_min_edge_micro,
            Some(20_000)
        );
        assert_eq!(
            m_cb.candidate_settings.leg2_profit_cross_mode.as_deref(),
            Some("on-crosses-book")
        );
        assert!(m_cb.experiment_id.contains("-px20000-cb"));
        assert!(!m_cb.experiment_id.contains("-tau"));

        assert_eq!(
            m_cb_tau.candidate_settings.leg2_profit_cross_max_tau_secs,
            Some(90)
        );
        assert!(m_cb_tau.experiment_id.contains("-px20000-cb-tau90"));
        assert_ne!(m_cb.experiment_id, m_cb_tau.experiment_id);

        assert_eq!(
            m_all.candidate_settings.leg2_profit_cross_min_edge_micro,
            Some(40_000)
        );
        assert_eq!(
            m_all.candidate_settings.leg2_profit_cross_mode.as_deref(),
            Some("always")
        );
        assert!(m_all.experiment_id.contains("-px40000-all"));
        assert_ne!(m_cb.experiment_id, m_all.experiment_id);
        assert_ne!(m_base.experiment_id, m_cb.experiment_id);
    }

    #[test]
    fn config_hashes_are_stable_and_change_on_parameter_edit() {
        let cfg1 = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let mut cfg2 = cfg1.clone();
        assert_eq!(
            hash_strategy_config(&cfg1).unwrap(),
            hash_strategy_config(&cfg2).unwrap()
        );
        cfg2.gamma = 0.15;
        assert_ne!(
            hash_strategy_config(&cfg1).unwrap(),
            hash_strategy_config(&cfg2).unwrap()
        );

        let args1 = sample_args(PathBuf::from("out.jsonl"), None);
        let mut args2 = sample_args(PathBuf::from("out.jsonl"), None);
        args2.latency_ms = 60;
        let ctx1 = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "s",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg1,
            args: &args1,
        };
        let mut ctx2 = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "s",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg1,
            args: &args2,
        };
        assert_ne!(
            hash_simulator_config(&ctx1).unwrap(),
            hash_simulator_config(&ctx2).unwrap()
        );
        ctx2.args = &args1;
        assert_eq!(
            hash_simulator_config(&ctx1).unwrap(),
            hash_simulator_config(&ctx2).unwrap()
        );
    }

    #[test]
    fn compare_paired_manifests_detects_mismatches() {
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let base_args = sample_args(PathBuf::from("base.jsonl"), None);
        let cand_args = sample_args(PathBuf::from("cand.jsonl"), Some(30_000));
        let mut m1 = build_run_manifest(&ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_20",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &base_args,
        })
        .unwrap();
        m1.git_dirty = false;
        let mut m2 = build_run_manifest(&ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_20",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &cand_args,
        })
        .unwrap();
        m2.git_dirty = false;

        // Same git, binary, strategy, simulator, input -> 0 mismatches
        assert!(compare_paired_manifests(&m1, &m2).is_empty());

        m2.binary_sha256 = "different_bin".to_string();
        m2.simulator_config_sha256 = "different_sim".to_string();
        m2.git_dirty = true;
        let errs = compare_paired_manifests(&m1, &m2);
        assert!(errs.iter().any(|e| e.contains("binary_sha256")));
        assert!(errs.iter().any(|e| e.contains("simulator_config_sha256")));
        assert!(errs.iter().any(|e| e.contains("git_dirty")));
    }

    #[test]
    fn compare_paired_manifests_rejects_unverifiable_identities() {
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let args = sample_args(PathBuf::from("unverifiable.jsonl"), None);
        let mut m1 = build_run_manifest(&ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_20",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &args,
        })
        .unwrap();
        m1.git_dirty = false;
        let mut m2 = m1.clone();

        // Both sides unresolved: equality of two `unknown` sentinels is not a verified match.
        m1.git_commit_sha = UNRESOLVED_IDENTITY.to_string();
        m1.binary_sha256 = UNRESOLVED_IDENTITY.to_string();
        m2.git_commit_sha = UNRESOLVED_IDENTITY.to_string();
        m2.binary_sha256 = UNRESOLVED_IDENTITY.to_string();
        let errs = compare_paired_manifests(&m1, &m2);
        assert!(errs.iter().any(|e| e.contains("git_commit_sha")));
        assert!(errs.iter().any(|e| e.contains("binary_sha256")));
    }

    #[test]
    fn verify_finalization_integrity_detects_manifest_and_output_tampering() {
        let jsonl_path = temp_path("tamper", "jsonl");
        std::fs::write(&jsonl_path, "{\"event\":\"a\"}\n").unwrap();
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let args = sample_args(jsonl_path.clone(), None);
        let receipt = write_run_manifest_sidecar(&ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_tamper",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &args,
        })
        .unwrap();
        let stats = LifecycleReportStats {
            windows_total: 1,
            windows_complete: 1,
            ..Default::default()
        };
        write_finalization_sidecar(&receipt, &jsonl_path, &stats).unwrap();

        let manifest_path = manifest_path_for_jsonl(&jsonl_path);
        let fin_path = finalization_path_for_jsonl(&jsonl_path);
        assert!(
            verify_finalization_integrity(&manifest_path, &fin_path, &jsonl_path)
                .unwrap()
                .is_empty()
        );

        // Tamper output JSONL
        std::fs::write(&jsonl_path, "{\"event\":\"tampered\"}\n").unwrap();
        let errs = verify_finalization_integrity(&manifest_path, &fin_path, &jsonl_path).unwrap();
        assert!(errs.iter().any(|e| e.contains("output_jsonl_sha256")));

        // Tamper manifest
        let orig_manifest = std::fs::read_to_string(&manifest_path).unwrap();
        std::fs::write(
            &manifest_path,
            orig_manifest.replace("cap_tamper", "cap_fake"),
        )
        .unwrap();
        let errs2 = verify_finalization_integrity(&manifest_path, &fin_path, &jsonl_path).unwrap();
        assert!(errs2.iter().any(|e| e.contains("manifest_sha256")));

        let _ = std::fs::remove_file(&jsonl_path);
        let _ = std::fs::remove_file(&manifest_path);
        let _ = std::fs::remove_file(&fin_path);
    }

    #[test]
    fn manifest_contains_zero_secrets_or_wallet_addresses() {
        let mut cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        cfg.execution_mode = ExecutionMode::Paper;
        cfg.max_combined_bid_micro = MicroUsdc(980_000);
        cfg.proxy_address = Some("0xDEAD_PROXY_ADDRESS".to_string());
        cfg.signer_address = Some("0xDEAD_SIGNER_ADDRESS".to_string());
        cfg.relayer_address = Some("0xDEAD_RELAYER_ADDRESS".to_string());
        cfg.credentials.signer_secret_key = Some(SecretString::from("SUPER_SECRET_PRIVATE_KEY"));
        cfg.credentials.clob_api_key = Some(SecretString::from("SECRET_CLOB_API_KEY"));
        cfg.credentials.clob_api_secret = Some(SecretString::from("SECRET_CLOB_API_SECRET"));
        cfg.credentials.clob_api_passphrase = Some(SecretString::from("SECRET_CLOB_PASSPHRASE"));
        cfg.credentials.relayer_api_key = Some(SecretString::from("SECRET_RELAYER_KEY"));
        cfg.credentials.chainlink_api_key = Some(SecretString::from("SECRET_CHAINLINK_KEY"));

        let args = sample_args(PathBuf::from("secret_check.jsonl"), None);
        let ctx = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_sec",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &args,
        };
        let manifest = build_run_manifest(&ctx).unwrap();
        let json_txt = serde_json::to_string_pretty(&manifest).unwrap();
        for forbidden in [
            "SUPER_SECRET_PRIVATE_KEY",
            "SECRET_CLOB_API_KEY",
            "SECRET_CLOB_API_SECRET",
            "SECRET_CLOB_PASSPHRASE",
            "SECRET_RELAYER_KEY",
            "SECRET_CHAINLINK_KEY",
            "0xDEAD_PROXY_ADDRESS",
            "0xDEAD_SIGNER_ADDRESS",
            "0xDEAD_RELAYER_ADDRESS",
        ] {
            assert!(
                !json_txt.contains(forbidden),
                "secret or wallet address leaked into manifest: {forbidden}"
            );
        }

        // Changing secrets/wallet addresses must also NOT change strategy_config_sha256
        let baseline_cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        assert_eq!(
            hash_strategy_config(&baseline_cfg).unwrap(),
            hash_strategy_config(&cfg).unwrap()
        );
    }

    #[test]
    fn ensure_run_output_available_rejects_rerun_before_output_is_cleared() {
        let jsonl_path = temp_path("guard", "jsonl");
        std::fs::write(&jsonl_path, "{\"event\":\"prior-run\"}\n").unwrap();
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let args = sample_args(jsonl_path.clone(), None);
        assert!(ensure_run_output_available(&jsonl_path).is_ok());

        write_run_manifest_sidecar(&ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "cap_guard",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &args,
        })
        .unwrap();

        let err = ensure_run_output_available(&jsonl_path).unwrap_err();
        assert!(
            err.to_string()
                .contains("refusing to overwrite existing experiment manifest")
        );
        // The guard runs before `JsonlWriter::create`, so the earlier output survives.
        assert_eq!(
            std::fs::read_to_string(&jsonl_path).unwrap(),
            "{\"event\":\"prior-run\"}\n"
        );

        let _ = std::fs::remove_file(&jsonl_path);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&jsonl_path));
    }

    #[test]
    fn kelly_manifest_settings_preserve_baseline_hash_when_disabled() {
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let base_args = sample_args(temp_path("kelly_base", "jsonl"), None);
        let base_ctx = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "kelly_test",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &base_args,
        };
        let base_manifest = build_run_manifest(&base_ctx).unwrap();
        assert!(base_manifest.kelly_settings.is_none());

        let mut kelly_args = sample_args(temp_path("kelly_on", "jsonl"), None);
        kelly_args.kelly.bankroll = Some(risk_lifecycle::BankrollSpec::Preset(
            risk_lifecycle::BankrollPreset::Medium,
        ));
        let kelly_ctx = ManifestBuildContext {
            runtime_mode: "replay",
            dataset_or_session_id: "kelly_test",
            input_capture_path: None,
            feed_health_policy: "organic",
            fee_schedule: FeeSchedule::btc_5m_default(),
            taker_delay_ms: 50,
            cfg: &cfg,
            args: &kelly_args,
        };
        let kelly_manifest = build_run_manifest(&kelly_ctx).unwrap();
        assert_eq!(
            kelly_manifest
                .kelly_settings
                .as_ref()
                .map(|k| k.bankroll_label.as_str()),
            Some("medium")
        );
        assert_ne!(
            base_manifest.simulator_config_sha256,
            kelly_manifest.simulator_config_sha256
        );
        assert!(base_manifest.kelly_start_state_sha256.is_none());
        assert!(kelly_manifest.kelly_start_state_sha256.is_some());

        let mut kelly_manifest_other = kelly_manifest.clone();
        kelly_manifest_other.kelly_start_state_sha256 = Some("different_kelly_state".to_string());
        let paired_errs = compare_paired_manifests(&kelly_manifest, &kelly_manifest_other);
        assert!(
            paired_errs
                .iter()
                .any(|e| e.contains("kelly_start_state_sha256"))
        );
    }
}
