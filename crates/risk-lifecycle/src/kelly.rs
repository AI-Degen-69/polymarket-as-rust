use std::collections::VecDeque;
use std::path::Path;

use core_types::{MicroUsdc, ONE_DOLLAR_MICRO};
use serde::{Deserialize, Serialize};

use crate::error::RiskLifecycleError;

/// Maximum allowed starting bankroll in USD (`$1,000,000`).
const MAX_BANKROLL_USD: u64 = 1_000_000;
/// Minimum allowed hard cap per leg in micro-USDC (`$5.00`).
const MIN_HARD_CAP_MICRO: u64 = 5 * ONE_DOLLAR_MICRO;
/// Conservative loss-fraction floor used when 0 losing windows have been observed yet.
const DEFAULT_CONSERVATIVE_LOSS_FLOOR: f64 = 0.20;
/// Current schema version for persisted Kelly state files.
pub const KELLY_STATE_SCHEMA_VERSION: u32 = 1;
/// Upper bound on rolling cycle history length to prevent unbounded allocations.
pub const MAX_ROLLING_WINDOW_LEN: usize = 100_000;
/// Default floor for the empirical `f_eff*` estimate. A zero edge quotes a small probe instead of halting,
/// so the sizer keeps collecting windows and can recover.
const DEFAULT_MIN_F_EFF: f64 = 0.05;
/// Default prior weight (in decided windows) used to shrink `f_eff*` toward `warmup_f_eff`.
const DEFAULT_F_EFF_PRIOR_WINDOWS: usize = 100;
/// Default maximum change of `f_eff*` at one recalibration.
const DEFAULT_F_EFF_MAX_STEP: f64 = 0.25;

const fn default_min_f_eff() -> f64 {
    DEFAULT_MIN_F_EFF
}

const fn default_f_eff_prior_windows() -> usize {
    DEFAULT_F_EFF_PRIOR_WINDOWS
}

const fn default_f_eff_max_step() -> f64 {
    DEFAULT_F_EFF_MAX_STEP
}

/// Predefined starting bankroll tiers for Kelly-calibrated sizing.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum BankrollPreset {
    /// Small starting bankroll (`$100`).
    Small,
    /// Medium starting bankroll (`$500`).
    Medium,
    /// Large starting bankroll (`$1,000`).
    Large,
}

impl BankrollPreset {
    /// Returns the preset starting capital in whole USD.
    #[must_use]
    pub const fn usd(self) -> u64 {
        match self {
            Self::Small => 100,
            Self::Medium => 500,
            Self::Large => 1_000,
        }
    }

    /// Returns the canonical lowercase preset name.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Small => "small",
            Self::Medium => "medium",
            Self::Large => "large",
        }
    }
}

/// Operator bankroll specification: either a named tier (`small`, `medium`, `large`) or custom USD.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum BankrollSpec {
    /// Named tier preset.
    Preset(BankrollPreset),
    /// Explicit positive integer USD amount.
    CustomUsd(u64),
}

impl BankrollSpec {
    /// Parses a bankroll specification from CLI/script input (`small`, `medium`, `large`, or positive USD).
    pub fn parse(raw: &str) -> Result<Self, String> {
        let trimmed = raw.trim();
        if trimmed.eq_ignore_ascii_case("small") {
            return Ok(Self::Preset(BankrollPreset::Small));
        }
        if trimmed.eq_ignore_ascii_case("medium") {
            return Ok(Self::Preset(BankrollPreset::Medium));
        }
        if trimmed.eq_ignore_ascii_case("large") {
            return Ok(Self::Preset(BankrollPreset::Large));
        }
        let usd = trimmed.parse::<u64>().map_err(|_| {
            format!(
                "invalid bankroll '{raw}': expected 'small', 'medium', 'large', or integer USD in 1..={MAX_BANKROLL_USD}"
            )
        })?;
        if usd == 0 || usd > MAX_BANKROLL_USD {
            return Err(format!(
                "invalid bankroll '{raw}': USD amount must be in 1..={MAX_BANKROLL_USD}"
            ));
        }
        Ok(Self::CustomUsd(usd))
    }

    /// Returns the starting bankroll in whole USD.
    #[must_use]
    pub const fn usd(self) -> u64 {
        match self {
            Self::Preset(p) => p.usd(),
            Self::CustomUsd(u) => u,
        }
    }

    /// Returns the starting bankroll in micro-USDC.
    #[must_use]
    pub const fn micro_usdc(self) -> MicroUsdc {
        MicroUsdc(self.usd().saturating_mul(ONE_DOLLAR_MICRO))
    }

    /// Returns the canonical CLI/stem label (`small`, `medium`, `large`, or `<usd>`).
    #[must_use]
    pub fn label(self) -> String {
        match self {
            Self::Preset(p) => p.as_str().to_string(),
            Self::CustomUsd(u) => u.to_string(),
        }
    }
}

/// Configuration for Kelly-calibrated capital allocation and drawdown controls.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct KellyConfig {
    /// Initial starting bankroll $W_0$ in micro-USDC.
    pub initial_bankroll_micro: MicroUsdc,
    /// Fractional Kelly multiplier $c \in (0, 0.50]$ (default `0.25` Quarter-Kelly).
    pub kelly_fraction_c: f64,
    /// Absolute per-leg notional ceiling $V_{\text{hard\_cap}}$ in micro-USDC (default `$300`).
    pub hard_cap_micro: MicroUsdc,
    /// Per-quote risk budget fraction $\alpha_{\text{slice}} \in (0, 1]$ of $V_{\max, t}$ (default `0.20`).
    pub slice_alpha: f64,
    /// Conservative effective Kelly fraction used during warmup ($N < \text{min\_sample\_windows}$, default `0.50`).
    pub warmup_f_eff: f64,
    /// Minimum active windows required before switching from warmup to empirical Kelly (default `100`).
    pub min_sample_windows: usize,
    /// Number of active windows between rolling empirical recalibrations (default `50`).
    pub recalibration_interval: usize,
    /// Maximum rolling history length in active windows (default `200`).
    pub rolling_window_len: usize,
    /// Wilson lower-bound z-score applied to empirical `p_pair` (default `1.0`).
    pub confidence_z: f64,
    /// Trailing equity drawdown threshold triggering Quarter/Half step-down (default `0.15`).
    pub dd_stepdown_pct: f64,
    /// Trailing equity drawdown threshold triggering full quoting halt (default `0.25`).
    pub dd_halt_pct: f64,
    /// Lower floor of the empirical `f_eff*` in `(0, 1]` (default `0.05`).
    ///
    /// A zero or negative empirical edge sizes at this probe fraction instead of halting. A halt would
    /// stop fills, and a sizer without new fills can never recalibrate, so it would stay halted forever.
    #[serde(default = "default_min_f_eff")]
    pub min_f_eff: f64,
    /// Prior weight in decided windows for shrinking `f_eff*` toward `warmup_f_eff` (default `100`).
    ///
    /// Shrinkage keeps a small sample from moving `f_eff*` straight to `0.0` or `1.0`. Set to `0` to disable.
    #[serde(default = "default_f_eff_prior_windows")]
    pub f_eff_prior_windows: usize,
    /// Maximum change of `f_eff*` at one recalibration in `(0, 1]` (default `0.25`).
    #[serde(default = "default_f_eff_max_step")]
    pub f_eff_max_step: f64,
}

impl KellyConfig {
    /// Constructs default Library-calibrated Kelly parameters for the given starting bankroll.
    #[must_use]
    pub const fn for_bankroll(initial_bankroll_micro: MicroUsdc) -> Self {
        Self {
            initial_bankroll_micro,
            kelly_fraction_c: 0.25,
            hard_cap_micro: MicroUsdc(300 * ONE_DOLLAR_MICRO),
            slice_alpha: 0.20,
            warmup_f_eff: 0.50,
            min_sample_windows: 100,
            recalibration_interval: 50,
            rolling_window_len: 200,
            confidence_z: 1.0,
            dd_stepdown_pct: 0.15,
            dd_halt_pct: 0.25,
            min_f_eff: DEFAULT_MIN_F_EFF,
            f_eff_prior_windows: DEFAULT_F_EFF_PRIOR_WINDOWS,
            f_eff_max_step: DEFAULT_F_EFF_MAX_STEP,
        }
    }

    /// Validates all Kelly configuration invariants.
    pub fn validate(&self) -> Result<(), RiskLifecycleError> {
        let max_bankroll_micro = MAX_BANKROLL_USD.saturating_mul(ONE_DOLLAR_MICRO);
        if self.initial_bankroll_micro.0 == 0 || self.initial_bankroll_micro.0 > max_bankroll_micro
        {
            return Err(RiskLifecycleError::InvalidConfig(format!(
                "initial_bankroll_micro must be in 1..={max_bankroll_micro}"
            )));
        }
        if !self.kelly_fraction_c.is_finite()
            || self.kelly_fraction_c <= 0.0
            || self.kelly_fraction_c > 0.50
        {
            return Err(RiskLifecycleError::InvalidConfig(
                "kelly_fraction_c must be finite in (0.0, 0.50]".to_string(),
            ));
        }
        if self.hard_cap_micro.0 < MIN_HARD_CAP_MICRO {
            return Err(RiskLifecycleError::InvalidConfig(format!(
                "hard_cap_micro must be >= {MIN_HARD_CAP_MICRO} ($5.00)"
            )));
        }
        if !self.slice_alpha.is_finite() || self.slice_alpha <= 0.0 || self.slice_alpha > 1.0 {
            return Err(RiskLifecycleError::InvalidConfig(
                "slice_alpha must be finite in (0.0, 1.0]".to_string(),
            ));
        }
        if !self.warmup_f_eff.is_finite() || self.warmup_f_eff <= 0.0 || self.warmup_f_eff > 1.0 {
            return Err(RiskLifecycleError::InvalidConfig(
                "warmup_f_eff must be finite in (0.0, 1.0]".to_string(),
            ));
        }
        if self.min_sample_windows == 0 {
            return Err(RiskLifecycleError::InvalidConfig(
                "min_sample_windows must be >= 1".to_string(),
            ));
        }
        if self.min_sample_windows > MAX_ROLLING_WINDOW_LEN {
            return Err(RiskLifecycleError::InvalidConfig(format!(
                "min_sample_windows must be <= {MAX_ROLLING_WINDOW_LEN}"
            )));
        }
        if self.recalibration_interval == 0 {
            return Err(RiskLifecycleError::InvalidConfig(
                "recalibration_interval must be >= 1".to_string(),
            ));
        }
        if self.rolling_window_len < self.min_sample_windows {
            return Err(RiskLifecycleError::InvalidConfig(
                "rolling_window_len must be >= min_sample_windows".to_string(),
            ));
        }
        if self.rolling_window_len > MAX_ROLLING_WINDOW_LEN {
            return Err(RiskLifecycleError::InvalidConfig(format!(
                "rolling_window_len must be <= {MAX_ROLLING_WINDOW_LEN}"
            )));
        }
        if !self.confidence_z.is_finite() || self.confidence_z < 0.0 || self.confidence_z > 4.0 {
            return Err(RiskLifecycleError::InvalidConfig(
                "confidence_z must be finite in [0.0, 4.0]".to_string(),
            ));
        }
        if !self.dd_stepdown_pct.is_finite()
            || self.dd_stepdown_pct <= 0.0
            || self.dd_stepdown_pct >= 1.0
        {
            return Err(RiskLifecycleError::InvalidConfig(
                "dd_stepdown_pct must be finite in (0.0, 1.0)".to_string(),
            ));
        }
        if !self.dd_halt_pct.is_finite()
            || self.dd_halt_pct <= self.dd_stepdown_pct
            || self.dd_halt_pct > 1.0
        {
            return Err(RiskLifecycleError::InvalidConfig(
                "dd_halt_pct must be finite in (dd_stepdown_pct, 1.0]".to_string(),
            ));
        }
        if !self.min_f_eff.is_finite() || self.min_f_eff <= 0.0 || self.min_f_eff > 1.0 {
            return Err(RiskLifecycleError::InvalidConfig(
                "min_f_eff must be finite in (0.0, 1.0]".to_string(),
            ));
        }
        if self.f_eff_prior_windows > MAX_ROLLING_WINDOW_LEN {
            return Err(RiskLifecycleError::InvalidConfig(format!(
                "f_eff_prior_windows must be <= {MAX_ROLLING_WINDOW_LEN}"
            )));
        }
        if !self.f_eff_max_step.is_finite()
            || self.f_eff_max_step <= 0.0
            || self.f_eff_max_step > 1.0
        {
            return Err(RiskLifecycleError::InvalidConfig(
                "f_eff_max_step must be finite in (0.0, 1.0]".to_string(),
            ));
        }
        // The probe floor must not sit above the warmup prior. Otherwise the first recalibration
        // lifts f_eff* from warmup to the floor and breaks f_eff_max_step in one move.
        if self.min_f_eff > self.warmup_f_eff {
            return Err(RiskLifecycleError::InvalidConfig(
                "min_f_eff must be <= warmup_f_eff".to_string(),
            ));
        }
        Ok(())
    }
}

/// Active operational regime of the Kelly sizing engine.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum KellyRegime {
    /// Fewer than `min_sample_windows` active cycles observed; using conservative `warmup_f_eff`.
    Warmup,
    /// Empirical Kelly active with normal multiplier `c`.
    Active,
    /// Trailing drawdown `>= dd_stepdown_pct`; multiplier stepped down.
    SteppedDown,
    /// Trailing drawdown `>= dd_halt_pct` or zero equity; fresh quoting halted.
    HaltedDrawdown,
}

impl KellyRegime {
    /// Canonical lowercase regime identifier for logs and telemetry.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Warmup => "warmup",
            Self::Active => "active",
            Self::SteppedDown => "stepped_down",
            Self::HaltedDrawdown => "halted_drawdown",
        }
    }
}

/// Completed active-window observation stored in the rolling empirical buffer.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct KellyCycleSample {
    /// Realized net PnL of the window in micro-USDC.
    pub net_pnl_micro: i64,
    /// Active per-leg notional cap $V_{\max, t}$ during that window in micro-USDC.
    pub v_max_micro: u64,
}

/// Point-in-time Kelly sizing state and derived Station 7 limits.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct KellySizingSnapshot {
    /// Current equity anchor $W_t$ in micro-USDC.
    pub bankroll_micro: u64,
    /// High-water mark equity $W_{\text{peak}}$ in micro-USDC.
    pub peak_bankroll_micro: u64,
    /// Current trailing drawdown fraction in `[0.0, 1.0]`.
    pub drawdown_pct: f64,
    /// Effective fractional Kelly multiplier $c$ after any drawdown step-down.
    pub effective_c: f64,
    /// Effective Kelly fraction $f_{\text{eff}}^*$ in `[0.0, 1.0]`.
    pub f_eff: f64,
    /// Derived dynamic per-leg notional ceiling $V_{\max, t}$ in micro-USDC (`0` when halted).
    pub v_max_micro: MicroUsdc,
    /// Non-zero exposure ceiling preserved for Tier 4 utilization and reducing unwinds when halted.
    pub exposure_v_max_micro: MicroUsdc,
    /// Derived per-quote risk budget $\lfloor \alpha_{\text{slice}} \cdot V_{\max, t} \rfloor$ in micro-USDC.
    pub slice_notional_micro: MicroUsdc,
    /// `true` when fresh quoting must halt (trailing drawdown).
    pub halted: bool,
    /// Active Kelly regime.
    pub regime: KellyRegime,
    /// Total active (non-zero fill) windows observed.
    pub cycles_observed: usize,
    /// Whether empirical estimation has activated ($N \ge \text{min\_sample\_windows}$).
    pub empirical_active: bool,
    /// Raw empirical win rate $p_{\text{pair}}$ when empirical mode is active.
    pub p_pair_raw: Option<f64>,
    /// Conservative Wilson lower bound on $p_{\text{pair}}$ when empirical mode is active.
    pub p_pair_lcb: Option<f64>,
    /// Average winning return fraction $g_{\text{pair}}$ relative to $V_{\max, t}$.
    pub g_pair: Option<f64>,
    /// Average losing fraction $l_{\text{unhedged}}$ relative to $V_{\max, t}$.
    pub l_unhedged: Option<f64>,
}

/// Computes the unlevered binary directional Kelly fraction `(p - c) / (1 - c)` clamped to `>= 0`.
#[must_use]
pub fn binary_directional_kelly(p: f64, c: f64) -> f64 {
    if !p.is_finite() || !c.is_finite() || c <= 0.0 || c >= 1.0 || p <= c {
        return 0.0;
    }
    ((p - c) / (1.0 - c)).max(0.0)
}

/// Computes the fractional-loss pair-cycle Kelly fraction `(p_pair / l) - ((1 - p_pair) / g)`.
#[must_use]
pub fn pair_cycle_kelly(p_pair: f64, g_pair: f64, l_unhedged: f64) -> f64 {
    if !p_pair.is_finite()
        || !g_pair.is_finite()
        || !l_unhedged.is_finite()
        || g_pair <= 0.0
        || l_unhedged <= 0.0
    {
        return 0.0;
    }
    let p = p_pair.clamp(0.0, 1.0);
    let raw = (p / l_unhedged) - ((1.0 - p) / g_pair);
    if raw.is_finite() { raw } else { 0.0 }
}

/// Computes the Wilson score lower confidence bound for a binomial proportion in `[0.0, 1.0]`.
#[must_use]
pub fn wilson_lower_bound(wins: usize, total: usize, z: f64) -> f64 {
    if total == 0 || !z.is_finite() || z < 0.0 {
        return 0.0;
    }
    let n = total as f64;
    let p_hat = (wins as f64 / n).clamp(0.0, 1.0);
    if z == 0.0 {
        return p_hat;
    }
    let z2 = z * z;
    let denom = 1.0 + z2 / n;
    let center = p_hat + z2 / (2.0 * n);
    let rad = z * ((p_hat * (1.0 - p_hat) + z2 / (4.0 * n)) / n).sqrt();
    ((center - rad) / denom).clamp(0.0, 1.0)
}

/// Derives the price-adjusted base order size in whole shares from $V_{\max, t}$ and $\alpha_{\text{slice}} V_{\max, t}$.
///
/// Returns `0` when halted (`v_max_micro == 0`), price is zero, or $V_{\max, t}$ cannot afford
/// `min_order_size_shares` at `price`. Otherwise clamps between `min_order_size_shares` and `Q_max(p)`.
#[must_use]
pub fn price_adjusted_base_shares(
    v_max_micro: MicroUsdc,
    slice_notional_micro: MicroUsdc,
    price: MicroUsdc,
    min_order_size_shares: u64,
) -> u64 {
    if price.0 == 0 || v_max_micro.0 == 0 {
        return 0;
    }
    let q_max_whole = v_max_micro.0 / price.0;
    if q_max_whole < min_order_size_shares {
        return 0;
    }
    let slice_shares = slice_notional_micro.0 / price.0;
    slice_shares.max(min_order_size_shares).min(q_max_whole)
}

/// Serializable state file for persisting Kelly compounding and rolling empirical history across runs.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct KellyStateFile {
    /// File schema version (`1`).
    pub schema_version: u32,
    /// Kelly configuration bound to this state file.
    pub config: KellyConfig,
    /// Current equity anchor $W_t$ in micro-USDC.
    pub bankroll_micro: u64,
    /// High-water mark equity $W_{\text{peak}}$ in micro-USDC.
    pub peak_bankroll_micro: u64,
    /// Maximum observed trailing drawdown fraction.
    pub max_drawdown_pct: f64,
    /// Total active cycles observed.
    pub total_observed_cycles: usize,
    /// Cycle count at the last empirical recalibration.
    pub last_recal_cycle: usize,
    /// Whether empirical mode has activated.
    pub empirical_active: bool,
    /// Current calibrated `f_eff*`.
    pub f_eff_star: f64,
    /// Last empirical raw win rate.
    pub last_p_pair_raw: Option<f64>,
    /// Last empirical Wilson lower-bound win rate.
    pub last_p_pair_lcb: Option<f64>,
    /// Last empirical average winning return fraction.
    pub last_g_pair: Option<f64>,
    /// Last empirical average losing fraction.
    pub last_l_unhedged: Option<f64>,
    /// Rolling buffer of recent active-window outcomes.
    pub recent_cycles: VecDeque<KellyCycleSample>,
}

/// Stateful Kelly-calibrated capital allocation and drawdown-control engine.
#[derive(Debug, Clone)]
pub struct KellySizer {
    config: KellyConfig,
    bankroll_micro: u64,
    peak_bankroll_micro: u64,
    max_drawdown_pct: f64,
    total_observed_cycles: usize,
    last_recal_cycle: usize,
    empirical_active: bool,
    f_eff_star: f64,
    last_p_pair_raw: Option<f64>,
    last_p_pair_lcb: Option<f64>,
    last_g_pair: Option<f64>,
    last_l_unhedged: Option<f64>,
    recent_cycles: VecDeque<KellyCycleSample>,
}

impl KellySizer {
    /// Creates a new `KellySizer` from a validated `KellyConfig`.
    pub fn new(config: KellyConfig) -> Result<Self, RiskLifecycleError> {
        config.validate()?;
        let initial = config.initial_bankroll_micro.0;
        Ok(Self {
            config,
            bankroll_micro: initial,
            peak_bankroll_micro: initial,
            max_drawdown_pct: 0.0,
            total_observed_cycles: 0,
            last_recal_cycle: 0,
            empirical_active: false,
            f_eff_star: config.warmup_f_eff,
            last_p_pair_raw: None,
            last_p_pair_lcb: None,
            last_g_pair: None,
            last_l_unhedged: None,
            recent_cycles: VecDeque::with_capacity(config.rolling_window_len),
        })
    }

    /// Returns the bound `KellyConfig`.
    #[must_use]
    pub const fn config(&self) -> KellyConfig {
        self.config
    }

    /// Returns the current bankroll anchor $W_t$ in micro-USDC.
    #[must_use]
    pub const fn bankroll_micro(&self) -> u64 {
        self.bankroll_micro
    }

    /// Returns the high-water mark equity $W_{\text{peak}}$ in micro-USDC.
    #[must_use]
    pub const fn peak_bankroll_micro(&self) -> u64 {
        self.peak_bankroll_micro
    }

    /// Returns the maximum observed trailing drawdown fraction in `[0.0, 1.0]`.
    #[must_use]
    pub const fn max_drawdown_pct(&self) -> f64 {
        self.max_drawdown_pct
    }

    /// Returns the current trailing drawdown fraction in `[0.0, 1.0]`.
    #[must_use]
    pub fn current_drawdown_pct(&self) -> f64 {
        if self.peak_bankroll_micro == 0 {
            1.0
        } else {
            self.peak_bankroll_micro.saturating_sub(self.bankroll_micro) as f64
                / self.peak_bankroll_micro as f64
        }
    }

    /// Computes the current sizing snapshot without mutating state.
    #[must_use]
    pub fn snapshot(&self) -> KellySizingSnapshot {
        let drawdown_pct = self.current_drawdown_pct();

        let (regime, halted, effective_c, f_eff) =
            if self.bankroll_micro == 0 || drawdown_pct >= self.config.dd_halt_pct {
                (KellyRegime::HaltedDrawdown, true, 0.0, 0.0)
            } else if drawdown_pct >= self.config.dd_stepdown_pct {
                let stepped_c = (self.config.kelly_fraction_c * 0.5).min(0.25);
                let f = if self.empirical_active {
                    self.f_eff_star
                } else {
                    self.config.warmup_f_eff
                };
                (KellyRegime::SteppedDown, false, stepped_c, f)
            } else if self.empirical_active {
                (
                    KellyRegime::Active,
                    false,
                    self.config.kelly_fraction_c,
                    self.f_eff_star,
                )
            } else {
                (
                    KellyRegime::Warmup,
                    false,
                    self.config.kelly_fraction_c,
                    self.config.warmup_f_eff,
                )
            };

        let baseline_exposure = (self.config.kelly_fraction_c
            * self.config.warmup_f_eff
            * (self
                .bankroll_micro
                .max(self.config.initial_bankroll_micro.0 / 4)) as f64)
            .floor() as u64;
        let exposure_floor = MIN_HARD_CAP_MICRO.min(self.config.hard_cap_micro.0);
        let fallback_exposure_v_max = MicroUsdc(
            baseline_exposure
                .max(exposure_floor)
                .min(self.config.hard_cap_micro.0),
        );

        if halted {
            return KellySizingSnapshot {
                bankroll_micro: self.bankroll_micro,
                peak_bankroll_micro: self.peak_bankroll_micro,
                drawdown_pct,
                effective_c,
                f_eff,
                v_max_micro: MicroUsdc::ZERO,
                exposure_v_max_micro: fallback_exposure_v_max,
                slice_notional_micro: MicroUsdc::ZERO,
                halted: true,
                regime,
                cycles_observed: self.total_observed_cycles,
                empirical_active: self.empirical_active,
                p_pair_raw: self.last_p_pair_raw,
                p_pair_lcb: self.last_p_pair_lcb,
                g_pair: self.last_g_pair,
                l_unhedged: self.last_l_unhedged,
            };
        }

        let raw_v_max = (effective_c * f_eff * self.bankroll_micro as f64).floor() as u64;
        let v_max_micro = MicroUsdc(raw_v_max.min(self.config.hard_cap_micro.0));
        let effectively_halted = v_max_micro.0 == 0;
        let exposure_v_max_micro = if effectively_halted {
            fallback_exposure_v_max
        } else {
            v_max_micro
        };
        let slice_notional_micro =
            MicroUsdc(((v_max_micro.0 as f64) * self.config.slice_alpha).floor() as u64);

        KellySizingSnapshot {
            bankroll_micro: self.bankroll_micro,
            peak_bankroll_micro: self.peak_bankroll_micro,
            drawdown_pct,
            effective_c,
            f_eff,
            v_max_micro,
            exposure_v_max_micro,
            slice_notional_micro,
            halted: effectively_halted,
            regime,
            cycles_observed: self.total_observed_cycles,
            empirical_active: self.empirical_active,
            p_pair_raw: self.last_p_pair_raw,
            p_pair_lcb: self.last_p_pair_lcb,
            g_pair: self.last_g_pair,
            l_unhedged: self.last_l_unhedged,
        }
    }

    /// Updates bankroll, drawdown HWM, and rolling empirical Kelly estimates on window settlement.
    pub fn record_window_outcome(
        &mut self,
        window_net_pnl_micro: i64,
        window_fills: u64,
        active_v_max_micro: MicroUsdc,
    ) -> KellySizingSnapshot {
        let updated_bankroll = i128::from(self.bankroll_micro)
            .saturating_add(i128::from(window_net_pnl_micro))
            .max(0);
        self.bankroll_micro = u64::try_from(updated_bankroll).unwrap_or(u64::MAX);
        self.peak_bankroll_micro = self.peak_bankroll_micro.max(self.bankroll_micro);
        self.max_drawdown_pct = self.max_drawdown_pct.max(self.current_drawdown_pct());

        if window_fills > 0 && active_v_max_micro.0 > 0 {
            self.recent_cycles.push_back(KellyCycleSample {
                net_pnl_micro: window_net_pnl_micro,
                v_max_micro: active_v_max_micro.0,
            });
            while self.recent_cycles.len() > self.config.rolling_window_len {
                self.recent_cycles.pop_front();
            }
            self.total_observed_cycles = self.total_observed_cycles.saturating_add(1);

            let should_recalibrate = self.total_observed_cycles >= self.config.min_sample_windows
                && (!self.empirical_active
                    || self
                        .total_observed_cycles
                        .saturating_sub(self.last_recal_cycle)
                        >= self.config.recalibration_interval);

            if should_recalibrate {
                self.recalibrate_empirical();
            }
        }

        self.snapshot()
    }

    fn recalibrate_empirical(&mut self) {
        if self.recent_cycles.is_empty() {
            return;
        }

        let mut wins: usize = 0;
        let mut losses: usize = 0;
        let mut win_ret_sum: f64 = 0.0;
        let mut loss_ret_sum: f64 = 0.0;

        for sample in &self.recent_cycles {
            if sample.v_max_micro == 0 {
                continue;
            }
            let denom = sample.v_max_micro as f64;
            if sample.net_pnl_micro > 0 {
                wins = wins.saturating_add(1);
                win_ret_sum += (sample.net_pnl_micro as f64) / denom;
            } else if sample.net_pnl_micro < 0 {
                losses = losses.saturating_add(1);
                loss_ret_sum += (sample.net_pnl_micro.unsigned_abs() as f64) / denom;
            }
            // A flat window (net == 0) is a draw. It says nothing about the edge, so it stays out of the
            // win rate. Counting it in the denominator biased p_pair down.
        }

        self.last_recal_cycle = self.total_observed_cycles;
        let decided = wins.saturating_add(losses);
        if decided == 0 {
            // Flat-only history carries no edge information. Keep the last estimate.
            return;
        }

        let p_raw = (wins as f64 / decided as f64).clamp(0.0, 1.0);
        let p_lcb = wilson_lower_bound(wins, decided, self.config.confidence_z);
        let g_pair = if wins > 0 {
            win_ret_sum / wins as f64
        } else {
            0.0
        };
        let l_unhedged = if losses > 0 {
            (loss_ret_sum / losses as f64).max(1e-9)
        } else {
            DEFAULT_CONSERVATIVE_LOSS_FLOOR
        };

        self.last_p_pair_raw = Some(p_raw);
        self.last_p_pair_lcb = Some(p_lcb);
        self.last_g_pair = Some(g_pair);
        self.last_l_unhedged = Some(l_unhedged);

        let target = if wins == 0 {
            0.0
        } else {
            pair_cycle_kelly(p_lcb, g_pair, l_unhedged).clamp(0.0, 1.0)
        };

        // Shrink toward the warmup prior, then cap the step. Without both, one sample moves f_eff*
        // straight to 0.0 or 1.0 and the size flips between nothing and the hard cap.
        let prior_w = self.config.f_eff_prior_windows as f64;
        let prior = self.config.warmup_f_eff;
        let n = decided as f64;
        let shrunk = if prior_w > 0.0 && n + prior_w > 0.0 {
            ((n * target) + (prior_w * prior)) / (n + prior_w)
        } else {
            target
        };
        let prev = self.f_eff_star;
        let step = self.config.f_eff_max_step;
        let smoothed = prev + (shrunk - prev).clamp(-step, step);
        self.f_eff_star = if smoothed.is_finite() {
            smoothed.clamp(self.config.min_f_eff, 1.0)
        } else {
            prev.clamp(self.config.min_f_eff, 1.0)
        };

        self.empirical_active = true;
    }

    /// Loads persisted state from `path` if it exists (verifying config match), or initializes fresh.
    pub fn load_or_init(
        path: &Path,
        expected_config: KellyConfig,
    ) -> Result<Self, RiskLifecycleError> {
        expected_config.validate()?;
        let raw = match std::fs::read_to_string(path) {
            Ok(contents) => contents,
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => {
                return Self::new(expected_config);
            }
            Err(err) => {
                return Err(RiskLifecycleError::StateError(format!(
                    "failed to read Kelly state '{}': {err}",
                    path.display()
                )));
            }
        };
        let state: KellyStateFile = serde_json::from_str(&raw).map_err(|err| {
            RiskLifecycleError::StateError(format!(
                "failed to parse Kelly state '{}': {err}",
                path.display()
            ))
        })?;
        if state.schema_version != KELLY_STATE_SCHEMA_VERSION {
            return Err(RiskLifecycleError::StateError(format!(
                "unsupported Kelly state schema_version {} in '{}' (expected {KELLY_STATE_SCHEMA_VERSION})",
                state.schema_version,
                path.display()
            )));
        }
        state.config.validate()?;
        if state.config != expected_config {
            return Err(RiskLifecycleError::StateError(format!(
                "Kelly state '{}' config mismatch: stored {:?} != requested {:?}",
                path.display(),
                state.config,
                expected_config
            )));
        }
        if !state.max_drawdown_pct.is_finite()
            || state.max_drawdown_pct < 0.0
            || state.max_drawdown_pct > 1.0
        {
            return Err(RiskLifecycleError::StateError(format!(
                "invalid max_drawdown_pct {} in '{}'",
                state.max_drawdown_pct,
                path.display()
            )));
        }
        if !state.f_eff_star.is_finite() || state.f_eff_star < 0.0 || state.f_eff_star > 1.0 {
            return Err(RiskLifecycleError::StateError(format!(
                "invalid f_eff_star {} in '{}'",
                state.f_eff_star,
                path.display()
            )));
        }
        if state.last_recal_cycle > state.total_observed_cycles {
            return Err(RiskLifecycleError::StateError(format!(
                "invalid last_recal_cycle {} > total_observed_cycles {} in '{}'",
                state.last_recal_cycle,
                state.total_observed_cycles,
                path.display()
            )));
        }
        // Heal states written by older builds that froze at f_eff* = 0.0 with empirical mode on.
        // A zero fraction halts quoting, and a halted sizer records no cycles, so it never recovered.
        let f_eff_star = if state.empirical_active && state.f_eff_star < expected_config.min_f_eff {
            expected_config.min_f_eff
        } else {
            state.f_eff_star
        };

        let bad_unit_prob =
            |v: Option<f64>| v.is_some_and(|x| !x.is_finite() || !(0.0..=1.0).contains(&x));
        let bad_nonneg = |v: Option<f64>| v.is_some_and(|x| !x.is_finite() || x < 0.0);
        if bad_unit_prob(state.last_p_pair_raw)
            || bad_unit_prob(state.last_p_pair_lcb)
            || bad_nonneg(state.last_g_pair)
            || bad_nonneg(state.last_l_unhedged)
        {
            return Err(RiskLifecycleError::StateError(format!(
                "invalid empirical edge metrics in '{}'",
                path.display()
            )));
        }

        let mut recent = state.recent_cycles;
        while recent.len() > expected_config.rolling_window_len {
            recent.pop_front();
        }

        Ok(Self {
            config: expected_config,
            bankroll_micro: state.bankroll_micro,
            peak_bankroll_micro: state.peak_bankroll_micro.max(state.bankroll_micro),
            max_drawdown_pct: state.max_drawdown_pct,
            total_observed_cycles: state.total_observed_cycles,
            last_recal_cycle: state.last_recal_cycle,
            empirical_active: state.empirical_active,
            f_eff_star,
            last_p_pair_raw: state.last_p_pair_raw,
            last_p_pair_lcb: state.last_p_pair_lcb,
            last_g_pair: state.last_g_pair,
            last_l_unhedged: state.last_l_unhedged,
            recent_cycles: recent,
        })
    }

    /// Returns canonical JSON of the current state (used for manifest start-state hashing).
    pub fn canonical_state_json(&self) -> Result<String, RiskLifecycleError> {
        let payload = KellyStateFile {
            schema_version: KELLY_STATE_SCHEMA_VERSION,
            config: self.config,
            bankroll_micro: self.bankroll_micro,
            peak_bankroll_micro: self.peak_bankroll_micro,
            max_drawdown_pct: self.max_drawdown_pct,
            total_observed_cycles: self.total_observed_cycles,
            last_recal_cycle: self.last_recal_cycle,
            empirical_active: self.empirical_active,
            f_eff_star: self.f_eff_star,
            last_p_pair_raw: self.last_p_pair_raw,
            last_p_pair_lcb: self.last_p_pair_lcb,
            last_g_pair: self.last_g_pair,
            last_l_unhedged: self.last_l_unhedged,
            recent_cycles: self.recent_cycles.clone(),
        };
        serde_json::to_string(&payload).map_err(|err| {
            RiskLifecycleError::StateError(format!("failed to serialize Kelly state: {err}"))
        })
    }

    /// Atomically persists the current Kelly state to `path`.
    pub fn save_to_path(&self, path: &Path) -> Result<(), RiskLifecycleError> {
        if let Some(parent) = path.parent()
            && !parent.as_os_str().is_empty()
        {
            std::fs::create_dir_all(parent).map_err(|err| {
                RiskLifecycleError::StateError(format!(
                    "failed to create Kelly state parent dir '{}': {err}",
                    parent.display()
                ))
            })?;
        }

        let payload = KellyStateFile {
            schema_version: KELLY_STATE_SCHEMA_VERSION,
            config: self.config,
            bankroll_micro: self.bankroll_micro,
            peak_bankroll_micro: self.peak_bankroll_micro,
            max_drawdown_pct: self.max_drawdown_pct,
            total_observed_cycles: self.total_observed_cycles,
            last_recal_cycle: self.last_recal_cycle,
            empirical_active: self.empirical_active,
            f_eff_star: self.f_eff_star,
            last_p_pair_raw: self.last_p_pair_raw,
            last_p_pair_lcb: self.last_p_pair_lcb,
            last_g_pair: self.last_g_pair,
            last_l_unhedged: self.last_l_unhedged,
            recent_cycles: self.recent_cycles.clone(),
        };

        let json = serde_json::to_string_pretty(&payload).map_err(|err| {
            RiskLifecycleError::StateError(format!("failed to serialize Kelly state: {err}"))
        })?;

        let tmp_name = format!(
            ".{}.pid-{}.tmp",
            path.file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("kelly_state"),
            std::process::id()
        );
        let tmp_path = path.with_file_name(tmp_name);
        std::fs::write(&tmp_path, json).map_err(|err| {
            RiskLifecycleError::StateError(format!(
                "failed to write temp Kelly state '{}': {err}",
                tmp_path.display()
            ))
        })?;
        if let Err(err) = std::fs::rename(&tmp_path, path) {
            let _ = std::fs::remove_file(&tmp_path);
            return Err(RiskLifecycleError::StateError(format!(
                "failed to replace Kelly state '{}': {err}",
                path.display()
            )));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bankroll_spec_parses_presets_and_custom_usd() {
        assert_eq!(
            BankrollSpec::parse("small").unwrap(),
            BankrollSpec::Preset(BankrollPreset::Small)
        );
        assert_eq!(BankrollSpec::parse("SMALL").unwrap().usd(), 100);
        assert_eq!(
            BankrollSpec::parse("medium").unwrap(),
            BankrollSpec::Preset(BankrollPreset::Medium)
        );
        assert_eq!(BankrollSpec::parse("medium").unwrap().usd(), 500);
        assert_eq!(
            BankrollSpec::parse("large").unwrap(),
            BankrollSpec::Preset(BankrollPreset::Large)
        );
        assert_eq!(BankrollSpec::parse("large").unwrap().usd(), 1_000);
        assert_eq!(
            BankrollSpec::parse("750").unwrap(),
            BankrollSpec::CustomUsd(750)
        );
        assert_eq!(
            BankrollSpec::parse("750").unwrap().micro_usdc(),
            MicroUsdc(750 * ONE_DOLLAR_MICRO)
        );

        assert!(BankrollSpec::parse("0").is_err());
        assert!(BankrollSpec::parse("-100").is_err());
        assert!(BankrollSpec::parse("abc").is_err());
        assert!(BankrollSpec::parse("1000001").is_err());
    }

    #[test]
    fn kelly_config_validation_enforces_ceilings_and_bounds() {
        let base = KellyConfig::for_bankroll(MicroUsdc(500 * ONE_DOLLAR_MICRO));
        assert!(base.validate().is_ok());

        let mut bad_c_high = base;
        bad_c_high.kelly_fraction_c = 0.51;
        assert!(bad_c_high.validate().is_err());

        let mut bad_c_zero = base;
        bad_c_zero.kelly_fraction_c = 0.0;
        assert!(bad_c_zero.validate().is_err());

        let mut bad_dd = base;
        bad_dd.dd_stepdown_pct = 0.25;
        bad_dd.dd_halt_pct = 0.25;
        assert!(bad_dd.validate().is_err());

        let mut bad_cap = base;
        bad_cap.hard_cap_micro = MicroUsdc(4 * ONE_DOLLAR_MICRO);
        assert!(bad_cap.validate().is_err());

        let mut bad_floor = base;
        bad_floor.min_f_eff = 0.0;
        assert!(bad_floor.validate().is_err());

        let mut bad_step = base;
        bad_step.f_eff_max_step = 0.0;
        assert!(bad_step.validate().is_err());

        // A floor above the warmup prior would jump past f_eff_max_step on the first recalibration.
        let mut floor_above_warmup = base;
        floor_above_warmup.warmup_f_eff = 0.10;
        floor_above_warmup.min_f_eff = 0.50;
        floor_above_warmup.f_eff_max_step = 0.01;
        assert!(floor_above_warmup.validate().is_err());
    }

    #[test]
    fn library_worked_example_pair_cycle_and_base_shares() {
        // Library §2.3: W=$1,000, p=0.80, g=0.04/0.96, l=0.08 -> f* ≈ 5.20 -> clamped 1.0
        let f_raw = pair_cycle_kelly(0.80, 0.04 / 0.96, 0.08);
        assert!((f_raw - 5.20).abs() < 0.01);

        let f_eff = f_raw.clamp(0.0, 1.0);
        let w = 1_000 * ONE_DOLLAR_MICRO;
        let c = 0.25;
        let hard_cap = 300 * ONE_DOLLAR_MICRO;
        let v_max = MicroUsdc(((c * f_eff * w as f64).floor() as u64).min(hard_cap));
        assert_eq!(v_max, MicroUsdc(250 * ONE_DOLLAR_MICRO));

        let slice = MicroUsdc(((v_max.0 as f64) * 0.20).floor() as u64);
        assert_eq!(slice, MicroUsdc(50 * ONE_DOLLAR_MICRO));

        assert_eq!(
            price_adjusted_base_shares(v_max, slice, MicroUsdc(200_000), 5),
            250
        );
        assert_eq!(
            price_adjusted_base_shares(v_max, slice, MicroUsdc(600_000), 5),
            83
        );
    }

    #[test]
    fn small_bankroll_warmup_respects_min_order_floor_and_v_max() {
        // $100 bankroll, c=0.25, warmup f_eff=0.50 -> V_max = $12.50, slice = $2.50
        let cfg = KellyConfig::for_bankroll(MicroUsdc(100 * ONE_DOLLAR_MICRO));
        let sizer = KellySizer::new(cfg).unwrap();
        let snap = sizer.snapshot();

        assert_eq!(snap.regime, KellyRegime::Warmup);
        assert_eq!(snap.v_max_micro, MicroUsdc(12_500_000));
        assert_eq!(snap.slice_notional_micro, MicroUsdc(2_500_000));

        // At $0.65: Q_max = floor(12.50 / 0.65) = 19, slice_shares = 3 -> clamped up to min 5 shares
        assert_eq!(
            price_adjusted_base_shares(
                snap.v_max_micro,
                snap.slice_notional_micro,
                MicroUsdc(650_000),
                5
            ),
            5
        );
        // At $0.20: Q_max = 62, slice_shares = floor(2.50 / 0.20) = 12
        assert_eq!(
            price_adjusted_base_shares(
                snap.v_max_micro,
                snap.slice_notional_micro,
                MicroUsdc(200_000),
                5
            ),
            12
        );
    }

    #[test]
    fn collateral_invariant_holds_across_presets() {
        for usd in [100_u64, 500, 1_000, 5_000] {
            let mut cfg = KellyConfig::for_bankroll(MicroUsdc(usd * ONE_DOLLAR_MICRO));
            cfg.kelly_fraction_c = 0.50; // maximum allowed c
            let sizer = KellySizer::new(cfg).unwrap();
            let snap = sizer.snapshot();
            assert!(snap.v_max_micro.0.saturating_mul(2) <= snap.bankroll_micro);
        }
    }

    #[test]
    fn warmup_gate_recalibration_and_zero_fill_skip() {
        let cfg = KellyConfig {
            min_sample_windows: 4,
            recalibration_interval: 2,
            rolling_window_len: 8,
            ..KellyConfig::for_bankroll(MicroUsdc(500 * ONE_DOLLAR_MICRO))
        };
        let mut sizer = KellySizer::new(cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;

        // Zero-fill windows do not advance cycle count
        let snap0 = sizer.record_window_outcome(0, 0, v_max);
        assert_eq!(snap0.cycles_observed, 0);
        assert_eq!(snap0.regime, KellyRegime::Warmup);

        // 3 active winning windows -> still in Warmup (N < 4)
        for _ in 0..3 {
            let s = sizer.record_window_outcome(5_000_000, 2, v_max);
            assert_eq!(s.regime, KellyRegime::Warmup);
            assert!(!s.empirical_active);
        }

        // 4th active window triggers empirical activation
        let s4 = sizer.record_window_outcome(5_000_000, 2, v_max);
        assert_eq!(s4.cycles_observed, 4);
        assert!(s4.empirical_active);
        assert_eq!(s4.regime, KellyRegime::Active);
        assert!(s4.p_pair_lcb.unwrap() < 1.0);
        assert!(s4.f_eff > 0.0);

        // 5th active window does not recalibrate yet (interval = 2)
        let prev_p_raw = s4.p_pair_raw;
        let s5 = sizer.record_window_outcome(-500_000, 1, v_max);
        assert_eq!(s5.p_pair_raw, prev_p_raw);

        // 6th active window triggers recalibration
        let s6 = sizer.record_window_outcome(-500_000, 1, v_max);
        assert!(s6.p_pair_raw.unwrap() < 1.0);
    }

    #[test]
    fn zero_edge_sizes_at_probe_instead_of_halting_forever() {
        let cfg = KellyConfig {
            min_sample_windows: 4,
            recalibration_interval: 2,
            rolling_window_len: 4,
            ..KellyConfig::for_bankroll(MicroUsdc(500 * ONE_DOLLAR_MICRO))
        };
        let mut sizer = KellySizer::new(cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;

        // All losing windows -> target edge is zero, but the sizer must keep a probe size.
        // Losses are small so that only the zero-edge path, not the drawdown halt, is under test.
        let loss = -100_000;
        for _ in 0..3 {
            let s = sizer.record_window_outcome(loss, 1, v_max);
            assert!(!s.halted);
        }
        let s4 = sizer.record_window_outcome(loss, 1, v_max);
        assert!(s4.empirical_active);
        assert!(!s4.halted);
        assert_eq!(s4.regime, KellyRegime::Active);
        assert!(s4.f_eff >= cfg.min_f_eff);
        assert!(s4.v_max_micro.0 > 0);

        // 150 more losing windows: still open, and the fraction never falls under the probe floor.
        for _ in 0..150 {
            let s = sizer.record_window_outcome(loss, 1, v_max);
            assert!(!s.halted);
            assert!(s.f_eff >= cfg.min_f_eff);
            assert!(s.v_max_micro.0 > 0);
        }
    }

    #[test]
    fn f_eff_moves_in_bounded_steps_and_never_hits_zero_or_one() {
        // Large bankroll: V_max sits on the $300 hard cap, so the test cycles do not move drawdown.
        let cfg = KellyConfig {
            min_sample_windows: 4,
            recalibration_interval: 1,
            rolling_window_len: 200,
            ..KellyConfig::for_bankroll(MicroUsdc(1_000_000 * ONE_DOLLAR_MICRO))
        };
        let mut sizer = KellySizer::new(cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;
        let win = (v_max.0 / 5) as i64; // +20% of V_max -> pair-cycle Kelly saturates at 1.0

        let mut prev = sizer.snapshot().f_eff;
        let check = |s: &KellySizingSnapshot, prev: f64| {
            assert!((s.f_eff - prev).abs() <= cfg.f_eff_max_step + 1e-12);
            assert!(s.f_eff >= cfg.min_f_eff);
            assert!(s.f_eff < 1.0);
            assert!(!s.halted);
        };

        for _ in 0..20 {
            let s = sizer.record_window_outcome(win, 1, v_max);
            check(&s, prev);
            prev = s.f_eff;
        }
        assert!(prev > 0.5);

        // Losing windows four times as large as wins -> the target edge turns negative.
        for _ in 0..40 {
            let s = sizer.record_window_outcome(-4 * win, 1, v_max);
            check(&s, prev);
            prev = s.f_eff;
        }
        assert!(prev < cfg.min_f_eff + 1e-9 || prev < 0.5);
    }

    #[test]
    fn flat_windows_do_not_lower_the_measured_win_rate() {
        let cfg = KellyConfig {
            min_sample_windows: 4,
            recalibration_interval: 1,
            rolling_window_len: 20,
            ..KellyConfig::for_bankroll(MicroUsdc(1_000 * ONE_DOLLAR_MICRO))
        };
        let mut sizer = KellySizer::new(cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;
        let win = (v_max.0 / 5) as i64;

        sizer.record_window_outcome(win, 1, v_max);
        sizer.record_window_outcome(win, 1, v_max);
        sizer.record_window_outcome(-win, 1, v_max);
        sizer.record_window_outcome(-win, 1, v_max);
        let s4 = sizer.record_window_outcome(0, 1, v_max);
        let s5 = sizer.record_window_outcome(0, 1, v_max);

        assert_eq!(s5.cycles_observed, 6);
        // 2 wins / 4 decided windows; the 2 flat windows must not pull this down to 2/6.
        assert!((s5.p_pair_raw.unwrap() - 0.5).abs() < 1e-12);
        assert!((s4.p_pair_raw.unwrap() - 0.5).abs() < 1e-12);
    }

    #[test]
    fn legacy_frozen_state_is_healed_on_load() {
        let dir = std::env::temp_dir().join(format!("poly_as_kelly_heal_{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let state_path = dir.join("kelly_state_frozen.json");
        let _ = std::fs::remove_file(&state_path);

        let cfg = KellyConfig::for_bankroll(MicroUsdc(500 * ONE_DOLLAR_MICRO));
        let mut sizer = KellySizer::new(cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;
        for _ in 0..2 {
            sizer.record_window_outcome(1_000_000, 1, v_max);
        }
        sizer.save_to_path(&state_path).unwrap();

        // Simulate a state file frozen by the old zero-edge halt.
        let mut raw: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&state_path).unwrap()).unwrap();
        raw["empirical_active"] = serde_json::json!(true);
        raw["f_eff_star"] = serde_json::json!(0.0);
        std::fs::write(&state_path, raw.to_string()).unwrap();

        let healed = KellySizer::load_or_init(&state_path, cfg).unwrap();
        let snap = healed.snapshot();
        assert_eq!(snap.f_eff, cfg.min_f_eff);
        assert!(!snap.halted);
        assert!(snap.v_max_micro.0 > 0);

        let _ = std::fs::remove_file(&state_path);
        let _ = std::fs::remove_dir(&dir);
    }

    #[test]
    fn probe_floor_quotes_at_least_min_shares_on_1000_bankroll() {
        // The healed probe must be able to place an order, not just report v_max > 0.
        // $1,000 bankroll, c=0.25, f_eff*=0.05 -> V_max = $12.50, slice = $2.50.
        let dir = std::env::temp_dir().join(format!("poly_as_kelly_probe_{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let state_path = dir.join("kelly_state_probe.json");
        let _ = std::fs::remove_file(&state_path);

        let cfg = KellyConfig::for_bankroll(MicroUsdc(1_000 * ONE_DOLLAR_MICRO));
        let sizer = KellySizer::new(cfg).unwrap();
        sizer.save_to_path(&state_path).unwrap();

        // Simulate a state file frozen by the old zero-edge halt.
        let mut raw: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&state_path).unwrap()).unwrap();
        raw["empirical_active"] = serde_json::json!(true);
        raw["f_eff_star"] = serde_json::json!(0.0);
        std::fs::write(&state_path, raw.to_string()).unwrap();

        let healed = KellySizer::load_or_init(&state_path, cfg).unwrap();
        let snap = healed.snapshot();
        assert_eq!(snap.f_eff, cfg.min_f_eff);
        assert_eq!(snap.v_max_micro, MicroUsdc(12_500_000));
        assert_eq!(snap.slice_notional_micro, MicroUsdc(2_500_000));
        assert!(!snap.halted);

        // At $0.49: Q_max = floor($12.50 / $0.49) = 25 shares, slice = 5 shares.
        assert_eq!(
            price_adjusted_base_shares(
                snap.v_max_micro,
                snap.slice_notional_micro,
                MicroUsdc(490_000),
                5
            ),
            5
        );
        // At $0.70 the slice buys 3 shares, so the minimum-order floor must raise it to 5.
        assert_eq!(
            price_adjusted_base_shares(
                snap.v_max_micro,
                snap.slice_notional_micro,
                MicroUsdc(700_000),
                5
            ),
            5
        );

        let _ = std::fs::remove_file(&state_path);
        let _ = std::fs::remove_dir(&dir);
    }

    #[test]
    fn drawdown_circuit_breakers_step_down_and_halt() {
        let cfg = KellyConfig::for_bankroll(MicroUsdc(1_000 * ONE_DOLLAR_MICRO));
        let mut sizer = KellySizer::new(cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;

        // Lose 16% ($160) -> SteppedDown (c halved from 0.25 to 0.125)
        let s_step = sizer.record_window_outcome(-160 * ONE_DOLLAR_MICRO as i64, 1, v_max);
        assert_eq!(s_step.regime, KellyRegime::SteppedDown);
        assert!(!s_step.halted);
        assert!((s_step.effective_c - 0.125).abs() < 1e-12);

        // Lose another 10% ($100, total 26% >= 25%) -> HaltedDrawdown
        let s_halt = sizer.record_window_outcome(-100 * ONE_DOLLAR_MICRO as i64, 1, v_max);
        assert_eq!(s_halt.regime, KellyRegime::HaltedDrawdown);
        assert!(s_halt.halted);
        assert_eq!(s_halt.v_max_micro, MicroUsdc::ZERO);
    }

    #[test]
    fn state_file_round_trip_and_config_mismatch_rejected() {
        let dir = std::env::temp_dir().join(format!("poly_as_kelly_test_{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let state_path = dir.join("kelly_state.json");
        let _ = std::fs::remove_file(&state_path);

        let cfg = KellyConfig::for_bankroll(MicroUsdc(500 * ONE_DOLLAR_MICRO));
        let mut sizer = KellySizer::load_or_init(&state_path, cfg).unwrap();
        let v_max = sizer.snapshot().v_max_micro;
        sizer.record_window_outcome(15_000_000, 3, v_max);
        sizer.save_to_path(&state_path).unwrap();

        let reloaded = KellySizer::load_or_init(&state_path, cfg).unwrap();
        assert_eq!(reloaded.bankroll_micro(), 515 * ONE_DOLLAR_MICRO);
        assert_eq!(reloaded.snapshot().cycles_observed, 1);

        let mismatched = KellyConfig::for_bankroll(MicroUsdc(1_000 * ONE_DOLLAR_MICRO));
        assert!(KellySizer::load_or_init(&state_path, mismatched).is_err());

        // Overwrite existing state atomically and verify updated bankroll persists.
        sizer.record_window_outcome(5_000_000, 1, v_max);
        sizer.save_to_path(&state_path).unwrap();
        let reloaded_twice = KellySizer::load_or_init(&state_path, cfg).unwrap();
        assert_eq!(reloaded_twice.bankroll_micro(), 520 * ONE_DOLLAR_MICRO);

        // Reject out-of-range last_recal_cycle > total_observed_cycles in persisted JSON.
        let mut raw_val: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&state_path).unwrap()).unwrap();
        raw_val["last_recal_cycle"] = serde_json::json!(999);
        std::fs::write(&state_path, raw_val.to_string()).unwrap();
        assert!(KellySizer::load_or_init(&state_path, cfg).is_err());

        // Reject excessive rolling_window_len in validate().
        let mut huge_cfg = cfg;
        huge_cfg.rolling_window_len = MAX_ROLLING_WINDOW_LEN + 1;
        assert!(huge_cfg.validate().is_err());

        // Verify serde_json float_roundtrip preserves arbitrary valid f64 fractions across save/load.
        let tricky_path = dir.join("kelly_float_roundtrip.json");
        let mut tricky_cfg = KellyConfig::for_bankroll(MicroUsdc(500 * ONE_DOLLAR_MICRO));
        tricky_cfg.kelly_fraction_c = 0.09007199254740997;
        let tricky_sizer = KellySizer::new(tricky_cfg).unwrap();
        tricky_sizer.save_to_path(&tricky_path).unwrap();
        let reloaded_tricky = KellySizer::load_or_init(&tricky_path, tricky_cfg).unwrap();
        assert_eq!(
            reloaded_tricky.config().kelly_fraction_c.to_bits(),
            tricky_cfg.kelly_fraction_c.to_bits()
        );
        let _ = std::fs::remove_file(&tricky_path);

        let _ = std::fs::remove_file(&state_path);
        let _ = std::fs::remove_dir(&dir);
    }
}
