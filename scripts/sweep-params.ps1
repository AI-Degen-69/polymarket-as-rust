<#
.SYNOPSIS
    Offline parameter sweep runner over recorded Polymarket feed captures.
.DESCRIPTION
    Builds the release `poly-as` binary once (unless -SkipBuild is passed),
    replays one or more recorded JSONL captures across a grid of Avellaneda-Stoikov
    math parameters using `poly-as lifecycle --source replay`, and prints a ranked
    comparison table sorted descending by NetPnL.
    Primary host is Windows 11 PowerShell (pwsh); the script also resolves the
    correct executable name on Linux/macOS and respects CARGO_TARGET_DIR.
.EXAMPLE
    pwsh -File scripts/sweep-params.ps1
.EXAMPLE
    pwsh -File scripts/sweep-params.ps1 -InputPath data/pristine/2026-12-01_btc-updown-5m-1796087100_1w.jsonl -Gammas 0.02,0.08,0.15 -VarianceSpreads false
.EXAMPLE
    pwsh -File scripts/sweep-params.ps1 -AllCaptures -Gammas 0.25 -VarianceSpreads true -MinSpreadTicks 2 -MaxCombinedBidMicro 980000
.EXAMPLE
    pwsh -File scripts/sweep-params.ps1 -Quick
.NOTES
    Each single-capture invocation writes its outputs to a unique UTC-timestamped folder under
    logs/sweeps/<DD-MM_HH-MM-SSZ>_<N>runs_<capture-stem>/.
    Multi-capture invocations write to logs/sweeps/<DD-MM_HH-MM-SSZ>_<N>runs_<M>caps-<W>w/
    with per-capture outputs under <sweepDir>/<capture-stem>/<combo-stem>.{jsonl,log}.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string[]]$InputPath = @(),

    [string]$InputList = "",

    [switch]$Latest,

    [switch]$AllCaptures,

    [switch]$Quick,


    [int]$MinWindows = 1,

    [int]$SampleWindows = 0,

    [int]$SampleSeed = 42,

    [ValidateSet("stratified", "uniform")]
    [string]$SampleMode = "stratified",

    [string]$SampleSplit = "primary",

    [switch]$DeferOrderGates,

    # shortcut: accepted and ignored - Drag/Tail is report-only always. Drop the flag once
    # run-stage4.ps1 stops passing it.
    [switch]$G5ReportOnly,

    [string[]]$Gammas = @(),

    [string[]]$VarianceSpreads = @(),

    [string[]]$MinSpreadTicks = @(),

    [string[]]$MaxCrossTickLossMicros = @(),

    [string[]]$MaxEntryProbs = @(),

    [string[]]$MaxEntryPrices = @(),

    [string[]]$LeadLagThresholds = @(),

    [string[]]$LeadLagWindows = @(),

    [string[]]$LeadLagCooldowns = @(),

    [string[]]$LeadLagDirectionals = @(),

    [string[]]$HedgeSkewMults = @(),

    [string[]]$CapTier1Hedges = @(),

    [string[]]$Tier1HedgeTriggers = @(),

    [string[]]$EntryOpenDelays = @(),

    [string[]]$EntryCutoffs = @(),

    [string[]]$FeeSpreadFloors = @(),

    [string[]]$HysteresisTickBuffers = @(),

    [string[]]$ToxicEntrySpreads = @(),

    [string[]]$ToxicEntryUsdFlows = @(),

    [string[]]$ToxicEntryFlowWindows = @(),

    [string[]]$AdmitCancelOrders = @(),

    [string[]]$ToxicEntryFlatTols = @(),

    [string[]]$Leg1MaxNotionals = @(),

    [string[]]$Leg2ProfitCrossEdges = @(),

    [string[]]$Leg2ProfitCrossModes = @(),

    [string[]]$Leg2ProfitCrossMaxTaus = @(),

    [Nullable[uint64]]$MaxCombinedBidMicro = $null,

    [ValidateSet("", "conservative", "optimistic")]
    [string]$QueueDecay = "",

    [Nullable[uint64]]$VMax = $null,

    [Nullable[uint64]]$BaseSize = $null,

    [string[]]$Bankrolls = @(),

    [string[]]$KellyFractions = @(),

    [Nullable[uint64]]$KellyHardCap = $null,

    [Nullable[double]]$KellySliceAlpha = $null,

    [Nullable[int]]$LatencyMs = $null,

    [int]$Workers = 1,

    [string]$OutputDir = "",

    [string]$ResumeDir = "",

    [switch]$SkipBuild,

    [string]$BinPath = "",

    [string]$LedgerPath = "",

    [switch]$NoLedger
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Ensure UTF-8 console rendering for box-drawing characters and status icons
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {
    # Ignore if stdout is redirected in a non-interactive host
}

# ---------------------------------------------------------------------------
# Opening balance for the drawdown equity curve when a config defines none (flat
# configs have no bankroll). Real drawdown starts at the funded account, default
# $250 (owner decision 2026-12-14). Defined here so extracted helper blocks see it.
$script:DefaultOpeningBalanceUsd = 250.0

# Phase 1: Width-Safe ANSI Styling, Bottom-Right Status HUD & Formatting Helpers
# ---------------------------------------------------------------------------
$UseAnsi = ($null -eq $env:NO_COLOR) -and -not [Console]::IsOutputRedirected
$Esc = [char]27
$AnsiReset      = "$Esc[0m"
$AnsiBoldCyan   = "$Esc[1;36m"
$AnsiCyan       = "$Esc[36m"
$AnsiBoldYellow = "$Esc[1;33m"
$AnsiYellow     = "$Esc[33m"
$AnsiBoldGreen  = "$Esc[1;32m"
$AnsiGreen      = "$Esc[32m"
$AnsiBoldRed    = "$Esc[1;31m"
$AnsiRed        = "$Esc[31m"
$AnsiGray       = "$Esc[90m"
$AnsiBoldWhite  = "$Esc[1;37m"
$AnsiHudBg      = "$Esc[48;5;236;97m"

$script:ActiveHudText = ""
$script:HudVisible = $false

function Get-TerminalDimensions {
    try {
        $w = [Console]::WindowWidth
        $h = [Console]::WindowHeight
        if ($w -gt 20 -and $h -gt 3) {
            return @{ Width = $w; Height = $h }
        }
    } catch {}
    return $null
}

function Draw-BottomRightHud {
    param([string]$StatusText)
    if (-not $UseAnsi -or [string]::IsNullOrEmpty($StatusText)) { return }
    $dims = Get-TerminalDimensions
    if ($null -eq $dims) { return }

    $w = $dims.Width
    $h = $dims.Height
    $padded = " $StatusText "
    if ($padded.Length -gt $w) {
        $padded = $padded.Substring($padded.Length - $w)
    }

    # Read current cursor position from .NET Console (avoids DECSC/DECRC & DECSTBM overwriting lines)
    $origLeft = [Console]::CursorLeft
    $origTop  = [Console]::CursorTop

    # If cursor is currently on the bottom row, scroll output up by 1 line so the badge never covers printed text
    if ($origTop -ge ($h - 1)) {
        [Console]::Write("`n")
        $origTop = [Math]::Max(0, [Console]::CursorTop - 1)
    }

    $row = $h
    $col = [Math]::Max(1, $w - $padded.Length + 1)
    [Console]::Write("${Esc}[${row};1H${Esc}[2K${Esc}[${row};${col}H${AnsiHudBg}${padded}${AnsiReset}")
    [Console]::SetCursorPosition([Math]::Min($w - 1, [Math]::Max(0, $origLeft)), [Math]::Min($h - 1, [Math]::Max(0, $origTop)))
    try { [Console]::Out.Flush() } catch {}
    $script:HudVisible = $true
}

function Update-BottomRightHud {
    param(
        [int]$ConfigIdx,
        [int]$ConfigTotal,
        [int]$FileIdx,
        [int]$FileTotal
    )
    if (-not $UseAnsi) { return }
    $script:ActiveHudText = "Config #$ConfigIdx/$ConfigTotal  |  File #$FileIdx/$FileTotal"
    Draw-BottomRightHud -StatusText $script:ActiveHudText
}

function Clear-BottomRightHud {
    if (-not $UseAnsi) { return }
    if ($script:HudVisible) {
        $dims = Get-TerminalDimensions
        if ($null -ne $dims) {
            $w = $dims.Width
            $h = $dims.Height
            $origLeft = [Console]::CursorLeft
            $origTop  = [Console]::CursorTop
            [Console]::Write("${Esc}[${h};1H${Esc}[2K")
            [Console]::SetCursorPosition([Math]::Min($w - 1, [Math]::Max(0, $origLeft)), [Math]::Min($h - 1, [Math]::Max(0, $origTop)))
            try { [Console]::Out.Flush() } catch {}
        }
        $script:HudVisible = $false
    }
    $script:ActiveHudText = ""
}

function Write-HostHud {
    param([string]$Message = "")
    if ($script:HudVisible) {
        $dims = Get-TerminalDimensions
        if ($null -ne $dims) {
            $w = $dims.Width
            $h = $dims.Height
            $origLeft = [Console]::CursorLeft
            $origTop  = [Console]::CursorTop
            [Console]::Write("${Esc}[${h};1H${Esc}[2K")
            [Console]::SetCursorPosition([Math]::Min($w - 1, [Math]::Max(0, $origLeft)), [Math]::Min($h - 1, [Math]::Max(0, $origTop)))
        }
        $script:HudVisible = $false
    }
    Write-Host $Message
    if (-not [string]::IsNullOrEmpty($script:ActiveHudText)) {
        Draw-BottomRightHud -StatusText $script:ActiveHudText
    }
}

function Format-ColorText {
    param(
        [string]$Text,
        [string]$Code
    )
    if (-not $UseAnsi -or [string]::IsNullOrEmpty($Code)) {
        return $Text
    }
    return "${Code}${Text}${AnsiReset}"
}

function Get-OptionalPayloadDouble {
    param(
        [PSCustomObject]$Payload,
        [string[]]$CandidateKeys,
        [double]$Scale = 1e6,
        [double]$DefaultValue = [double]::NaN
    )
    if ($null -eq $Payload) { return $DefaultValue }
    $props = $Payload.PSObject.Properties
    foreach ($key in $CandidateKeys) {
        $match = $props[$key]
        if ($null -ne $match -and $null -ne $match.Value) {
            return ([double]$match.Value / $Scale)
        }
    }
    return $DefaultValue
}

function Format-QuantityCell {
    param(
        [double]$Value,
        [int]$Width = 7,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    if ([Math]::Abs($Value - [Math]::Round($Value)) -lt 1e-6) {
        return ([Math]::Round($Value).ToString("0", $Culture)).PadLeft($Width)
    }
    return ($Value.ToString("0.00", $Culture)).PadLeft($Width)
}

function Format-SignedPnlCell {
    param(
        [double]$Value,
        [int]$Width = 9,
        [bool]$Bold = $false,
        [int]$Decimals = 4,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $fmt = "+0." + ("0" * $Decimals) + ";-0." + ("0" * $Decimals) + ";+0." + ("0" * $Decimals)
    $raw = $Value.ToString($fmt, $Culture).PadLeft($Width)
    if ($Value -gt 1e-9) {
        $code = if ($Bold) { $AnsiBoldGreen } else { $AnsiGreen }
        return (Format-ColorText -Text $raw -Code $code)
    } elseif ($Value -lt -1e-9) {
        $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
        return (Format-ColorText -Text $raw -Code $code)
    } else {
        return (Format-ColorText -Text $raw -Code $AnsiGray)
    }
}

function Format-SignedPnlWithPctCell {
    param(
        [double]$Value,
        [double]$Pct,
        [int]$Width = 18,
        [bool]$Bold = $false,
        [bool]$IncludeDollar = $true,
        [int]$Decimals = 4,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $sign = if ($Value -gt 1e-9) { "+" } elseif ($Value -lt -1e-9) { "-" } else { "+" }
    $absVal = [Math]::Abs($Value)
    $fmtStr = "0." + ("0" * $Decimals)
    $valStr = if ($IncludeDollar) {
        "{0}`${1}" -f $sign, $absVal.ToString($fmtStr, $Culture)
    } else {
        "{0}{1}" -f $sign, $absVal.ToString($fmtStr, $Culture)
    }
    $pctStr = if ([double]::IsNaN($Pct) -or [double]::IsInfinity($Pct)) {
        "n/a"
    } else {
        $Pct.ToString("+0.00%;-0.00%;+0.00%", $Culture)
    }
    $raw = ("{0} ({1})" -f $valStr, $pctStr).PadLeft($Width)
    if ($Value -gt 1e-9) {
        $code = if ($Bold) { $AnsiBoldGreen } else { $AnsiGreen }
        return (Format-ColorText -Text $raw -Code $code)
    } elseif ($Value -lt -1e-9) {
        $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
        return (Format-ColorText -Text $raw -Code $code)
    } else {
        return (Format-ColorText -Text $raw -Code $AnsiGray)
    }
}

function Format-SignedMarkoutCell {
    param(
        [double]$Value,
        [int]$Width = 6,
        [bool]$Bold = $false,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $raw = $Value.ToString("+0.0;-0.0;+0.0", $Culture).PadLeft($Width)
    if ($Value -gt 1e-6) {
        $code = if ($Bold) { $AnsiBoldGreen } else { $AnsiGreen }
        return (Format-ColorText -Text $raw -Code $code)
    } elseif ($Value -lt -1e-6) {
        $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
        return (Format-ColorText -Text $raw -Code $code)
    } else {
        return (Format-ColorText -Text $raw -Code $AnsiGray)
    }
}

function Format-SignedPctCell {
    param(
        [double]$Ratio,
        [int]$Width = 8,
        [bool]$Bold = $false,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    if ([double]::IsNaN($Ratio) -or [double]::IsInfinity($Ratio)) {
        return (Format-ColorText -Text ('n/a'.PadLeft($Width)) -Code $AnsiGray)
    }
    $raw = $Ratio.ToString('+0.00%;-0.00%;+0.00%', $Culture).PadLeft($Width)
    if ($Ratio -gt 1e-9) {
        $code = if ($Bold) { $AnsiBoldGreen } else { $AnsiGreen }
        return (Format-ColorText -Text $raw -Code $code)
    } elseif ($Ratio -lt -1e-9) {
        $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
        return (Format-ColorText -Text $raw -Code $code)
    } else {
        return (Format-ColorText -Text $raw -Code $AnsiGray)
    }
}

function Get-TradingRoiRatio {
    param(
        [double]$Deployed,
        [double]$Returned,
        [double]$FeesPaid
    )
    # Single definition of trading ROI: (Returned - Deployed - Fees) / Deployed.
    # Rebates are a separate income source and are intentionally excluded.
    # Returns NaN when nothing was deployed (avoids divide-by-zero).
    if ($Deployed -gt 1e-6) {
        return (($Returned - $Deployed - $FeesPaid) / $Deployed)
    }
    return [double]::NaN
}

function Format-RebateCell {
    param(
        [double]$Value,
        [int]$Width = 8,
        [bool]$Bold = $false,
        [bool]$IncludeDollar = $false,
        [int]$Decimals = 2,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $fmtStr = "0." + ("0" * $Decimals)
    $raw = if ($IncludeDollar) {
        $sign = if ($Value -ge 0.0) { "+" } else { "-" }
        ("{0}`${1}" -f $sign, [Math]::Abs($Value).ToString($fmtStr, $Culture)).PadLeft($Width)
    } else {
        $Value.ToString($fmtStr, $Culture).PadLeft($Width)
    }
    if ($Value -gt 1e-9) {
        $code = if ($Bold) { $AnsiBoldCyan } else { $AnsiCyan }
        return (Format-ColorText -Text $raw -Code $code)
    } elseif ($Value -lt -1e-9) {
        $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
        return (Format-ColorText -Text $raw -Code $code)
    } else {
        return (Format-ColorText -Text $raw -Code $AnsiGray)
    }
}

function Format-FeeCell {
    param(
        [double]$FeePaidPositive,
        [int]$Width = 8,
        [bool]$Bold = $false,
        [bool]$IncludeDollar = $true,
        [int]$Decimals = 4,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $absFee = [Math]::Abs($FeePaidPositive)
    $fmtStr = "0." + ("0" * $Decimals)
    $numStr = $absFee.ToString($fmtStr, $Culture)
    $raw = if ($IncludeDollar) {
        ("-`$" + $numStr).PadLeft($Width)
    } else {
        ("-" + $numStr).PadLeft($Width)
    }
    if ($absFee -le 1e-9) {
        return (Format-ColorText -Text $raw -Code $AnsiGray)
    }
    $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
    return (Format-ColorText -Text $raw -Code $code)
}

function Format-WinRateCell {
    param(
        [double]$Pct,
        [int]$Width = 5,
        [bool]$Bold = $false,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    if ([double]::IsNaN($Pct)) { return (Format-ColorText -Text ('n/a'.PadLeft($Width)) -Code $AnsiGray) }
    $raw = ("{0:F0}%" -f $Pct).PadLeft($Width)
    if ($Pct -ge 70.0) {
        $code = if ($Bold) { $AnsiBoldGreen } else { $AnsiGreen }
        return (Format-ColorText -Text $raw -Code $code)
    } elseif ($Pct -ge 40.0) {
        $code = if ($Bold) { $AnsiBoldYellow } else { $AnsiYellow }
        return (Format-ColorText -Text $raw -Code $code)
    } else {
        $code = if ($Bold) { $AnsiBoldRed } else { $AnsiRed }
        return (Format-ColorText -Text $raw -Code $code)
    }
}

function Format-DollarParam {
    param(
        [string]$RawVal,
        [double]$Scale = 1.0,
        [int]$MinDecimals = 2,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    if ($RawVal.Equals("off", [System.StringComparison]::OrdinalIgnoreCase)) {
        return "off"
    }
    $val = [double]::Parse($RawVal, $Culture) / $Scale
    if ($val -eq 0.0) {
        return "off"
    }
    $fmt = "0." + ("0" * $MinDecimals) + ("#" * [Math]::Max(0, 4 - $MinDecimals))
    return ("`${0}" -f $val.ToString($fmt, $Culture))
}

function Format-GateCell {
    param([string]$RawText, [bool]$Pass, [bool]$IsNA, [int]$Width = 10, [bool]$IsDeferred = $false)
    if ($IsDeferred) { return (Format-ColorText -Text ('deferred'.PadLeft($Width)) -Code $AnsiYellow) }
    if ($IsNA) { return (Format-ColorText -Text ('n/a'.PadLeft($Width)) -Code $AnsiGray) }
    $code = if ($Pass) { $AnsiGreen } else { $AnsiBoldRed }
    return (Format-ColorText -Text $RawText.PadLeft($Width) -Code $code)
}

function Format-GateMoneyText {
    param([double]$Value, [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture)
    $sign = if ($Value -lt -1e-9) { "-" } else { "+" }
    return ("{0}`${1}" -f $sign, [Math]::Abs($Value).ToString("0.00", $Culture))
}

function Format-VerdictCell {
    param([string]$Verdict, [int]$Width = 12)
    $raw = $Verdict.PadLeft($Width)
    $code = switch -Wildcard ($Verdict) { "APPROVED" { $AnsiBoldGreen; break } "SCREEN*" { $AnsiBoldCyan; break } "HOLD*" { $AnsiBoldYellow; break } "FAIL*" { $AnsiBoldRed; break } "UNDER*" { $AnsiBoldYellow; break } "NEEDS-*" { $AnsiBoldYellow; break } default { $AnsiGray } }
    return (Format-ColorText -Text $raw -Code $code)
}

function Invoke-DeterministicShuffle {
    param(
        [object[]]$Items,
        [int]$Seed
    )
    $arr = @($Items)
    if ($arr.Count -le 1) { return ,$arr }
    # Pure 32-bit Xorshift32 (no 64-bit multiplication that PowerShell promotes to double).
    [uint32]$state = ([uint32]([int64]$Seed -band 0xFFFFFFFFL)) -bxor 0x9E3779B9u
    if ($state -eq 0u) { $state = 0x6D2B79F5u }
    for ($i = $arr.Count - 1; $i -gt 0; $i--) {
        $state = $state -bxor ($state -shl 13)
        $state = $state -bxor ($state -shr 17)
        $state = $state -bxor ($state -shl 5)
        $j = [int]($state % [uint32]($i + 1))
        $tmp = $arr[$i]
        $arr[$i] = $arr[$j]
        $arr[$j] = $tmp
    }
    return $arr
}

function Select-SampledCaptures {
    param(
        [object[]]$Files,
        [int]$SampleWindows,
        [int]$Seed,
        [string]$Mode = "stratified",
        [string]$Split = "primary"
    )
    if ($Split -eq "holdback") {
        throw "SampleSplit 'holdback' was removed after PR #200: -AllCaptures loads all pristine windows and overlaps Stage 1. Use -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt for zero-overlap Stage 2 holdback."
    }
    if ($Split -ne "primary") {
        throw "Invalid SampleSplit '$Split' (only 'primary' is supported; use -InputList for holdback)."
    }
    $ordered = @($Files | Sort-Object -Property Name, LastWriteTimeUtc)
    $total = $ordered.Count
    if ($SampleWindows -le 0 -or $SampleWindows -ge $total) {
        return $ordered
    }

    $primaryList = [System.Collections.Generic.List[object]]::new()

    if ($Mode -eq "uniform") {
        $shuffled = Invoke-DeterministicShuffle -Items $ordered -Seed $Seed
        for ($i = 0; $i -lt $SampleWindows; $i++) {
            $primaryList.Add($shuffled[$i])
        }
    } else {
        $buckets = @{}
        foreach ($f in $ordered) {
            $name = [string]$f.Name
            $dKey = if ($name -match '^(\d{4}-\d{2}-\d{2})_') { $Matches[1] } else { "unknown" }
            if (-not $buckets.ContainsKey($dKey)) {
                $buckets[$dKey] = [System.Collections.Generic.List[object]]::new()
            }
            $buckets[$dKey].Add($f)
        }
        $dateKeys = @($buckets.Keys | Sort-Object)
        $allocs = @{}
        $fracs = [System.Collections.Generic.List[PSCustomObject]]::new()
        $allocatedSum = 0
        foreach ($dk in $dateKeys) {
            $cnt = $buckets[$dk].Count
            $exact = ($cnt * $SampleWindows) / [double]$total
            $fl = [int][Math]::Floor($exact)
            $allocs[$dk] = $fl
            $allocatedSum += $fl
            $fracs.Add([PSCustomObject]@{ Key = $dk; Rem = ($exact - $fl); Cap = $cnt })
        }
        $rem = $SampleWindows - $allocatedSum
        if ($rem -gt 0) {
            $rankedRem = @($fracs | Sort-Object -Property @{ Expression = { $_.Rem }; Descending = $true }, @{ Expression = { $_.Key }; Descending = $false })
            foreach ($item in $rankedRem) {
                if ($rem -le 0) { break }
                if ($allocs[$item.Key] -lt $item.Cap) {
                    $allocs[$item.Key]++
                    $rem--
                }
            }
        }
        for ($di = 0; $di -lt $dateKeys.Count; $di++) {
            $dk = $dateKeys[$di]
            $k = [int]$allocs[$dk]
            $bucketSeed = [int](([int64]$Seed + (($di + 1) * 1000003L)) -band 0x7FFFFFFFL)
            $shuffledBucket = Invoke-DeterministicShuffle -Items $buckets[$dk].ToArray() -Seed $bucketSeed
            for ($bi = 0; $bi -lt $k; $bi++) {
                $primaryList.Add($shuffledBucket[$bi])
            }
        }
    }

    # Always re-sort selected captures chronologically by filename before replay.
    $sortedChosen = @($primaryList.ToArray() | Sort-Object -Property Name, LastWriteTimeUtc)
    return $sortedChosen
}

function Resolve-InputListCaptures {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ListPath,
        [Parameter(Mandatory = $true)]
        [string]$PristineDir,
        [string]$OrigPwd = (Get-Location).Path,
        [string]$RepoRoot = ""
    )
    $listCandidates = [System.Collections.Generic.List[string]]::new()
    if ([System.IO.Path]::IsPathRooted($ListPath)) {
        $listCandidates.Add($ListPath)
    } else {
        if (-not [string]::IsNullOrWhiteSpace($OrigPwd)) { $listCandidates.Add((Join-Path $OrigPwd $ListPath)) }
        if (-not [string]::IsNullOrWhiteSpace($RepoRoot)) { $listCandidates.Add((Join-Path $RepoRoot $ListPath)) }
        $listCandidates.Add($ListPath)
    }
    $resolvedList = $null
    foreach ($lc in $listCandidates) {
        if (Test-Path -LiteralPath $lc -PathType Leaf) {
            $resolvedList = (Resolve-Path -LiteralPath $lc).Path
            break
        }
    }
    if ($null -eq $resolvedList) {
        throw "Input list file not found: $ListPath"
    }

    $items = [System.Collections.Generic.List[object]]::new()
    $seenListStems = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($rawLine in (Get-Content -LiteralPath $resolvedList)) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) { continue }

        $resolvedFile = $null
        if ($line -match '^(\d{4}-\d{2}-\d{2})\s+(\S+)(?:\s+.*)?$') {
            $d = $Matches[1]
            $slug = $Matches[2]
            $fileName = if ($slug.EndsWith(".jsonl", [System.StringComparison]::OrdinalIgnoreCase)) { $slug } else { "${d}_${slug}_1w.jsonl" }
            $cand = Join-Path $PristineDir $fileName
            if (-not (Test-Path -LiteralPath $cand -PathType Leaf)) {
                throw "Input list entry not found: $cand (from line '$line' in $resolvedList)"
            }
            $resolvedFile = Get-Item -LiteralPath $cand
        } else {
            $fileCandidates = [System.Collections.Generic.List[string]]::new()
            if ([System.IO.Path]::IsPathRooted($line)) {
                $fileCandidates.Add($line)
            } else {
                if (-not [string]::IsNullOrWhiteSpace($OrigPwd)) { $fileCandidates.Add((Join-Path $OrigPwd $line)) }
                if (-not [string]::IsNullOrWhiteSpace($RepoRoot)) { $fileCandidates.Add((Join-Path $RepoRoot $line)) }
                if (-not [string]::IsNullOrWhiteSpace($PristineDir)) { $fileCandidates.Add((Join-Path $PristineDir $line)) }
                $fileCandidates.Add($line)
            }
            foreach ($fc in $fileCandidates) {
                if (Test-Path -LiteralPath $fc -PathType Leaf) {
                    $resolvedFile = Get-Item -LiteralPath $fc
                    break
                }
            }
            if ($null -eq $resolvedFile) {
                throw "Input list entry not found: $line (in $resolvedList)"
            }
        }

        $stem = [System.IO.Path]::GetFileNameWithoutExtension($resolvedFile.Name)
        if (-not $seenListStems.Add($stem)) {
            throw "Duplicate capture stem '$stem' in -InputList: $($resolvedFile.FullName)"
        }
        $items.Add($resolvedFile)
    }

    if ($items.Count -eq 0) {
        throw "Input list '$resolvedList' resolved zero captures."
    }
    $sortedItems = @($items.ToArray() | Sort-Object -Property Name, LastWriteTimeUtc)
    return @($sortedItems | ForEach-Object { $_.FullName })
}

function Build-SweepCliArgs {
    param(
        [PSCustomObject]$Spec,
        [string]$CapturePath,
        [string]$OutJsonl,
        [uint64]$VMax,
        [uint64]$BaseSize,
        [string]$QueueDecay,
        [uint64]$MaxCombinedBidMicro,
        [uint64]$KellyHardCap = 300,
        [double]$KellySliceAlpha = 0.20,
        [string]$KellyStatePath = "",
        [int]$LatencyMs = 0,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $cliArgs = [System.Collections.Generic.List[string]]::new()
    foreach ($tok in @(
        "lifecycle",
        "--source", "replay",
        "--input", $CapturePath,
        "--v-max", $VMax.ToString($Culture),
        "--base-size", $BaseSize.ToString($Culture),
        "--queue-decay", $QueueDecay,
        "--gamma", $Spec.GammaStr,
        "--include-variance-spread", $Spec.VarStr,
        "--min-spread-ticks", $Spec.MinTicks.ToString($Culture),
        "--max-combined-bid-micro", $MaxCombinedBidMicro.ToString($Culture),
        "--lead-lag-threshold", $Spec.LLThresh,
        "--lead-lag-window-ms", $Spec.LLWin.ToString($Culture),
        "--lead-lag-cooldown-ms", $Spec.LLCd.ToString($Culture),
        "--lead-lag-directional", $Spec.LLDir,
        "--hedge-skew-mult", $Spec.HedgeSkewStr,
        "--cap-tier1-hedge", $Spec.CapT1,
        "--tier1-hedge-trigger-price", $Spec.T1Trig,
        "--entry-open-delay-secs", $Spec.EntryDelay.ToString($Culture),
        "--entry-cutoff-secs", $Spec.EntryCutoff,
        "--jsonl", $OutJsonl,
        "--max-cross-tick-loss-micro", $Spec.CrossLoss,
        "--max-entry-prob", $Spec.EntryProb,
        "--max-entry-price", $Spec.EntryPrice
    )) {
        $cliArgs.Add([string]$tok)
    }

    if ($LatencyMs -gt 0) {
        $cliArgs.Add("--latency-ms")
        $cliArgs.Add($LatencyMs.ToString($Culture))
    }

    if ($null -ne $Spec.PSObject.Properties["FeeFloor"] -and -not [string]::IsNullOrWhiteSpace([string]$Spec.FeeFloor)) {
        $cliArgs.Add("--fee-spread-floor")
        $cliArgs.Add([string]$Spec.FeeFloor)
    }
    if ($null -ne $Spec.PSObject.Properties["HystStr"] -and -not [string]::IsNullOrWhiteSpace([string]$Spec.HystStr)) {
        $cliArgs.Add("--hysteresis-tick-buffer")
        $cliArgs.Add([string]$Spec.HystStr)
    }

    $hasToxicSpread = ($null -ne $Spec.PSObject.Properties["ToxicSpr"]) -and ([string]$Spec.ToxicSpr -ne "off") -and (-not [string]::IsNullOrWhiteSpace([string]$Spec.ToxicSpr))
    $hasToxicUsd = ($null -ne $Spec.PSObject.Properties["ToxicUsd"]) -and ([string]$Spec.ToxicUsd -ne "off") -and (-not [string]::IsNullOrWhiteSpace([string]$Spec.ToxicUsd))
    if ($hasToxicSpread -or $hasToxicUsd) {
        if ($hasToxicSpread) {
            $cliArgs.Add("--exp-entry-toxic-spread-micro")
            $cliArgs.Add([string]$Spec.ToxicSpr)
        }
        if ($hasToxicUsd) {
            $cliArgs.Add("--exp-entry-toxic-usd-flow-micro")
            $cliArgs.Add([string]$Spec.ToxicUsd)
        }
        if ($null -ne $Spec.PSObject.Properties["ToxicWin"]) {
            $cliArgs.Add("--exp-entry-toxic-flow-window-ms")
            $cliArgs.Add([string]$Spec.ToxicWin)
        }
        $modeArg = if ($null -ne $Spec.PSObject.Properties["AdmitCxl"] -and [string]$Spec.AdmitCxl -eq "true") { "admit-cancel" } else { "admit" }
        $cliArgs.Add("--exp-entry-toxic-mode")
        $cliArgs.Add($modeArg)
        if ($null -ne $Spec.PSObject.Properties["ToxicTol"] -and [uint64]$Spec.ToxicTol -gt 0) {
            $cliArgs.Add("--exp-entry-toxic-flat-tol-micro")
            $cliArgs.Add([string]$Spec.ToxicTol)
        }
    }

    if ($null -ne $Spec.PSObject.Properties["Leg1Cap"] -and [string]$Spec.Leg1Cap -ne "off" -and -not [string]::IsNullOrWhiteSpace([string]$Spec.Leg1Cap)) {
        $cliArgs.Add("--exp-leg1-max-notional-micro")
        $cliArgs.Add([string]$Spec.Leg1Cap)
    }

    if ($null -ne $Spec.PSObject.Properties["Leg2Edge"] -and [string]$Spec.Leg2Edge -ne "off" -and -not [string]::IsNullOrWhiteSpace([string]$Spec.Leg2Edge)) {
        $cliArgs.Add("--exp-leg2-profit-cross-min-edge-micro")
        $cliArgs.Add([string]$Spec.Leg2Edge)
        if ($null -ne $Spec.PSObject.Properties["Leg2Mode"] -and -not [string]::IsNullOrWhiteSpace([string]$Spec.Leg2Mode)) {
            $cliArgs.Add("--exp-leg2-profit-cross-mode")
            $cliArgs.Add([string]$Spec.Leg2Mode)
        }
        if ($null -ne $Spec.PSObject.Properties["Leg2Tau"] -and [string]$Spec.Leg2Tau -ne "off" -and -not [string]::IsNullOrWhiteSpace([string]$Spec.Leg2Tau)) {
            $cliArgs.Add("--exp-leg2-profit-cross-max-tau-secs")
            $cliArgs.Add([string]$Spec.Leg2Tau)
        }
    }

    if ($null -ne $Spec.PSObject.Properties["Bankroll"] -and [string]$Spec.Bankroll -ne "off" -and -not [string]::IsNullOrWhiteSpace([string]$Spec.Bankroll)) {
        $cliArgs.Add("--bankroll")
        $cliArgs.Add([string]$Spec.Bankroll)
        $cliArgs.Add("--kelly-fraction")
        $cliArgs.Add([string]$Spec.KellyFracStr)
        $cliArgs.Add("--kelly-hard-cap")
        $cliArgs.Add($KellyHardCap.ToString($Culture))
        $cliArgs.Add("--kelly-slice-alpha")
        $cliArgs.Add($KellySliceAlpha.ToString("R", $Culture))
        if (-not [string]::IsNullOrWhiteSpace($KellyStatePath)) {
            $cliArgs.Add("--kelly-state")
            $cliArgs.Add($KellyStatePath)
        }
    }

    return $cliArgs.ToArray()
}

function Update-SweepLedger {
    param(
        [Parameter(Mandatory = $true)]
        [string]$LedgerPath,

        [Parameter(Mandatory = $true)]
        [PSCustomObject]$RunRecord,

        [Parameter(Mandatory = $true)]
        [string[]]$CatalogAxes,

        [Parameter(Mandatory = $true)]
        [hashtable]$AxisDefaults
    )
    $parentDir = Split-Path -Parent $LedgerPath
    if (-not [string]::IsNullOrWhiteSpace($parentDir) -and -not (Test-Path -LiteralPath $parentDir)) {
        New-Item -ItemType Directory -Force -Path $parentDir | Out-Null
    }

    $runsById = [ordered]@{}
    if (Test-Path -LiteralPath $LedgerPath -PathType Leaf) {
        $rawText = Get-Content -LiteralPath $LedgerPath -Raw
        if (-not [string]::IsNullOrWhiteSpace($rawText)) {
            $existing = $rawText | ConvertFrom-Json
            if ($null -ne $existing -and $null -ne $existing.PSObject.Properties["runs"] -and $null -ne $existing.runs) {
                foreach ($r in @($existing.runs)) {
                    if ($null -ne $r -and -not [string]::IsNullOrWhiteSpace([string]$r.run_id)) {
                        $runsById[[string]$r.run_id] = $r
                    }
                }
            }
        }
    }
    $runsById[[string]$RunRecord.run_id] = $RunRecord

    $orderedRuns = @($runsById.Values | Sort-Object -Property @{ Expression = { [string]$_.completed_utc }; Descending = $false }, @{ Expression = { [string]$_.run_id }; Descending = $false })

    $axesMap = [ordered]@{}
    $testedAxes = [System.Collections.Generic.List[string]]::new()
    $untestedAxes = [System.Collections.Generic.List[string]]::new()

    foreach ($ax in $CatalogAxes) {
        $sweptVals = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
        $fixedVals = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
        $runCount = 0
        $lastRunId = $null

        foreach ($r in $orderedRuns) {
            $sweptObj = if ($null -ne $r.PSObject.Properties["swept_axes"]) { $r.swept_axes } else { $null }
            $fixedObj = if ($null -ne $r.PSObject.Properties["fixed_axes"]) { $r.fixed_axes } else { $null }

            $inSwept = $false
            if ($null -ne $sweptObj) {
                if ($sweptObj -is [System.Collections.IDictionary]) {
                    if ($sweptObj.Contains($ax)) {
                        $inSwept = $true
                        foreach ($v in @($sweptObj[$ax])) { [void]$sweptVals.Add([string]$v) }
                    }
                } elseif ($null -ne $sweptObj.PSObject.Properties[$ax]) {
                    $inSwept = $true
                    foreach ($v in @($sweptObj.$ax)) { [void]$sweptVals.Add([string]$v) }
                }
            }

            if ($inSwept) {
                $runCount++
                $lastRunId = [string]$r.run_id
            } elseif ($null -ne $fixedObj) {
                if ($fixedObj -is [System.Collections.IDictionary]) {
                    if ($fixedObj.Contains($ax)) {
                        foreach ($v in @($fixedObj[$ax])) { [void]$fixedVals.Add([string]$v) }
                    }
                } elseif ($null -ne $fixedObj.PSObject.Properties[$ax]) {
                    foreach ($v in @($fixedObj.$ax)) { [void]$fixedVals.Add([string]$v) }
                }
            }
        }

        $status = if ($runCount -gt 0) { "tested" } else { "untested" }
        if ($status -eq "tested") { $testedAxes.Add($ax) } else { $untestedAxes.Add($ax) }

        $axesMap[$ax] = [ordered]@{
            status            = $status
            default           = [string]$AxisDefaults[$ax]
            swept_values      = @($sweptVals | Sort-Object)
            fixed_values_seen = @($fixedVals | Sort-Object)
            run_count         = $runCount
            last_run_id       = $lastRunId
        }
    }

    $ledgerObj = [ordered]@{
        schema_version = 1
        updated_utc    = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", [System.Globalization.CultureInfo]::InvariantCulture)
        coverage       = [ordered]@{
            total_axes     = $CatalogAxes.Count
            tested_count   = $testedAxes.Count
            untested_count = $untestedAxes.Count
            tested_axes    = @($testedAxes.ToArray())
            untested_axes  = @($untestedAxes.ToArray())
            axes           = $axesMap
        }
        runs           = @($orderedRuns)
    }

    $tmpPath = "$LedgerPath.tmp"
    ($ledgerObj | ConvertTo-Json -Depth 10) | Set-Content -LiteralPath $tmpPath -Encoding utf8
    Move-Item -LiteralPath $tmpPath -Destination $LedgerPath -Force
    return $ledgerObj
}

# Seeded random 70/30 split. The chronological tail split gives the whole sample one
# arbitrary regime mix, so every config inherits the same stress days. A fixed-seed
# shuffle gives each window an equal chance of being held out, and repeats report the
# typical out-of-sample result plus its lower decile instead of one path.
# See docs/survival-gate-audit.md and docs/strategy-verification-spec.md §2.2.
$script:OosSplitSeed = 20261210
$script:OosSplitRepeats = 200

function Get-NearestRankValue {
    param([double[]]$SortedValues, [double]$Pct)
    if ($null -eq $SortedValues -or $SortedValues.Count -eq 0) { return [double]::NaN }
    $rank = [int][Math]::Ceiling(($Pct / 100.0) * $SortedValues.Count)
    if ($rank -lt 1) { $rank = 1 }
    if ($rank -gt $SortedValues.Count) { $rank = $SortedValues.Count }
    return $SortedValues[$rank - 1]
}

function Get-RandomSplitSummary {
    param(
        [double[]]$Nets,
        [int]$OosCount,
        [int]$Seed = 0,
        [int]$Repeats = 0
    )
    $out = @{ IS = [double]::NaN; OOS = [double]::NaN; Retain = [double]::NaN; OOSP10 = [double]::NaN; OOSFirst = [double]::NaN }
    if ($null -eq $Nets) { return $out }
    $n = $Nets.Count
    if ($Seed -le 0) { $Seed = $script:OosSplitSeed }
    if ($Repeats -le 0) { $Repeats = $script:OosSplitRepeats }
    if ($n -lt 2 -or $OosCount -le 0 -or $OosCount -ge $n) { return $out }
    $total = 0.0
    foreach ($v in $Nets) { $total += $v }
    $isCount = $n - $OosCount
    $idx = New-Object 'int[]' $n
    $oosSums = New-Object 'double[]' $Repeats
    $rets = New-Object 'double[]' $Repeats
    # Park-Miller LCG: deterministic on every .NET version, unlike the seeded System.Random.
    $state = [int64]($Seed % 2147483647)
    if ($state -le 0) { $state += 2147483646 }
    for ($r = 0; $r -lt $Repeats; $r++) {
        for ($i = 0; $i -lt $n; $i++) { $idx[$i] = $i }
        $sum = 0.0
        for ($j = 0; $j -lt $OosCount; $j++) {
            $state = (48271L * $state) % 2147483647L
            $k = $j + [int]($state % ($n - $j))
            $tmp = $idx[$j]; $idx[$j] = $idx[$k]; $idx[$k] = $tmp
            $sum += $Nets[$idx[$j]]
        }
        $oosSums[$r] = $sum
        if ($r -eq 0) { $out.OOSFirst = $sum }
        $oosMean = $sum / $OosCount
        $isMean = ($total - $sum) / $isCount
        if ($isMean -gt 1e-9) { $rets[$r] = ($oosMean / $isMean) * 100.0 }
        elseif ($oosMean -gt 1e-9) { $rets[$r] = [double]::PositiveInfinity }
        else { $rets[$r] = 0.0 }
    }
    $sortedOos = New-Object 'double[]' $Repeats
    [Array]::Copy($oosSums, $sortedOos, $Repeats)
    [Array]::Sort($sortedOos)
    $sortedRet = New-Object 'double[]' $Repeats
    [Array]::Copy($rets, $sortedRet, $Repeats)
    [Array]::Sort($sortedRet)
    $out.OOS = Get-NearestRankValue -SortedValues $sortedOos -Pct 50.0
    $out.OOSP10 = Get-NearestRankValue -SortedValues $sortedOos -Pct 10.0
    $out.Retain = Get-NearestRankValue -SortedValues $sortedRet -Pct 50.0
    $out.IS = $total - $out.OOS
    return $out
}

function Get-SurvivalInputs {
    param(
        $CapRuns,
        [int]$TotalWindows,
        [bool]$IsMultiCapture,
        [int]$CaptureCount,
        [double]$SumVolIn,
        [double]$SumGross,
        [double]$SumSettle,
        [double]$SumUnreal,
        [double[]]$WindowNets = @(),
        [string]$FallbackProp = "NetPlusRebNum",
        [double]$AllocatedCapital = [double]::NaN,
        [double]$SumMergeNet = [double]::NaN,
        [double]$SumMergePos = [double]::NaN,
        [double]$SumMergeNegLoss = [double]::NaN,
        [int]$SplitSeed = 0,
        [int]$SplitRepeats = 0
    )
    # SplitMethod names the split actually used: random-median when the window series is complete,
    # chronological when only capture-level totals exist. The summary prints it per row.
    $out = @{ IS = [double]::NaN; OOS = [double]::NaN; Retain = [double]::NaN; MaxDD = [double]::NaN; Drag = 0.0; TailDrag = [double]::NaN; ISWin = 0; OOSWin = 0; OOSP10 = [double]::NaN; ChronOOS = [double]::NaN; ChronIS = [double]::NaN; ChronRetain = [double]::NaN; SplitMethod = "none" }
    # Opening balance of the account equity curve. Undefined configs (flat, no
    # bankroll) start at the default funded account, never at per-window capital.
    $ddDenom = if (-not [double]::IsNaN($AllocatedCapital) -and $AllocatedCapital -gt 0.0) {
        [Math]::Max($AllocatedCapital, 1.0)
    } else {
        [Math]::Max([double]$script:DefaultOpeningBalanceUsd, 1.0)
    }
    # Preferred: actual per-window net PnL from the window lifecycle events the replay emits
    # (`window_end` or `epoch_rollover` realized + optional 3% rebate delta).
    # Capture-level prorating is only used when no window events exist.
    # Use the per-window series only when it covers the whole sample: a partial series would
    # describe a different sample than the capture totals the same row reports.
    $windowSeriesComplete = ($TotalWindows -le 0) -or ($WindowNets.Count -eq $TotalWindows)
    if ($null -ne $WindowNets -and $WindowNets.Count -gt 0 -and $windowSeriesComplete) {
        # IS/OOS needs >= 4 windows to split; drawdown is valid on any window series.
        if ($WindowNets.Count -ge 4) {
            $isTarget = [int][Math]::Floor($WindowNets.Count * 0.7)
            $oosWin = $WindowNets.Count - $isTarget
            $total = 0.0; foreach ($wn in $WindowNets) { $total += $wn }
            $chronOos = 0.0
            for ($wi = $isTarget; $wi -lt $WindowNets.Count; $wi++) { $chronOos += $WindowNets[$wi] }
            $split = Get-RandomSplitSummary -Nets $WindowNets -OosCount $oosWin -Seed $SplitSeed -Repeats $SplitRepeats
            $out.IS = $split.IS; $out.OOS = $split.OOS; $out.Retain = $split.Retain
            $out.OOSP10 = $split.OOSP10; $out.ChronOOS = $chronOos
            # CHRON_RET_PCT reads the chronological tail split, normalized per window: the OOS/IS window
            # counts differ (166 vs 387), so a raw ratio would demand extra edge per window.
            $out.ChronIS = $total - $chronOos
            $chronIsMean = $out.ChronIS / $isTarget
            $chronOosMean = $chronOos / $oosWin
            $out.ChronRetain = if ($chronIsMean -gt 1e-9) { ($chronOosMean / $chronIsMean) * 100.0 }
                elseif ($chronOosMean -gt 1e-9) { [double]::PositiveInfinity }
                else { 0.0 }
            $out.ISWin = $isTarget; $out.OOSWin = $oosWin
            $out.SplitMethod = "random-median"
        }
        # Max drawdown: largest peak-to-trough fall of account equity, in percent of the
        # equity at that peak (IBKR VAMI / standard MDD). Equity starts at allocated capital.
        # The equity path stays chronological: shuffling it would erase the drawdown.
        $equity = $ddDenom; $peakEq = $ddDenom; $maxDDPct = 0.0
        foreach ($wn in $WindowNets) {
            $equity += $wn
            if ($equity -gt $peakEq) { $peakEq = $equity }
            if ($peakEq -gt 1e-9) {
                $ddPct = (($peakEq - $equity) / $peakEq) * 100.0
                if ($ddPct -gt $maxDDPct) { $maxDDPct = $ddPct }
            }
        }
        $out.MaxDD = $maxDDPct
    }
    elseif ($IsMultiCapture -and $CaptureCount -ge 2 -and $TotalWindows -ge 4) {
        $isTarget = [int][Math]::Floor($TotalWindows * 0.7)
        $oosWin = $TotalWindows - $isTarget
        $cumW = 0; $isAcc = 0.0; $oosAcc = 0.0
        foreach ($c in $CapRuns) {
            $w = [int]$c.Windows
            $capVal = [double]$c.$FallbackProp
            if (($cumW + $w) -le $isTarget) { $isAcc += $capVal }
            elseif ($cumW -ge $isTarget) { $oosAcc += $capVal }
            else {
                $perW = $capVal / [Math]::Max(1, $w)
                $isAcc += $perW * ($isTarget - $cumW); $oosAcc += $perW * ($w - ($isTarget - $cumW))
            }
            $cumW += $w
        }
        $out.IS = $isAcc; $out.OOS = $oosAcc; $out.ISWin = $isTarget; $out.OOSWin = $oosWin
        $out.ChronOOS = $oosAcc
        $isAvg = $isAcc / $isTarget
        $oosAvg = $oosAcc / $oosWin
        if ($isAvg -gt 1e-9) { $out.Retain = ($oosAvg / $isAvg) * 100.0 }
        elseif ($oosAvg -gt 1e-9) { $out.Retain = [double]::PositiveInfinity }
        # Prorated fallback is already per window, so it serves CHRON_RET_PCT unchanged. The split is chronological, not a shuffle.
        $out.ChronRetain = $out.Retain; $out.ChronIS = $isAcc
        $out.SplitMethod = "chronological"
    }
    # Capture-level fallback only: keeps MaxDD at n/a on a single capture with no window nets.
    if ($CapRuns.Count -ge 2 -and [double]::IsNaN($out.MaxDD)) {
        $eq = $ddDenom; $peakEq = $ddDenom; $maxDDPct = 0.0
        foreach ($c in $CapRuns) {
            $eq += [double]$c.$FallbackProp
            if ($eq -gt $peakEq) { $peakEq = $eq }
            if ($peakEq -gt 1e-9) {
                $ddPct = (($peakEq - $eq) / $peakEq) * 100.0
                if ($ddPct -gt $maxDDPct) { $maxDDPct = $ddPct }
            }
        }
        $out.MaxDD = $maxDDPct
    }
    $settleLoss = [Math]::Max(0.0, -($SumSettle + [Math]::Min($SumUnreal, 0.0)))
    $dragDenom = if (-not [double]::IsNaN($SumMergePos)) {
        [Math]::Max($SumMergePos, 0.0)
    } elseif (-not [double]::IsNaN($SumMergeNet)) {
        [Math]::Max($SumMergeNet, 0.0)
    } else {
        # Fallback when summary predates merge totals: reconstruct pre-settlement gains.
        [Math]::Max($SumGross - $SumSettle, 0.0)
    }
    if ($dragDenom -gt 1e-9) { $out.Drag = ($settleLoss / $dragDenom) * 100.0 }
    elseif ($settleLoss -gt 1e-9) { $out.Drag = 100.0 }

    if (-not [double]::IsNaN($SumMergePos) -and -not [double]::IsNaN($SumMergeNegLoss)) {
        $tailLoss = $settleLoss + [Math]::Max(0.0, $SumMergeNegLoss)
        $posGains = [Math]::Max($SumMergePos, 0.0)
        if ($posGains -gt 1e-9) { $out.TailDrag = ($tailLoss / $posGains) * 100.0 }
        elseif ($tailLoss -gt 1e-9) { $out.TailDrag = 100.0 }
        else { $out.TailDrag = 0.0 }
    }
    return $out
}

# Spec Filter 4 - Minimum Sample Size ([strategy-verification-spec.md](../docs/strategy-verification-spec.md)):
# the decision unit is completed windows, never fills. Fills per window move with every new capture,
# so a fill count cannot carry a go/no-go: 400 fills meant 160 windows at the old 2.5 rate and 275
# windows at the measured 1.456 rate. Under this many windows the gates cannot decide either way,
# so the verdict must not read as PASS or FAIL. Gate cells keep their measured state.
$script:MinValidationWindows = 400

# Canonical unit-explicit gate IDs replace the old G1-G6 labels. Each ID names its unit:
# MIN_WIN_N (completed windows), IS_NET_0_USD / OOS_NET_0_USD (USD), CHRON_RET_PCT / MAX_DD_PCT /
# NBR_PCT (percent). Drag/Tail is a printed statistic and never enters a verdict.
function Evaluate-SurvivalGateRow {
    param(
        [double]$ISVal,
        [double]$OOSVal,
        [double]$RetainVal,
        [double]$MaxDDVal,
        [double]$NbrVal,
        [double]$TotalWindows = [double]::NaN,
        [bool]$DeferOrderGates = $false,
        [string]$DeferredVerdict = "SCREENING"
    )
    $nbrPct = if ([double]::IsNaN($NbrVal)) { "N/A" } elseif ($NbrVal -ge 60.0) { "PASS" } else { "FAIL" }
    # Unknown window count (legacy callers) leaves MIN_WIN_N unknown rather than silently under-powering.
    $minWinN = if ([double]::IsNaN($TotalWindows)) { "N/A" } elseif ($TotalWindows -ge $script:MinValidationWindows) { "PASS" } else { "FAIL" }

    if ($DeferOrderGates) {
        return @{ MIN_WIN_N = $minWinN; IS_NET_0_USD = "DEFERRED"; OOS_NET_0_USD = "DEFERRED"; CHRON_RET_PCT = "DEFERRED"; MAX_DD_PCT = "DEFERRED"; NBR_PCT = $nbrPct; Underpowered = $true; Verdict = $DeferredVerdict }
    }

    $isNet = if ([double]::IsNaN($ISVal)) { "N/A" } elseif ($ISVal -gt 0.0) { "PASS" } else { "FAIL" }
    $oosNet = if ([double]::IsNaN($OOSVal)) { "N/A" } elseif ($OOSVal -gt 0.0) { "PASS" } else { "FAIL" }
    $chronRet = if ([double]::IsNaN($RetainVal) -or [double]::IsInfinity($RetainVal)) { "N/A" } elseif ($RetainVal -ge 50.0) { "PASS" } else { "FAIL" }
    # MAX_DD_PCT is conditional on IS_NET_0_USD. A config that earns nothing has a near-zero drawdown,
    # so a drawdown reading alone is not a risk pass. When in-sample net is not PASS, MAX_DD_PCT reads GATED.
    $maxDd = if ($isNet -ne "PASS") { "GATED" } elseif ([double]::IsNaN($MaxDDVal)) { "N/A" } elseif ($MaxDDVal -le 25.0) { "PASS" } else { "FAIL" }
    $failGate = ""
    foreach ($kv in @(@("IS_NET_0_USD", $isNet), @("OOS_NET_0_USD", $oosNet), @("CHRON_RET_PCT", $chronRet), @("MAX_DD_PCT", $maxDd), @("NBR_PCT", $nbrPct))) {
        if ($kv[1] -eq "FAIL") { $failGate = $kv[0]; break }
    }
    $underpowered = (-not [double]::IsNaN($TotalWindows)) -and ($TotalWindows -lt $script:MinValidationWindows)
    # Underpowered keeps its own yellow state: a small sample is not a strategy failure.
    $verdict = if ($underpowered) { "UNDERPOWERED(MIN_WIN_N)" }
        elseif ($failGate -ne "") { "FAIL($failGate)" }
        elseif ($isNet -eq "N/A" -or $oosNet -eq "N/A" -or $chronRet -eq "N/A") { "NEEDS-OOS" }
        elseif ($maxDd -eq "N/A" -or $nbrPct -eq "N/A") { "N/A" }
        else { "APPROVED" }
    return @{ MIN_WIN_N = $minWinN; IS_NET_0_USD = $isNet; OOS_NET_0_USD = $oosNet; CHRON_RET_PCT = $chronRet; MAX_DD_PCT = $maxDd; NBR_PCT = $nbrPct; Underpowered = $underpowered; Verdict = $verdict }
}

function Get-AxisSortRank {
    param([string]$Val)
    $s = if ($null -eq $Val) { "" } else { $Val.Trim() }
    $lower = $s.ToLowerInvariant()
    if ($lower -eq "false") { return [double]0.0 }
    if ($lower -eq "true")  { return [double]1.0 }
    if ($lower -eq "off" -or $lower -eq "none" -or $lower -eq "") { return [double]::PositiveInfinity }
    $clean = $s.TrimStart('$').TrimEnd('s', 'S')
    $num = 0.0
    if ([double]::TryParse($clean, [System.Globalization.NumberStyles]::Float, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$num)) {
        return $num
    }
    return [double]::NaN
}

function Update-SurvivalVerdicts {
    param(
        $Sorted,
        [bool]$DeferOrderGates = $false,
        [string]$DeferredVerdict = "SCREENING"
    )
    $axes = @(
        "Gamma", "VarSpr", "MinT", "XTick", "MaxP", "MaxPx",
        "LLTh", "LLWin", "LLCd", "LLDir", "HSkew", "T1Cap", "T1Trig", "EntryDelay", "EntryCut",
        "FeeFloor", "Hyst", "ToxicSpr", "ToxicUsd", "ToxicWin", "AdmitCxl", "ToxicTol",
        "Leg1Cap", "Leg2Edge", "Leg2Mode", "Leg2Tau", "Bankroll", "KellyFrac"
    )
    $axisIndexMaps = @{}
    foreach ($ax in $axes) {
        $rawProp = "${ax}Raw"
        $uniqueVals = @($Sorted | ForEach-Object {
            if ($null -ne $_.PSObject.Properties[$rawProp]) { [string]$_.$rawProp }
            elseif ($null -ne $_.PSObject.Properties[$ax]) { [string]$_.$ax }
            else { "" }
        } | Select-Object -Unique)
        $ordered = @($uniqueVals | Sort-Object -Property @{ Expression = { Get-AxisSortRank $_ } }, @{ Expression = { $_ } })
        $idxMap = @{}
        for ($vi = 0; $vi -lt $ordered.Count; $vi++) {
            $idxMap[$ordered[$vi]] = $vi
        }
        $axisIndexMaps[$ax] = $idxMap
    }

    foreach ($grow in $Sorted) {
        $tot = 0; $prof0 = 0; $prof3 = 0
        if ($Sorted.Count -gt 1) {
            foreach ($other in $Sorted) {
                if ($other -eq $grow) { continue }
                $manhattan = 0
                foreach ($ax in $axes) {
                    $map = $axisIndexMaps[$ax]
                    $rawProp = "${ax}Raw"
                    $oVal = if ($null -ne $other.PSObject.Properties[$rawProp]) { [string]$other.$rawProp } elseif ($null -ne $other.PSObject.Properties[$ax]) { [string]$other.$ax } else { "" }
                    $gVal = if ($null -ne $grow.PSObject.Properties[$rawProp]) { [string]$grow.$rawProp } elseif ($null -ne $grow.PSObject.Properties[$ax]) { [string]$grow.$ax } else { "" }
                    $manhattan += [Math]::Abs($map[$oVal] - $map[$gVal])
                    if ($manhattan -gt 1) { break }
                }
                if ($manhattan -eq 1) {
                    $tot++
                    $hasOos0 = (-not $DeferOrderGates) -and ($null -ne $other.PSObject.Properties["ISNum"]) -and ($null -ne $other.PSObject.Properties["OOSNum"]) -and `
                        (-not [double]::IsNaN([double]$other.ISNum)) -and (-not [double]::IsNaN([double]$other.OOSNum))
                    $pass0 = if ($hasOos0) {
                        ([double]$other.ISNum -gt 0.0) -and ([double]$other.OOSNum -gt 0.0)
                    } else {
                        [double]$other.NetPnLNum -gt 0.0
                    }
                    if ($pass0) { $prof0++ }

                    if ($null -ne $other.PSObject.Properties["NetPlusRebNum"]) {
                        $hasOos3 = (-not $DeferOrderGates) -and ($null -ne $other.PSObject.Properties["ISNum3"]) -and ($null -ne $other.PSObject.Properties["OOSNum3"]) -and `
                            (-not [double]::IsNaN([double]$other.ISNum3)) -and (-not [double]::IsNaN([double]$other.OOSNum3))
                        $pass3 = if ($hasOos3) {
                            ([double]$other.ISNum3 -gt 0.0) -and ([double]$other.OOSNum3 -gt 0.0)
                        } else {
                            [double]$other.NetPlusRebNum -gt 0.0
                        }
                        if ($pass3) { $prof3++ }
                    }
                }
            }
        }
        $grow.NbrNum = if ($tot -gt 0) { ($prof0 / $tot) * 100.0 } else { [double]::NaN }
        $winProp = $grow.PSObject.Properties["WindowsNum"]
        $totalWindows = if ($null -ne $winProp -and $null -ne $winProp.Value) { [double]$winProp.Value } else { [double]::NaN }
        # CHRON_RET_PCT reads the chronological per-window retention; legacy callers that only carry
        # RetainNum fall back to it.
        $retainChron0 = if ($null -ne $grow.PSObject.Properties["ChronRetainNum"]) { $grow.ChronRetainNum } else { $grow.RetainNum }
        $eval0 = Evaluate-SurvivalGateRow -ISVal $grow.ISNum -OOSVal $grow.OOSNum -RetainVal $retainChron0 -MaxDDVal $grow.MaxDDNum -NbrVal $grow.NbrNum -TotalWindows $totalWindows -DeferOrderGates $DeferOrderGates -DeferredVerdict $DeferredVerdict
        $grow.MIN_WIN_N = $eval0.MIN_WIN_N
        $grow.IS_NET_0_USD = $eval0.IS_NET_0_USD; $grow.OOS_NET_0_USD = $eval0.OOS_NET_0_USD; $grow.CHRON_RET_PCT = $eval0.CHRON_RET_PCT
        $grow.MAX_DD_PCT = $eval0.MAX_DD_PCT; $grow.NBR_PCT = $eval0.NBR_PCT
        $grow.Verdict = $eval0.Verdict

        if ($null -ne $grow.PSObject.Properties["ISNum3"]) {
            $grow.NbrNum3 = if ($tot -gt 0) { ($prof3 / $tot) * 100.0 } else { [double]::NaN }
            $retainChron3 = if ($null -ne $grow.PSObject.Properties["ChronRetainNum3"]) { $grow.ChronRetainNum3 } else { $grow.RetainNum3 }
            $eval3 = Evaluate-SurvivalGateRow -ISVal $grow.ISNum3 -OOSVal $grow.OOSNum3 -RetainVal $retainChron3 -MaxDDVal $grow.MaxDDNum3 -NbrVal $grow.NbrNum3 -TotalWindows $totalWindows -DeferOrderGates $DeferOrderGates -DeferredVerdict $DeferredVerdict
            $grow.MIN_WIN_N_3 = $eval3.MIN_WIN_N
            $grow.IS_NET_0_USD_3 = $eval3.IS_NET_0_USD; $grow.OOS_NET_0_USD_3 = $eval3.OOS_NET_0_USD; $grow.CHRON_RET_PCT_3 = $eval3.CHRON_RET_PCT
            $grow.MAX_DD_PCT_3 = $eval3.MAX_DD_PCT; $grow.NBR_PCT_3 = $eval3.NBR_PCT
            $grow.Verdict3 = $eval3.Verdict
        }
    }
}

function Test-EntryPriceSwept {
    param(
        [string[]]$Prices,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture,
        [Nullable[double]]$DefaultEntryPrice = $null
    )
    # No hardcoded fallback: the configured cap must come from DEFAULTS.json, so a caller that
    # omits it fails loudly instead of comparing prices against a stale number. NaN is a real
    # value here (DEFAULTS engine.max_entry_price is null when the cap is off), so only $null
    # means "not supplied".
    if ($null -eq $DefaultEntryPrice) {
        throw "Test-EntryPriceSwept requires -DefaultEntryPrice (pass DEFAULTS.json engine.max_entry_price)"
    }
    $defaultPrice = [double]$DefaultEntryPrice
    if ($Prices.Count -gt 1) { return $true }
    return (@($Prices | Where-Object {
        -not $_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -and
        [double]::Parse($_, $Culture) -ne $defaultPrice
    }).Count -gt 0)
}

function Get-ParamStateColor {
    param(
        [string]$Val,
        [string]$DefaultColor = $AnsiBoldWhite
    )
    $lower = $Val.Trim().ToLowerInvariant()
    if ($lower -eq "true" -or $lower -eq "on") {
        return $AnsiBoldGreen
    }
    if ($lower -eq "false" -or $lower -eq "off") {
        return $AnsiGray
    }
    return $DefaultColor
}

function Format-ParamCell {
    param(
        [string]$Label,
        [string]$CurrVal,
        [string]$PrevVal,
        [bool]$IsLeftColumn,
        [bool]$IsHighLevel = $false
    )
    $isChanged = (-not [string]::IsNullOrEmpty($PrevVal)) -and ($CurrVal -ne $PrevVal)
    $labelColor = if ($IsHighLevel) { $AnsiGray } else { $AnsiCyan }
    $paddedLabel = Format-ColorText -Text $Label.PadRight(11) -Code $labelColor

    if ($IsLeftColumn) {
        if ($isChanged) {
            $tag = "{0}  ⚡ (was: {1})" -f $CurrVal, $PrevVal
            $padTo = if ($tag.Contains("⚡")) { 23 } else { 24 }
            $paddedVal = $tag.PadRight($padTo)
            $coloredVal = Format-ColorText -Text $paddedVal -Code $AnsiBoldYellow
            return ("{0}: {1}" -f $paddedLabel, $coloredVal)
        } else {
            $stateColor = Get-ParamStateColor -Val $CurrVal -DefaultColor $AnsiBoldWhite
            $valCell = Format-ColorText -Text $CurrVal.PadRight(24) -Code $stateColor
            return ("{0}: {1}" -f $paddedLabel, $valCell)
        }
    } else {
        if ($isChanged) {
            $tag = "{0}  ⚡ (was: {1})" -f $CurrVal, $PrevVal
            $coloredVal = Format-ColorText -Text $tag -Code $AnsiBoldYellow
            return ("{0}: {1}" -f $paddedLabel, $coloredVal)
        } else {
            $stateColor = Get-ParamStateColor -Val $CurrVal -DefaultColor $AnsiBoldWhite
            $valCell = Format-ColorText -Text $CurrVal -Code $stateColor
            return ("{0}: {1}" -f $paddedLabel, $valCell)
        }
    }
}

function Format-ConfigBannerLines {
    param(
        [int]$Index,
        [int]$Total,
        [hashtable]$Curr,
        [hashtable]$Prev,
        [string]$StartTimeText = ""
    )
    $timeSuffix = if ([string]::IsNullOrWhiteSpace($StartTimeText)) { "" } else { " - [$StartTimeText]" }
    $headerPrefix = "⚙️  [CONFIG #{0} / {1}]{2} " -f $Index, $Total, $timeSuffix
    $dashCount = [Math]::Max(10, 100 - $headerPrefix.Length)
    $topRule = (Format-ColorText -Text $headerPrefix -Code $AnsiBoldCyan) + (Format-ColorText -Text ("-" * $dashCount) -Code $AnsiGray)
    $subRule = Format-ColorText -Text ("  · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · · ·") -Code $AnsiGray
    $botRule = Format-ColorText -Text ("-" * 100) -Code $AnsiGray
    $pipe = Format-ColorText -Text " |  " -Code $AnsiGray

    $highLevelPairs = @(
        @("V Max",      "Base Size"),
        @("Max Pair",   "Queue Decay")
    )

    $sweptPairs = [System.Collections.Generic.List[object]]::new()
    foreach ($basePair in @(
        @("Gamma",       "Variance"),
        @("Min Ticks",   "Cross Loss"),
        @("Entry Prob",  "Entry Price"),
        @("Threshold",   "Window Ms"),
        @("Cooldown Ms", "Direction"),
        @("Hedge Skew",  "Tier 1 Cap"),
        @("T1 Trigger",  "Entry Delay"),
        @("Entry Cut")
    )) {
        $sweptPairs.Add($basePair)
    }
    $extraKeys = @("Bankroll", "Kelly c", "Fee Floor", "Hysteresis", "Toxic Spr", "Toxic USD", "Toxic Win", "Admit Cxl", "Flat Tol", "Leg1 Cap", "L2 Edge", "L2 Mode", "L2 Tau")
    $activeExtras = @($extraKeys | Where-Object {
        if ($_ -eq "Bankroll" -or $_ -eq "Kelly c") {
            $Curr.ContainsKey("Bankroll") -and (([string]$Curr["Bankroll"] -ne "off") -or ($null -ne $Prev -and $Prev.ContainsKey("Bankroll") -and [string]$Prev["Bankroll"] -ne "off"))
        } else {
            $Curr.ContainsKey($_)
        }
    })
    if ($activeExtras.Count -gt 0) {
        if ($sweptPairs[$sweptPairs.Count - 1].Count -eq 1) {
            $sweptPairs[$sweptPairs.Count - 1] = @($sweptPairs[$sweptPairs.Count - 1][0], $activeExtras[0])
            $eiStart = 1
        } else {
            $eiStart = 0
        }
        for ($ei = $eiStart; $ei -lt $activeExtras.Count; $ei += 2) {
            if (($ei + 1) -lt $activeExtras.Count) {
                $sweptPairs.Add(@($activeExtras[$ei], $activeExtras[$ei + 1]))
            } else {
                $sweptPairs.Add(@($activeExtras[$ei]))
            }
        }
    }

    $lines = [System.Collections.Generic.List[string]]::new()
    $lines.Add("")
    $lines.Add($topRule)
    $lines.Add((Format-ColorText -Text "  [High-Level / Session Bounds]" -Code $AnsiGray))
    foreach ($pair in $highLevelPairs) {
        $kLeft = $pair[0]
        $kRight = $pair[1]
        $leftStr = Format-ParamCell -Label $kLeft -CurrVal ([string]$Curr[$kLeft]) -PrevVal "" -IsLeftColumn $true -IsHighLevel $true
        $rightStr = Format-ParamCell -Label $kRight -CurrVal ([string]$Curr[$kRight]) -PrevVal "" -IsLeftColumn $false -IsHighLevel $true
        $lines.Add(("  {0}{1}{2}" -f $leftStr, $pipe, $rightStr))
    }
    $lines.Add($subRule)
    $lines.Add((Format-ColorText -Text "  [Swept / Strategy Parameters]" -Code $AnsiCyan))
    foreach ($pair in $sweptPairs) {
        $kLeft = $pair[0]
        $prevL = if ($null -ne $Prev -and $Prev.ContainsKey($kLeft)) { [string]$Prev[$kLeft] } else { "" }
        $currL = if ($Curr.ContainsKey($kLeft)) { [string]$Curr[$kLeft] } else { "" }
        $leftStr = Format-ParamCell -Label $kLeft -CurrVal $currL -PrevVal $prevL -IsLeftColumn $true -IsHighLevel $false
        if ($pair.Count -eq 2) {
            $kRight = $pair[1]
            $prevR = if ($null -ne $Prev -and $Prev.ContainsKey($kRight)) { [string]$Prev[$kRight] } else { "" }
            $currR = if ($Curr.ContainsKey($kRight)) { [string]$Curr[$kRight] } else { "" }
            $rightStr = Format-ParamCell -Label $kRight -CurrVal $currR -PrevVal $prevR -IsLeftColumn $false -IsHighLevel $false
            $lines.Add(("  {0}{1}{2}" -f $leftStr, $pipe, $rightStr))
        } else {
            $lines.Add(("  {0}" -f $leftStr))
        }
    }
    $lines.Add($botRule)
    return $lines.ToArray()
}

function Write-ConfigBanner {
    param(
        [int]$Index,
        [int]$Total,
        [hashtable]$Curr,
        [hashtable]$Prev,
        [string]$StartTimeText = ""
    )
    $lines = Format-ConfigBannerLines -Index $Index -Total $Total -Curr $Curr -Prev $Prev -StartTimeText $StartTimeText
    foreach ($line in $lines) {
        Write-HostHud $line
    }
}

function Resolve-NewSweepOutputDir {
    param(
        [string]$OutputDir,
        [string]$OrigPwd
    )
    $candidateOut = if ([System.IO.Path]::IsPathRooted($OutputDir)) { $OutputDir } else { Join-Path $OrigPwd $OutputDir }
    if (Test-Path -LiteralPath $candidateOut) {
        throw "OutputDir already exists (refusing to overwrite or reuse an existing sweep directory): $candidateOut. Choose a new unique path or use -ResumeDir."
    }
    $parent = Split-Path -Parent $candidateOut
    if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    New-Item -ItemType Directory -Path $candidateOut -ErrorAction Stop | Out-Null
    return (Resolve-Path -LiteralPath $candidateOut).Path
}

function Format-CaptureTableHeaderLines {
    param([int]$WinColW)
    $tblSep    = Format-ColorText -Text " │ " -Code $AnsiGray
    $tblHeader = "  {0}{1}{2}{1}{3}{1}{4}{1}{5}{1}{6}{1}{7}{1}{8}{1}{9}{1}{10}{1}{11}" -f `
        "#".PadLeft(2),
        $tblSep,
        "# of Windows".PadLeft($WinColW),
        "Deployed".PadLeft(9),
        "Pairs".PadLeft(7),
        "Returned".PadLeft(9),
        "Win".PadLeft(5),
        "Gross ROI / P&L".PadLeft(18),
        "Fees".PadLeft(8),
        "Net @ 0% Rebate".PadLeft(18),
        "Rebate @ 3%".PadLeft(11),
        "Net @ 3% Rebate".PadLeft(18)
    $tblDash   = "  {0}─┼─{1}─┼─{2}─┼─{3}─┼─{4}─┼─{5}─┼─{6}─┼─{7}─┼─{8}─┼─{9}─┼─{10}" -f `
        ("-" * 2), ("-" * $WinColW), ("-" * 9), ("-" * 7), ("-" * 9), ("-" * 5), ("-" * 18), ("-" * 8), ("-" * 18), ("-" * 11), ("-" * 18)
    return @(
        (Format-ColorText -Text $tblHeader -Code $AnsiBoldWhite),
        (Format-ColorText -Text $tblDash -Code $AnsiGray),
        $tblDash,
        $tblSep
    )
}

function Test-JsonlHasSummary {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    try {
        if ($fs.Length -eq 0) { return $false }
        $readLen = [int][Math]::Min(16384L, $fs.Length)
        $null = $fs.Seek(-$readLen, [System.IO.SeekOrigin]::End)
        $buf = New-Object byte[] $readLen
        $offset = 0
        while ($offset -lt $readLen) {
            $n = $fs.Read($buf, $offset, $readLen - $offset)
            if ($n -le 0) { break }
            $offset += $n
        }
        $text = [System.Text.Encoding]::UTF8.GetString($buf, 0, $offset)
        $lines = $text -split "`r?`n"
        for ($i = $lines.Length - 1; $i -ge 0; $i--) {
            $trimmed = $lines[$i].Trim()
            if ($trimmed -ne "") {
                try {
                    $obj = $trimmed | ConvertFrom-Json
                    if ($obj.event -ne "summary") { return $false }
                    # A summary the metrics reader cannot parse is not a complete config.
                    return ($null -ne $obj.payload -and $null -ne $obj.payload.PSObject.Properties["realized_pnl_micro"])
                } catch {
                    return $false
                }
            }
        }
        return $false
    } finally {
        $fs.Dispose()
    }
}

function Get-ConfigDiskStatus {
    param(
        [string]$SweepDir,
        $Captures,
        [bool]$IsMultiCapture,
        [string]$Stem
    )
    $existingJsonl = [System.Collections.Generic.List[string]]::new()
    $existingLogs = [System.Collections.Generic.List[string]]::new()
    $validSummaryCount = 0
    $missingOrIncomplete = [System.Collections.Generic.List[string]]::new()

    foreach ($cap in $Captures) {
        if ($IsMultiCapture) {
            $capDir = Join-Path $SweepDir $cap.Stem
            $jPath = Join-Path $capDir "$Stem.jsonl"
            $lPath = Join-Path $capDir "$Stem.log"
        } else {
            $jPath = Join-Path $SweepDir "$Stem.jsonl"
            $lPath = Join-Path $SweepDir "$Stem.log"
        }
        $hasJ = Test-Path -LiteralPath $jPath -PathType Leaf
        $hasL = Test-Path -LiteralPath $lPath -PathType Leaf
        if ($hasJ) { $existingJsonl.Add($jPath) }
        if ($hasL) { $existingLogs.Add($lPath) }
        if ($hasJ -and (Test-JsonlHasSummary -Path $jPath)) {
            $validSummaryCount++
        } else {
            $missingOrIncomplete.Add($jPath)
        }
    }

    $status = if ($validSummaryCount -eq $Captures.Count) {
        "Complete"
    } elseif ($existingJsonl.Count -eq 0 -and $existingLogs.Count -eq 0) {
        "Pending"
    } else {
        "Partial"
    }

    return [PSCustomObject]@{
        Status              = $status
        ValidSummaryCount   = $validSummaryCount
        ExistingJsonlCount  = $existingJsonl.Count
        ExistingLogCount    = $existingLogs.Count
        ExistingLogs        = $existingLogs.ToArray()
        MissingOrIncomplete = $missingOrIncomplete.ToArray()
    }
}

function Invoke-CaptureReplayProcess {
    param(
        [string]$BinPath,
        [string[]]$CliArgs,
        [hashtable]$EnvOverrides,
        [string]$OutLog,
        [string]$WorkingDirectory,
        [string]$Label
    )
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $BinPath
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    if (-not [string]::IsNullOrWhiteSpace($WorkingDirectory)) {
        $psi.WorkingDirectory = $WorkingDirectory
    }
    foreach ($a in $CliArgs) {
        [void]$psi.ArgumentList.Add([string]$a)
    }
    foreach ($k in $EnvOverrides.Keys) {
        $psi.Environment[$k] = [string]$EnvOverrides[$k]
    }

    $proc = [System.Diagnostics.Process]::Start($psi)
    if ($null -eq $proc) {
        throw "Failed to launch process for $Label"
    }
    $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
    $stderrTask = $proc.StandardError.ReadToEndAsync()
    $proc.WaitForExit()
    [System.Threading.Tasks.Task]::WaitAll(@($stdoutTask, $stderrTask))

    $combined = $stdoutTask.Result + $stderrTask.Result
    [System.IO.File]::WriteAllText($OutLog, $combined, [System.Text.UTF8Encoding]::new($false))

    if ($proc.ExitCode -ne 0) {
        $tail = if (Test-Path -LiteralPath $OutLog) { (Get-Content -LiteralPath $OutLog -Tail 20) -join "`n" } else { "" }
        throw "Sweep run failed (exit=$($proc.ExitCode)) for $Label.`n$tail"
    }
}

function Read-CaptureJsonlMetrics {
    param(
        [string]$OutJsonl,
        $Cap,
        [int]$CapIdx,
        [uint64]$BaseSize,
        [uint64]$MaxCombinedBidMicro,
        [int]$WinColW,
        [string]$TblSep,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $allLines = @(Get-Content -LiteralPath $OutJsonl)
    if ($allLines.Count -eq 0) {
        throw "No events emitted in $OutJsonl"
    }
    $summaryLine = $allLines[$allLines.Count - 1]
    $summaryObj = $summaryLine | ConvertFrom-Json
    if ($summaryObj.event -ne "summary") {
        throw "Final JSONL row is not a summary event in $OutJsonl (found '$($summaryObj.event)')"
    }

    $payload = $summaryObj.payload
    $realized = [double]$payload.realized_pnl_micro / 1e6
    $unreal = [double]$payload.unrealized_pnl_micro / 1e6
    $grossPnl = $realized + $unreal
    $netPnl = [double]$payload.net_pnl_micro / 1e6
    $rebate = [double]$payload.estimated_rebate_micro / 1e6
    $netPlusReb = $netPnl + $rebate
    $pairs = [double]$payload.total_pairs_merged_micro / 1e6
    $fills = [int]$payload.fills_count
    $merges = [int]$payload.merges_count
    $rpm = [int]$payload.rpm_60s
    $mo1s = [double]$payload.markout_1s_bps
    $mo5s = [double]$payload.markout_5s_bps
    $settle = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("settlement_pnl_micro") -Scale 1e6 -DefaultValue 0.0
    $mergeNet = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("total_merge_gain_micro") -Scale 1e6
    $mergePos = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("positive_merge_gain_micro") -Scale 1e6
    $mergeNegLoss = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("negative_merge_loss_micro") -Scale 1e6
    $breakers = [int](Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("breaker_trips") -Scale 1.0 -DefaultValue 0.0)
    $flattens = [int](Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("flattens_executed") -Scale 1.0 -DefaultValue 0.0)
    $epochsDone = [int](Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("epochs_completed") -Scale 1.0 -DefaultValue ([double]$Cap.Windows))

    $qtyBought = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @(
        "total_shares_bought_micro",
        "shares_bought_micro",
        "total_bought_micro",
        "bought_shares_micro"
    ) -Scale 1e6

    $feesPaid = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @(
        "fees_paid_micro",
        "total_fees_micro",
        "estimated_fees_micro",
        "taker_fees_micro"
    ) -Scale 1e6
    if ([double]::IsNaN($feesPaid)) {
        $derivedFees = ($grossPnl + $rebate) - $netPlusReb
        $feesPaid = if ($derivedFees -gt 1e-6) { $derivedFees } else { 0.0 }
    }

    $volumeIn = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @(
        "volume_in_micro",
        "total_cost_micro",
        "committed_volume_micro",
        "buy_notional_micro",
        "total_spent_micro"
    ) -Scale 1e6
    $closeVolume = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @(
        "close_volume_micro",
        "total_proceeds_micro",
        "exit_volume_micro",
        "sell_and_merge_notional_micro",
        "returned_volume_micro"
    ) -Scale 1e6

    # Single-pass scan for window lifecycle events plus legacy BUY fill/flatten and merge fallbacks.
    $needQtyScan = [double]::IsNaN($qtyBought)
    $needVolScan = [double]::IsNaN($volumeIn)
    $needBuyScan = $needQtyScan -or $needVolScan
    $needMergeScan = [double]::IsNaN($mergePos) -or [double]::IsNaN($mergeNegLoss) -or [double]::IsNaN($mergeNet)
    $scannedBuyEvents = 0; $scannedQtyBoughtMicro = [decimal]0; $scannedVolInMicro = [decimal]0
    $scannedMergeEvents = 0; $scannedMergeNet = 0.0; $scannedMergePos = 0.0; $scannedMergeNegLoss = 0.0
    $winEventPnls0 = [System.Collections.Generic.List[double]]::new()
    $winEventPnls3 = [System.Collections.Generic.List[double]]::new()
    # Win rate divides by informative windows only. A window that filled less than
    # 0.5 shares has a cent-sized P&L, so its win/loss flag is noise.
    $winActivePnls0 = [System.Collections.Generic.List[double]]::new()
    $winBuyEvents = 0
    $winSharesBySlug = @{}
    $winSeenSlugs = @{}
    $winPrevRealized = 0.0
    $winPrevRebate = 0.0

    for ($li = 0; $li -lt ($allLines.Count - 1); $li++) {
        $evLine = $allLines[$li]
        if ($evLine -match '"event"\s*:\s*"(fill|flatten)"') {
            try {
                $bObj = $evLine | ConvertFrom-Json
                if ($bObj.event -in @("fill", "flatten")) {
                    $bP = $bObj.payload
                    if ($null -ne $bP -and [string]$bP.side -eq "BUY") {
                        $winBuyEvents++
                        $szRaw = Get-OptionalPayloadDouble -Payload $bP -CandidateKeys @("filled_shares_micro", "size_micro") -Scale 1.0
                        $pxRaw = Get-OptionalPayloadDouble -Payload $bP -CandidateKeys @("price_micro") -Scale 1.0
                        $bSlug = if ($null -ne $bP.PSObject.Properties["market_slug"]) { ([string]$bP.market_slug).ToLowerInvariant() } else { "" }
                        if ($bSlug -ne "" -and -not [double]::IsNaN($szRaw)) {
                            $prevSh = if ($winSharesBySlug.ContainsKey($bSlug)) { [double]$winSharesBySlug[$bSlug] } else { 0.0 }
                            $winSharesBySlug[$bSlug] = $prevSh + $szRaw
                        }
                        if ($needBuyScan -and -not [double]::IsNaN($szRaw) -and -not [double]::IsNaN($pxRaw)) {
                            $scannedBuyEvents++
                            $szMicro = [decimal][Math]::Round($szRaw)
                            $pxMicro = [decimal][Math]::Round($pxRaw)
                            $scannedQtyBoughtMicro += $szMicro
                            $scannedVolInMicro += [Math]::Floor(($szMicro * $pxMicro) / 1000000D)
                        }
                    }
                }
            } catch {}
        } elseif ($needMergeScan -and ($evLine -match '"event"\s*:\s*"merge"')) {
            try {
                $mObj = $evLine | ConvertFrom-Json
                if ($mObj.event -eq "merge") {
                    $scannedMergeEvents++
                    $mGain = [double]$mObj.payload.realized_gain_micro / 1e6
                    $scannedMergeNet += $mGain
                    if ($mGain -ge 0.0) { $scannedMergePos += $mGain } else { $scannedMergeNegLoss += (-$mGain) }
                }
            } catch {}
        } elseif ($evLine -match '"event"\s*:\s*"(window_end|window_summary|window_settled|epoch_rollover)"') {
            try {
                $evObj = $evLine | ConvertFrom-Json
                $evP = $evObj.payload
                if ($evObj.event -eq "window_end" -and $null -ne $evP.PSObject.Properties["complete"] -and $evP.complete -eq $false) {
                    continue
                }
                $wSlug = $null
                foreach ($slugKey in @("expired_slug", "market_slug", "window_slug", "slug")) {
                    if ($null -eq $evP.PSObject.Properties[$slugKey]) { continue }
                    $slugVal = $evP.$slugKey
                    if ($null -ne $slugVal -and ([string]$slugVal) -ne "") { $wSlug = ([string]$slugVal).ToLowerInvariant(); break }
                }
                if ($null -eq $wSlug -or -not $winSeenSlugs.ContainsKey($wSlug)) {
                    if ($evObj.event -eq "epoch_rollover") {
                        $cumReal = Get-OptionalPayloadDouble -Payload $evP -CandidateKeys @("total_realized_pnl_micro") -Scale 1e6 -DefaultValue ([double]::NaN)
                        $cumReb = Get-OptionalPayloadDouble -Payload $evP -CandidateKeys @("estimated_rebate_micro", "rebate_micro") -Scale 1e6 -DefaultValue ([double]::NaN)
                        $wSettle = Get-OptionalPayloadDouble -Payload $evP -CandidateKeys @("settlement_pnl_delta_micro") -Scale 1e6 -DefaultValue 0.0
                        $wNet = if ([double]::IsNaN($cumReal)) { $wSettle } else { $cumReal - $winPrevRealized }
                        if (-not [double]::IsNaN($cumReal)) { $winPrevRealized = $cumReal }
                        $wReb = if ([double]::IsNaN($cumReb)) { 0.0 } else { $cumReb - $winPrevRebate }
                        if (-not [double]::IsNaN($cumReb)) { $winPrevRebate = $cumReb }
                    } else {
                        $wNet = Get-OptionalPayloadDouble -Payload $evP -CandidateKeys @("net_pnl_micro", "window_net_pnl_micro", "realized_pnl_micro", "settlement_pnl_delta_micro") -Scale 1e6 -DefaultValue 0.0
                        $wReb = Get-OptionalPayloadDouble -Payload $evP -CandidateKeys @("estimated_rebate_micro", "rebate_micro") -Scale 1e6 -DefaultValue 0.0
                        if ([double]::IsNaN($wReb)) { $wReb = 0.0 }
                    }
                    $winEventPnls0.Add($wNet)
                    $winEventPnls3.Add($wNet + $wReb)
                    # $winSharesBySlug holds micro-shares. 500000 micro = 0.5 shares.
                    $wSharesMicro = if ($null -ne $wSlug -and $winSharesBySlug.ContainsKey($wSlug)) { [double]$winSharesBySlug[$wSlug] } else { 0.0 }
                    if (($wSharesMicro / 1e6) -ge 0.5) { $winActivePnls0.Add($wNet) }
                    if ($null -ne $wSlug) { $winSeenSlugs[$wSlug] = $true }
                }
            } catch {}
        }
    }

    if ([double]::IsNaN($qtyBought)) {
        if ($scannedBuyEvents -gt 0 -or ($fills -eq 0 -and $flattens -eq 0)) {
            $qtyBought = [double]$scannedQtyBoughtMicro / 1e6
        } else {
            $upBought = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("up_shares_bought_micro", "yes_shares_bought_micro") -Scale 1e6 -DefaultValue 0.0
            $dnBought = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("dn_shares_bought_micro", "down_shares_bought_micro", "no_shares_bought_micro") -Scale 1e6 -DefaultValue 0.0
            $qtyBought = if (($upBought + $dnBought) -gt 0.0) { $upBought + $dnBought } else { [double]$fills * [double]$BaseSize }
        }
    }
    if ([double]::IsNaN($volumeIn)) {
        if ($scannedBuyEvents -gt 0 -or ($fills -eq 0 -and $flattens -eq 0)) {
            $volumeIn = [double]$scannedVolInMicro / 1e6
        } else {
            $avgEntryPx = [Math]::Min(0.50, ($MaxCombinedBidMicro / 2e6))
            $volumeIn = [Math]::Max(0.0, $qtyBought * $avgEntryPx)
        }
    }
    if ([double]::IsNaN($closeVolume)) {
        $closeVolume = [Math]::Max(0.0, $volumeIn + $grossPnl)
    }
    # Only trust the event scan when it accounts for every merge the summary reports: a partial
    # scan understates negative merges and would understate the Drag/Tail statistic.
    if (($merges -eq 0) -or ($scannedMergeEvents -gt 0 -and $scannedMergeEvents -eq $merges)) {
        if ([double]::IsNaN($mergeNet)) { $mergeNet = $scannedMergeNet }
        if ([double]::IsNaN($mergePos)) { $mergePos = $scannedMergePos }
        if ([double]::IsNaN($mergeNegLoss)) { $mergeNegLoss = $scannedMergeNegLoss }
    }

    $grossPct = if ($volumeIn -gt 1e-6) { ($closeVolume / $volumeIn) - 1.0 } else { [double]::NaN }
    $net0Pct = if ($volumeIn -gt 1e-6) { $netPnl / $volumeIn } else { [double]::NaN }
    $finalNetUsd = $netPlusReb
    $netPct = if ($volumeIn -gt 1e-6) { $finalNetUsd / $volumeIn } else { [double]::NaN }

    $winPctCap = [double]::NaN
    $winWonCap = 0
    $winTotalCap = 0
    $winWindowsCount = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("winning_windows", "positive_windows") -Scale 1.0
    $totWindowsPayload = Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("windows_count", "total_windows") -Scale 1.0 -DefaultValue ([double]$Cap.Windows)
    # Prefer the informative-window series. A capture with no BUY fills at all is
    # still linkable: every window is simply inactive, so its win rate is a dash.
    # Legacy captures whose fills carry no market slug keep the old all-windows
    # denominator, because their shares cannot be split per window.
    $winSharesLinkable = ($winSharesBySlug.Count -gt 0) -or
        ($winBuyEvents -eq 0 -and $winEventPnls0.Count -gt 0)
    if ($winSharesLinkable) {
        $winTotalCap = $winActivePnls0.Count
        $winWonCap = @($winActivePnls0 | Where-Object { $_ -gt 0.0 }).Count
        if ($winTotalCap -gt 0) { $winPctCap = ($winWonCap / $winTotalCap) * 100.0 }
    } elseif ($winEventPnls0.Count -gt 0) {
        $winTotalCap = $winEventPnls0.Count
        $winWonCap = @($winEventPnls0 | Where-Object { $_ -gt 0.0 }).Count
        $winPctCap = ($winWonCap / $winTotalCap) * 100.0
    } elseif (-not [double]::IsNaN($winWindowsCount) -and $totWindowsPayload -gt 0) {
        $winTotalCap = [int]$totWindowsPayload
        $winWonCap = [int]$winWindowsCount
        $winPctCap = ($winWonCap / $winTotalCap) * 100.0
    }
    $capWindowNets0 = @($winEventPnls0.ToArray())
    $capWindowNets3 = @($winEventPnls3.ToArray())

    $idxCell      = Format-ColorText -Text ("{0,2}" -f ($CapIdx + 1)) -Code $AnsiCyan
    $winCell      = ("{0}" -f $Cap.Windows).PadLeft($WinColW)
    $volInCell    = ("`${0:F2}" -f $volumeIn).PadLeft(9)
    $pairsCell    = ("{0:F2}" -f $pairs).PadLeft(7)
    $closeVolCell = ("`${0:F2}" -f $closeVolume).PadLeft(9)
    $winRateCell  = Format-WinRateCell -Pct $winPctCap -Width 5 -Bold $false -Culture $Culture
    $grossCell    = Format-SignedPnlWithPctCell -Value $grossPnl -Pct $grossPct -Width 18 -Bold $false -IncludeDollar $true -Decimals 2 -Culture $Culture
    $feesCell     = Format-FeeCell -FeePaidPositive $feesPaid -Width 8 -Bold $false -IncludeDollar $true -Decimals 2 -Culture $Culture
    $net0Cell     = Format-SignedPnlWithPctCell -Value $netPnl -Pct $net0Pct -Width 18 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture
    $rebateCell   = Format-RebateCell -Value $rebate -Width 11 -Bold $false -IncludeDollar $true -Decimals 2 -Culture $Culture
    $netCell      = Format-SignedPnlWithPctCell -Value $finalNetUsd -Pct $netPct -Width 18 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture

    $rowText = "  {0}{1}{2}{1}{3}{1}{4}{1}{5}{1}{6}{1}{7}{1}{8}{1}{9}{1}{10}{1}{11}" -f `
        $idxCell, $TblSep, $winCell, $volInCell, $pairsCell, $closeVolCell, $winRateCell, $grossCell, $feesCell, $net0Cell, $rebateCell, $netCell

    $capRun = [PSCustomObject]@{
        CaptureName     = $Cap.Name
        CaptureStem     = $Cap.Stem
        Windows         = $Cap.Windows
        SampleWindows   = $(if ([double]::IsNaN($totWindowsPayload) -or $totWindowsPayload -le 0) { [int]$Cap.Windows } else { [int]$totWindowsPayload })
        Fills           = $fills
        Merges          = $merges
        QuantityNum     = $qtyBought
        PairsNum        = $pairs
        WinPctNum       = $winPctCap
        WinWonNum       = $winWonCap
        WinTotalNum     = $winTotalCap
        VolumeInNum     = $volumeIn
        CloseVolumeNum  = $closeVolume
        RealizedNum     = $realized
        UnrealNum       = $unreal
        GrossPnlNum     = $grossPnl
        NetPnLNum       = $netPnl
        RebateNum       = $rebate
        FeesNum         = $feesPaid
        NetPlusRebNum   = $netPlusReb
        SettlementNum   = $settle
        MergeNetNum     = $mergeNet
        MergePosNum     = $mergePos
        MergeNegLossNum = $mergeNegLoss
        Breakers        = $breakers
        Flattens        = $flattens
        EpochsDone      = $epochsDone
        RPM             = $rpm
        MO1sNum         = $mo1s
        MO5sNum         = $mo5s
        WindowNets      = $capWindowNets0
        WindowNets3     = $capWindowNets3
        WindowCount     = $capWindowNets0.Count
        EndBankrollUsd  = $(if ($null -ne $payload) { Get-OptionalPayloadDouble -Payload $payload -CandidateKeys @("kelly_final_bankroll_micro") -Scale 1e6 -DefaultValue ([double]::NaN) } else { [double]::NaN })
    }

    return [PSCustomObject]@{
        RowText = $rowText
        CapRun  = $capRun
    }
}

function Complete-ConfigRunAggregation {
    param(
        $Spec,
        $CapRuns,
        [double]$CfgElapsedSec,
        [int]$TotalWindows,
        [bool]$IsMultiCapture,
        [int]$CaptureCount,
        [int]$WinColW,
        [string]$TblSep,
        [string]$TblDash,
        [double]$AllocatedCapital = [double]::NaN,
        [System.Globalization.CultureInfo]$Culture = [System.Globalization.CultureInfo]::InvariantCulture
    )
    $sumFills = 0
    $sumWindows = 0
    $sumMerges = 0
    $sumQty = 0.0
    $sumPairs = 0.0
    $sumVolIn = 0.0
    $sumCloseVol = 0.0
    $sumRealized = 0.0
    $sumUnreal = 0.0
    $sumGrossPnl = 0.0
    $sumNetPnl = 0.0
    $sumRebate = 0.0
    $sumFeesPaid = 0.0
    $sumSettlement = 0.0
    $sumMergeNet = 0.0
    $sumMergePos = 0.0
    $sumMergeNegLoss = 0.0
    $sumBreakers = 0
    $sumFlattens = 0
    $sumEpochs = 0
    $maxRpm = 0
    $weightedMo1s = 0.0
    $weightedMo5s = 0.0
    $sumWinWon = 0
    $sumWinTotal = 0
    $endBankrollUsd = [double]::NaN

    foreach ($c in $CapRuns) {
        if ($null -ne $c.PSObject.Properties["EndBankrollUsd"] -and -not [double]::IsNaN([double]$c.EndBankrollUsd)) {
            $endBankrollUsd = [double]$c.EndBankrollUsd
        }
        $sumWindows += if ($null -ne $c.PSObject.Properties["SampleWindows"]) { [int]$c.SampleWindows } else { [int]$c.Windows }
        $sumFills += $c.Fills
        $sumMerges += $c.Merges
        $sumQty += $c.QuantityNum
        $sumPairs += $c.PairsNum
        $sumVolIn += $c.VolumeInNum
        $sumCloseVol += $c.CloseVolumeNum
        $sumRealized += $c.RealizedNum
        $sumUnreal += $c.UnrealNum
        $sumGrossPnl += $c.GrossPnlNum
        $sumNetPnl += $c.NetPnLNum
        $sumRebate += $c.RebateNum
        $sumFeesPaid += $c.FeesNum
        $sumSettlement += $c.SettlementNum
        $sumMergeNet += $c.MergeNetNum
        $sumMergePos += $c.MergePosNum
        $sumMergeNegLoss += $c.MergeNegLossNum
        $sumBreakers += $c.Breakers
        $sumFlattens += $c.Flattens
        $sumEpochs += $c.EpochsDone
        if ($c.RPM -gt $maxRpm) { $maxRpm = $c.RPM }
        $weightedMo1s += ($c.Fills * $c.MO1sNum)
        $weightedMo5s += ($c.Fills * $c.MO5sNum)
        $sumWinWon += [int]$c.WinWonNum
        $sumWinTotal += [int]$c.WinTotalNum
    }

    $allWindowNets0 = [System.Collections.Generic.List[double]]::new()
    $allWindowNets3 = [System.Collections.Generic.List[double]]::new()
    foreach ($c in $CapRuns) {
        if ($null -ne $c.WindowNets) { foreach ($wn in $c.WindowNets) { $allWindowNets0.Add([double]$wn) } }
        if ($null -ne $c.WindowNets3) { foreach ($wn in $c.WindowNets3) { $allWindowNets3.Add([double]$wn) } }
    }
    $surv0 = Get-SurvivalInputs -CapRuns $CapRuns -TotalWindows $TotalWindows -IsMultiCapture $IsMultiCapture -CaptureCount $CaptureCount -SumVolIn $sumVolIn -SumGross $sumGrossPnl -SumSettle $sumSettlement -SumUnreal $sumUnreal -WindowNets $allWindowNets0.ToArray() -FallbackProp "NetPnLNum" -AllocatedCapital $AllocatedCapital -SumMergeNet $sumMergeNet -SumMergePos $sumMergePos -SumMergeNegLoss $sumMergeNegLoss
    $surv3 = Get-SurvivalInputs -CapRuns $CapRuns -TotalWindows $TotalWindows -IsMultiCapture $IsMultiCapture -CaptureCount $CaptureCount -SumVolIn $sumVolIn -SumGross $sumGrossPnl -SumSettle $sumSettlement -SumUnreal $sumUnreal -WindowNets $allWindowNets3.ToArray() -FallbackProp "NetPlusRebNum" -AllocatedCapital $AllocatedCapital -SumMergeNet $sumMergeNet -SumMergePos $sumMergePos -SumMergeNegLoss $sumMergeNegLoss
    $isNet = $surv0.IS; $oosNet = $surv0.OOS; $retainPct = $surv0.Retain; $maxDDPct = $surv0.MaxDD; $dragPct = $surv0.Drag; $tailDragPct = $surv0.TailDrag
    $isWinCount = $surv0.ISWin; $oosWinCount = $surv0.OOSWin

    $sumNetPlusReb = $sumNetPnl + $sumRebate
    $sumGrossPct = if ($sumVolIn -gt 1e-6) { ($sumCloseVol / $sumVolIn) - 1.0 } else { [double]::NaN }
    $sumNet0Pct = if ($sumVolIn -gt 1e-6) { $sumNetPnl / $sumVolIn } else { [double]::NaN }
    $sumNetPct = if ($sumVolIn -gt 1e-6) { $sumNetPlusReb / $sumVolIn } else { [double]::NaN }
    $winRatePct = if ($sumWinTotal -gt 0) { ($sumWinWon / $sumWinTotal) * 100.0 } else { [double]::NaN }

    $subIdxCell      = Format-ColorText -Text " Σ" -Code $AnsiBoldCyan
    $subWinCell      = Format-ColorText -Text ("SUBTOTAL {0}w" -f $TotalWindows).PadLeft($WinColW) -Code $AnsiBoldCyan
    $subVolInCell    = Format-ColorText -Text ("`${0:F2}" -f $sumVolIn).PadLeft(9) -Code $AnsiBoldWhite
    $subPairsCell    = Format-ColorText -Text ("{0:F2}" -f $sumPairs).PadLeft(7) -Code $AnsiBoldWhite
    $subCloseVolCell = Format-ColorText -Text ("`${0:F2}" -f $sumCloseVol).PadLeft(9) -Code $AnsiBoldWhite
    $subWinRateCell  = Format-WinRateCell -Pct $winRatePct -Width 5 -Bold $true -Culture $Culture
    $subGrossCell    = Format-SignedPnlWithPctCell -Value $sumGrossPnl -Pct $sumGrossPct -Width 18 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture
    $subFeesCell     = Format-FeeCell -FeePaidPositive $sumFeesPaid -Width 8 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture
    $subNet0Cell     = Format-SignedPnlWithPctCell -Value $sumNetPnl -Pct $sumNet0Pct -Width 18 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture
    $subRebateCell   = Format-RebateCell -Value $sumRebate -Width 11 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture
    $subNetCell      = Format-SignedPnlWithPctCell -Value $sumNetPlusReb -Pct $sumNetPct -Width 18 -Bold $true -IncludeDollar $true -Decimals 2 -Culture $Culture

    $footerLines = @(
        (Format-ColorText -Text $TblDash -Code $AnsiGray),
        ("  {0}{1}{2}{1}{3}{1}{4}{1}{5}{1}{6}{1}{7}{1}{8}{1}{9}{1}{10}{1}{11}" -f `
            $subIdxCell, $TblSep, $subWinCell, $subVolInCell, $subPairsCell, $subCloseVolCell, $subWinRateCell, $subGrossCell, $subFeesCell, $subNet0Cell, $subRebateCell, $subNetCell)
    )

    $qtyPlain = if ([Math]::Abs($sumQty - [Math]::Round($sumQty)) -lt 1e-6) {
        [Math]::Round($sumQty).ToString("0", $Culture)
    } else {
        $sumQty.ToString("F2", $Culture)
    }
    $grossSign = if ($sumGrossPnl -gt 1e-9) { "+" } elseif ($sumGrossPnl -lt -1e-9) { "-" } else { "+" }
    $grossPctStr = if ([double]::IsNaN($sumGrossPct) -or [double]::IsInfinity($sumGrossPct)) { "n/a" } else { $sumGrossPct.ToString("+0.00%;-0.00%;+0.00%", $Culture) }
    $grossPlain = ("{0}`${1} ({2})" -f $grossSign, [Math]::Abs($sumGrossPnl).ToString("0.00", $Culture), $grossPctStr)
    $net0Sign = if ($sumNetPnl -gt 1e-9) { "+" } elseif ($sumNetPnl -lt -1e-9) { "-" } else { "+" }
    $net0PctStr = if ([double]::IsNaN($sumNet0Pct) -or [double]::IsInfinity($sumNet0Pct)) { "n/a" } else { $sumNet0Pct.ToString("+0.00%;-0.00%;+0.00%", $Culture) }
    $net0Plain = ("{0}`${1} ({2})" -f $net0Sign, [Math]::Abs($sumNetPnl).ToString("0.00", $Culture), $net0PctStr)
    $netSign = if ($sumNetPlusReb -gt 1e-9) { "+" } elseif ($sumNetPlusReb -lt -1e-9) { "-" } else { "+" }
    $netPctStr = if ([double]::IsNaN($sumNetPct) -or [double]::IsInfinity($sumNetPct)) { "n/a" } else { $sumNetPct.ToString("+0.00%;-0.00%;+0.00%", $Culture) }
    $netPlusRebPlain = ("{0}`${1} ({2})" -f $netSign, [Math]::Abs($sumNetPlusReb).ToString("0.00", $Culture), $netPctStr)
    $rebateSign = if ($sumRebate -ge 0.0) { "+" } else { "-" }
    $rebatePlain = ("{0}`${1}" -f $rebateSign, [Math]::Abs($sumRebate).ToString("0.00", $Culture))
    $feesPlain = ("-`$" + [Math]::Abs($sumFeesPaid).ToString("0.00", $Culture))

    $resultObj = [PSCustomObject]@{
        ConfigIndex    = $Spec.Index
        ConfigId       = ("#{0}/{1}" -f $Spec.Index, $Spec.Total)
        Gamma          = $Spec.GammaStr
        VarSpr         = $Spec.VarStr
        MinT           = $Spec.MinTicks
        XTick          = $Spec.CrossLossDisplay
        XTickRaw       = [string]$Spec.CrossLoss
        MaxP           = $Spec.EntryProb
        MaxPx          = $Spec.EntryPriceDisplay
        MaxPxRaw       = [string]$Spec.EntryPrice
        LLTh           = $Spec.LLThreshDisplay
        LLThRaw        = [string]$Spec.LLThresh
        LLWin          = $Spec.LLWin
        LLCd           = $Spec.LLCd
        LLDir          = $Spec.LLDir
        HSkew          = $Spec.HedgeSkewStr
        T1Cap          = $Spec.CapT1
        T1Trig         = $Spec.T1TrigDisplay
        T1TrigRaw      = [string]$Spec.T1Trig
        EntryDelay     = $Spec.EntryDelayDisplay
        EntryDelayRaw  = [string]$Spec.EntryDelay
        EntryCut       = $Spec.EntryCutDisplay
        EntryCutRaw    = [string]$Spec.EntryCutoff
        FeeFloor       = $Spec.FeeFloor
        Hyst           = $Spec.HystStr
        ToxicSpr       = $Spec.ToxicSprDisplay
        ToxicSprRaw    = [string]$Spec.ToxicSpr
        ToxicUsd       = $Spec.ToxicUsdDisplay
        ToxicUsdRaw    = [string]$Spec.ToxicUsd
        ToxicWin       = $Spec.ToxicWin
        AdmitCxl       = $Spec.AdmitCxl
        ToxicTol       = $Spec.ToxicTolDisplay
        ToxicTolRaw    = [string]$Spec.ToxicTol
        Leg1Cap        = $Spec.Leg1CapDisplay
        Leg1CapRaw     = [string]$Spec.Leg1Cap
        Leg2Edge       = $Spec.Leg2EdgeDisplay
        Leg2EdgeRaw    = [string]$Spec.Leg2Edge
        Leg2Mode       = $Spec.Leg2Mode
        Leg2Tau        = $Spec.Leg2TauDisplay
        Leg2TauRaw     = [string]$Spec.Leg2Tau
        ElapsedSec     = $CfgElapsedSec
        Time           = ("{0:F2}s" -f $CfgElapsedSec)
        QuantityNum    = $sumQty
        FillsNum       = $sumFills
        WindowsNum     = $(if ($sumWindows -gt 0) { $sumWindows } else { $TotalWindows })
        Quantity       = $qtyPlain
        PairsNum       = $sumPairs
        Pairs          = $sumPairs.ToString("F2", $Culture)
        VolumeInNum    = $sumVolIn
        VolumeIn       = ("`$" + $sumVolIn.ToString("F2", $Culture))
        CloseVolumeNum = $sumCloseVol
        CloseVol       = ("`$" + $sumCloseVol.ToString("F2", $Culture))
        GrossPnlNum    = $sumGrossPnl
        GrossPnl       = $grossPlain
        GrossPctNum    = $sumGrossPct
        NetPnLNum      = $sumNetPnl
        Net0Plain      = $net0Plain
        Net0PctNum     = $sumNet0Pct
        RebateNum      = $sumRebate
        Rebate         = $rebatePlain
        FeesNum        = $sumFeesPaid
        Fees           = $feesPlain
        NetPlusRebNum  = $sumNetPlusReb
        NetPlusReb     = $netPlusRebPlain
        NetPctNum      = $sumNetPct
        WinRatePct     = $winRatePct
        WinRate        = if ([double]::IsNaN($winRatePct)) { 'n/a' } else { ("{0:F0}%" -f $winRatePct) }
        WinWonNum      = $sumWinWon
        WinTotalNum    = $sumWinTotal
        ISNum          = $isNet
        OOSNum         = $oosNet
        RetainNum      = $retainPct
        MaxDDNum       = $maxDDPct
        OOSP10Num      = $surv0.OOSP10
        ChronOOSNum    = $surv0.ChronOOS
        ChronISNum     = $surv0.ChronIS
        ChronRetainNum = $surv0.ChronRetain
        SplitMethod    = $surv0.SplitMethod
        DragNum        = $dragPct
        TailDragNum    = $tailDragPct
        NbrNum         = [double]::NaN
        MIN_WIN_N      = "N/A"
        IS_NET_0_USD   = "N/A"
        OOS_NET_0_USD  = "N/A"
        CHRON_RET_PCT  = "N/A"
        MAX_DD_PCT     = "N/A"
        NBR_PCT        = "N/A"
        Verdict        = "N/A"
        ISNum3         = $surv3.IS
        OOSNum3        = $surv3.OOS
        RetainNum3     = $surv3.Retain
        MaxDDNum3      = $surv3.MaxDD
        OOSP10Num3     = $surv3.OOSP10
        ChronOOSNum3   = $surv3.ChronOOS
        ChronISNum3    = $surv3.ChronIS
        ChronRetainNum3 = $surv3.ChronRetain
        NbrNum3        = [double]::NaN
        MIN_WIN_N_3    = "N/A"
        IS_NET_0_USD_3 = "N/A"
        OOS_NET_0_USD_3 = "N/A"
        CHRON_RET_PCT_3 = "N/A"
        MAX_DD_PCT_3   = "N/A"
        NBR_PCT_3      = "N/A"
        Verdict3       = "N/A"
        ISWindows      = $isWinCount
        OOSWindows     = $oosWinCount
        SettleNum      = $sumSettlement
        Bankroll       = $(if ($null -ne $Spec.PSObject.Properties["BankrollDisplay"]) { [string]$Spec.BankrollDisplay } else { "off" })
        BankrollRaw    = $(if ($null -ne $Spec.PSObject.Properties["Bankroll"] -and [string]$Spec.Bankroll -ne "off") { [string]$Spec.BankrollUsd } else { "off" })
        KellyFrac      = $(if ($null -ne $Spec.PSObject.Properties["KellyFracDisplay"]) { [string]$Spec.KellyFracDisplay } else { "off" })
        KellyFracRaw   = $(if ($null -ne $Spec.PSObject.Properties["KellyFracStr"]) { [string]$Spec.KellyFracStr } else { "off" })
        EndEquityNum   = $endBankrollUsd
        EndEquity      = $(if ([double]::IsNaN($endBankrollUsd)) { "n/a" } else { ("`$" + $endBankrollUsd.ToString("F2", $Culture)) })
    }

    return [PSCustomObject]@{
        Result      = $resultObj
        FooterLines = $footerLines
    }
}

function Resolve-BankrollSpec {
    param([string]$Raw)
    $trimmed = if ($null -eq $Raw) { "" } else { $Raw.Trim() }
    if ($trimmed.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $trimmed.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) {
        return [PSCustomObject]@{ Label = "off"; Usd = [uint64]0 }
    }
    if ($trimmed.Equals("small", [System.StringComparison]::OrdinalIgnoreCase)) {
        return [PSCustomObject]@{ Label = "small"; Usd = [uint64]100 }
    }
    if ($trimmed.Equals("medium", [System.StringComparison]::OrdinalIgnoreCase)) {
        return [PSCustomObject]@{ Label = "medium"; Usd = [uint64]500 }
    }
    if ($trimmed.Equals("large", [System.StringComparison]::OrdinalIgnoreCase)) {
        return [PSCustomObject]@{ Label = "large"; Usd = [uint64]1000 }
    }
    $usd = [uint64]0
    if (-not [uint64]::TryParse($trimmed, [System.Globalization.NumberStyles]::None, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$usd) -or $usd -eq 0 -or $usd -gt 1000000) {
        throw "Invalid Bankrolls entry '$Raw' (expected 'off', 'small', 'medium', 'large', or integer USD in 1..=1000000)"
    }
    return [PSCustomObject]@{ Label = $usd.ToString([System.Globalization.CultureInfo]::InvariantCulture); Usd = $usd }
}

function Format-BankrollDisplay {
    param($Spec)
    if ($null -eq $Spec -or $Spec.Label -eq "off") { return "off" }
    if ($Spec.Label -in @("small", "medium", "large")) {
        return ("{0} (`${1})" -f $Spec.Label, $Spec.Usd)
    }
    return ("`${0}" -f $Spec.Usd)
}

# ---------------------------------------------------------------------------
# Parameter Parsing & Validation
# ---------------------------------------------------------------------------
if ($Workers -lt 1) {
    throw "Workers must be >= 1 (got $Workers)"
}
if (-not [string]::IsNullOrWhiteSpace($OutputDir) -and -not [string]::IsNullOrWhiteSpace($ResumeDir)) {
    throw "Pass at most one of -OutputDir or -ResumeDir"
}
$inv = [System.Globalization.CultureInfo]::InvariantCulture
$defaultsPath = Join-Path (Split-Path -Parent $PSScriptRoot) "DEFAULTS.json"
if (-not (Test-Path -LiteralPath $defaultsPath -PathType Leaf)) {
    throw "Required DEFAULTS.json not found at $defaultsPath"
}
$rootDefaults = Get-Content -LiteralPath $defaultsPath -Raw | ConvertFrom-Json
$engDef = $rootDefaults.engine
$simDef = $rootDefaults.simulation

$defaultGammaStr = ([double]$engDef.gamma).ToString("R", $inv)
$defaultVarStr = ([bool]$engDef.include_variance_spread).ToString().ToLowerInvariant()
$defaultMinTicksStr = ([uint64]$engDef.min_spread_ticks).ToString($inv)
$defaultCrossLossStr = if ($null -eq $engDef.max_cross_tick_loss_micro) { "off" } else { ([uint64]$engDef.max_cross_tick_loss_micro).ToString($inv) }
$defaultEntryProbStr = if ($null -eq $engDef.max_entry_prob) { "off" } else { ([double]$engDef.max_entry_prob).ToString("R", $inv) }
$defaultEntryPriceStr = if ($null -eq $engDef.max_entry_price) { "off" } else { ([double]$engDef.max_entry_price).ToString("R", $inv) }
$defaultEntryPriceNum = if ($null -eq $engDef.max_entry_price) { [double]::NaN } else { [double]$engDef.max_entry_price }
$defaultLLThreshNum = [double]$engDef.lead_lag_cancel_threshold
$defaultLLThreshStr = $defaultLLThreshNum.ToString("R", $inv)
$defaultLLWinNum = [uint64]$engDef.lead_lag_window_ms
$defaultLLWinStr = $defaultLLWinNum.ToString($inv)
$defaultLLCdNum = [uint64]$engDef.lead_lag_cooldown_ms
$defaultLLCdStr = $defaultLLCdNum.ToString($inv)
$defaultLLDirStr = ([bool]$engDef.lead_lag_directional).ToString().ToLowerInvariant()
$defaultHedgeSkewNum = [double]$engDef.hedge_skew_mult
$defaultHedgeSkewStr = $defaultHedgeSkewNum.ToString("R", $inv)
$defaultCapTier1Str = ([bool]$engDef.cap_tier1_reducing_to_delta).ToString().ToLowerInvariant()
$t1TrigProp = $engDef.PSObject.Properties["tier1_hedge_trigger_price"]
$defaultT1TrigStr = if ($null -eq $t1TrigProp -or $null -eq $t1TrigProp.Value) { "off" } else { ([double]$t1TrigProp.Value).ToString("R", $inv) }
$delayProp = $engDef.PSObject.Properties["entry_open_delay_secs"]
$defaultEntryDelayNum = if ($null -eq $delayProp -or $null -eq $delayProp.Value) { [uint64]0 } else { [uint64]$delayProp.Value }
$defaultEntryDelayStr = $defaultEntryDelayNum.ToString($inv)
$cutoffProp = $engDef.PSObject.Properties["entry_cutoff_secs"]
$defaultEntryCutoffStr = if ($null -eq $cutoffProp -or $null -eq $cutoffProp.Value) { "off" } else { ([uint64]$cutoffProp.Value).ToString($inv) }
$feeFloorProp = $engDef.PSObject.Properties["enforce_fee_floor"]
$defaultFeeFloorStr = if ($null -eq $feeFloorProp -or $null -eq $feeFloorProp.Value) { "false" } else { ([bool]$feeFloorProp.Value).ToString().ToLowerInvariant() }
$hystProp = $engDef.PSObject.Properties["hysteresis_tick_buffer"]
$defaultHystNum = if ($null -eq $hystProp -or $null -eq $hystProp.Value) { 0.25 } else { [double]$hystProp.Value }
$defaultHystStr = $defaultHystNum.ToString("R", $inv)

$behProp = $rootDefaults.PSObject.Properties["behaviors"]
$behDef = if ($null -ne $behProp) { $behProp.Value } else { $null }
$defaultToxicSprStr = if ($null -ne $behDef -and $null -ne $behDef.toxic_entry_spread_micro) { ([uint64]$behDef.toxic_entry_spread_micro).ToString($inv) } else { "off" }
$defaultToxicUsdStr = if ($null -ne $behDef -and $null -ne $behDef.toxic_entry_usd_flow_micro) { ([uint64]$behDef.toxic_entry_usd_flow_micro).ToString($inv) } else { "off" }
$defaultToxicWinNum = if ($null -ne $behDef -and $null -ne $behDef.toxic_entry_flow_window_ms) { [uint64]$behDef.toxic_entry_flow_window_ms } else { [uint64]5000 }
$defaultToxicWinStr = $defaultToxicWinNum.ToString($inv)
$defaultAdmitCxlStr = if ($null -ne $behDef -and $null -ne $behDef.admit_cancel_orders) { ([bool]$behDef.admit_cancel_orders).ToString().ToLowerInvariant() } else { "false" }
$defaultToxicTolNum = if ($null -ne $behDef -and $null -ne $behDef.toxic_entry_flat_tol_micro) { [uint64]$behDef.toxic_entry_flat_tol_micro } else { [uint64]0 }
$defaultToxicTolStr = $defaultToxicTolNum.ToString($inv)
$defaultLeg1CapStr = if ($null -ne $behDef -and $null -ne $behDef.leg1_max_notional_micro) { ([uint64]$behDef.leg1_max_notional_micro).ToString($inv) } else { "off" }
$defaultLeg2EdgeStr = if ($null -ne $behDef -and $null -ne $behDef.leg2_profit_cross_min_edge_micro) { ([uint64]$behDef.leg2_profit_cross_min_edge_micro).ToString($inv) } else { "off" }
$defaultLeg2ModeStr = if ($null -ne $behDef -and $null -ne $behDef.leg2_profit_cross_mode) { ([string]$behDef.leg2_profit_cross_mode).ToLowerInvariant() } else { "on-crosses-book" }
$defaultLeg2TauStr = if ($null -ne $behDef -and $null -ne $behDef.leg2_profit_cross_max_tau_secs) { ([uint64]$behDef.leg2_profit_cross_max_tau_secs).ToString($inv) } else { "off" }

if ($Gammas.Count -eq 0) { $Gammas = @($defaultGammaStr) }
if ($VarianceSpreads.Count -eq 0) { $VarianceSpreads = @($defaultVarStr) }
if ($MinSpreadTicks.Count -eq 0) { $MinSpreadTicks = @($defaultMinTicksStr) }
if ($MaxCrossTickLossMicros.Count -eq 0) { $MaxCrossTickLossMicros = @($defaultCrossLossStr) }
if ($MaxEntryProbs.Count -eq 0) { $MaxEntryProbs = @($defaultEntryProbStr) }
if ($MaxEntryPrices.Count -eq 0) { $MaxEntryPrices = @($defaultEntryPriceStr) }
if ($LeadLagThresholds.Count -eq 0) { $LeadLagThresholds = @($defaultLLThreshStr) }
if ($LeadLagWindows.Count -eq 0) { $LeadLagWindows = @($defaultLLWinStr) }
if ($LeadLagCooldowns.Count -eq 0) { $LeadLagCooldowns = @($defaultLLCdStr) }
if ($LeadLagDirectionals.Count -eq 0) { $LeadLagDirectionals = @($defaultLLDirStr) }
if ($HedgeSkewMults.Count -eq 0) { $HedgeSkewMults = @($defaultHedgeSkewStr) }
if ($CapTier1Hedges.Count -eq 0) { $CapTier1Hedges = @($defaultCapTier1Str) }
if ($Tier1HedgeTriggers.Count -eq 0) { $Tier1HedgeTriggers = @($defaultT1TrigStr) }
if ($EntryOpenDelays.Count -eq 0) { $EntryOpenDelays = @($defaultEntryDelayStr) }
if ($EntryCutoffs.Count -eq 0) { $EntryCutoffs = @($defaultEntryCutoffStr) }
if ($FeeSpreadFloors.Count -eq 0) { $FeeSpreadFloors = @($defaultFeeFloorStr) }
if ($HysteresisTickBuffers.Count -eq 0) { $HysteresisTickBuffers = @($defaultHystStr) }
if ($ToxicEntrySpreads.Count -eq 0) { $ToxicEntrySpreads = @($defaultToxicSprStr) }
if ($ToxicEntryUsdFlows.Count -eq 0) { $ToxicEntryUsdFlows = @($defaultToxicUsdStr) }
if ($ToxicEntryFlowWindows.Count -eq 0) { $ToxicEntryFlowWindows = @($defaultToxicWinStr) }
if ($AdmitCancelOrders.Count -eq 0) { $AdmitCancelOrders = @($defaultAdmitCxlStr) }
if ($ToxicEntryFlatTols.Count -eq 0) { $ToxicEntryFlatTols = @($defaultToxicTolStr) }
if ($Leg1MaxNotionals.Count -eq 0) { $Leg1MaxNotionals = @($defaultLeg1CapStr) }
if ($Leg2ProfitCrossEdges.Count -eq 0) { $Leg2ProfitCrossEdges = @($defaultLeg2EdgeStr) }
if ($Leg2ProfitCrossModes.Count -eq 0) { $Leg2ProfitCrossModes = @($defaultLeg2ModeStr) }
if ($Leg2ProfitCrossMaxTaus.Count -eq 0) { $Leg2ProfitCrossMaxTaus = @($defaultLeg2TauStr) }
if ($null -eq $MaxCombinedBidMicro) { [uint64]$MaxCombinedBidMicro = [uint64]$engDef.max_combined_bid_micro } else { [uint64]$MaxCombinedBidMicro = [uint64]$MaxCombinedBidMicro }
if ([string]::IsNullOrWhiteSpace($QueueDecay)) { $QueueDecay = ([string]$simDef.queue_decay).ToLowerInvariant() }
if ($QueueDecay -notin @("conservative", "optimistic")) { throw "Invalid QueueDecay '$QueueDecay' (expected conservative or optimistic)" }
if ($null -eq $VMax) { [uint64]$VMax = [uint64]([Math]::Floor([double]$engDef.max_notional_per_leg_micro / 1e6)) } else { [uint64]$VMax = [uint64]$VMax }
if ($null -eq $BaseSize) { [uint64]$BaseSize = [uint64]([Math]::Floor([double]$engDef.base_order_size_shares / 1e6)) } else { [uint64]$BaseSize = [uint64]$BaseSize }
if ($Bankrolls.Count -eq 0) { $Bankrolls = @("off") }
$parsedBankrolls = @($Bankrolls | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    Resolve-BankrollSpec -Raw $_
})
if ($parsedBankrolls.Count -eq 0) {
    throw "Bankrolls must contain at least one value"
}
$showKelly = @($parsedBankrolls | Where-Object { $_.Label -ne "off" }).Count -gt 0
$parsedKellyFracsRaw = @($KellyFractions | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
if ($parsedKellyFracsRaw.Count -gt 0 -and -not $showKelly) {
    throw "KellyFractions requires at least one non-'off' Bankrolls entry"
}
if ($parsedKellyFracsRaw.Count -eq 0) {
    $parsedKellyFracs = if ($showKelly) { @("0.25") } else { @("off") }
} else {
    $parsedKellyFracs = @($parsedKellyFracsRaw | ForEach-Object {
        $kf = [double]::Parse($_, $inv)
        if ([double]::IsNaN($kf) -or [double]::IsInfinity($kf) -or $kf -le 0.0 -or $kf -gt 0.50) {
            throw "Invalid KellyFractions entry '$_' (expected finite number in (0.0, 0.50])"
        }
        $kf.ToString("R", $inv)
    })
}
[uint64]$kellyHardCapVal = if ($null -eq $KellyHardCap) { [uint64]300 } else { [uint64]$KellyHardCap }
if ($kellyHardCapVal -lt 5) {
    throw "KellyHardCap must be >= 5 USD (got $kellyHardCapVal)"
}
[double]$kellySliceAlphaVal = if ($null -eq $KellySliceAlpha) { [double]0.20 } else { [double]$KellySliceAlpha }
if ([double]::IsNaN($kellySliceAlphaVal) -or [double]::IsInfinity($kellySliceAlphaVal) -or $kellySliceAlphaVal -le 0.0 -or $kellySliceAlphaVal -gt 1.0) {
    throw "KellySliceAlpha must be finite in (0.0, 1.0] (got $kellySliceAlphaVal)"
}
# 40 ms is the engine default. A set value is written to every run so a latency arm is auditable.
[int]$latencyMsVal = if ($null -eq $LatencyMs) { 40 } else { [int]$LatencyMs }
if ($latencyMsVal -lt 1 -or $latencyMsVal -ge 1000) {
    throw "LatencyMs must be in [1, 999] (got $latencyMsVal)"
}
$parsedGammas = @($Gammas | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    [double]::Parse($_, $inv)
})
$parsedVarSpreads = @($VarianceSpreads | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -ne '' })
$parsedMinTicks = @($MinSpreadTicks | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    [int]::Parse($_, $inv)
})
$parsedCrossLosses = @($MaxCrossTickLossMicros | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase)) {
        "off"
    } else {
        ([uint64]::Parse($_, $inv)).ToString($inv)
    }
})
$parsedMaxEntryProbs = @($MaxEntryProbs | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase)) {
        "off"
    } else {
        $p = [double]::Parse($_, $inv)
        if ([double]::IsNaN($p) -or [double]::IsInfinity($p) -or $p -le 0.5 -or $p -ge 1.0) {
            throw "Invalid MaxEntryProbs entry '$_' (expected 'off' or finite number in (0.5, 1.0))"
        }
        $p.ToString("R", $inv)
    }
})
$parsedMaxEntryPrices = @($MaxEntryPrices | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase)) {
        "off"
    } else {
        $p = [double]::Parse($_, $inv)
        if ([double]::IsNaN($p) -or [double]::IsInfinity($p) -or $p -le 0.0 -or $p -ge 1.0) {
            throw "Invalid MaxEntryPrices entry '$_' (expected 'off' or finite number in (0.0, 1.0))"
        }
        $p.ToString("R", $inv)
    }
})

if ($parsedGammas.Count -eq 0 -or $parsedVarSpreads.Count -eq 0 -or $parsedMinTicks.Count -eq 0 -or $parsedCrossLosses.Count -eq 0 -or $parsedMaxEntryProbs.Count -eq 0 -or $parsedMaxEntryPrices.Count -eq 0) {
    throw "Gammas, VarianceSpreads, MinSpreadTicks, MaxCrossTickLossMicros, MaxEntryProbs, and MaxEntryPrices must each contain at least one value"
}
$parsedLLThresholds = @($LeadLagThresholds | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $t = [double]::Parse($_, $inv)
    if ([double]::IsNaN($t) -or [double]::IsInfinity($t) -or $t -le 0.0 -or $t -ge 1.0) {
        throw "Invalid LeadLagThresholds entry '$_' (expected finite number in (0.0, 1.0))"
    }
    $t.ToString("R", $inv)
})
$parsedLLWindows = @($LeadLagWindows | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $w = [uint64]::Parse($_, $inv)
    if ($w -gt 6000 -or ($w -gt 0 -and $w -lt 50)) {
        throw "Invalid LeadLagWindows entry '$_' (expected 0 or 50..=6000)"
    }
    $w
})
$parsedLLCooldowns = @($LeadLagCooldowns | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $c = [uint64]::Parse($_, $inv)
    if ($c -gt 10000) {
        throw "Invalid LeadLagCooldowns entry '$_' (expected 0..=10000)"
    }
    $c
})
$parsedLLDirectionals = @($LeadLagDirectionals | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -ne '' })
foreach ($d in $parsedLLDirectionals) {
    if ($d -ne "true" -and $d -ne "false") {
        throw "Invalid LeadLagDirectionals entry '$d' (expected 'true' or 'false')"
    }
}
if ($parsedLLThresholds.Count -eq 0 -or $parsedLLWindows.Count -eq 0 -or $parsedLLCooldowns.Count -eq 0 -or $parsedLLDirectionals.Count -eq 0) {
    throw "LeadLagThresholds, LeadLagWindows, LeadLagCooldowns, and LeadLagDirectionals must each contain at least one value"
}
$parsedHedgeSkews = @($HedgeSkewMults | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $m = [double]::Parse($_, $inv)
    if ([double]::IsNaN($m) -or [double]::IsInfinity($m) -or $m -lt 0.0 -or $m -gt 1.0) {
        throw "Invalid HedgeSkewMults entry '$_' (expected finite number in [0.0, 1.0])"
    }
    $m
})
$parsedCapTier1 = @($CapTier1Hedges | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -ne '' })
foreach ($c in $parsedCapTier1) {
    if ($c -ne "true" -and $c -ne "false") {
        throw "Invalid CapTier1Hedges entry '$c' (expected 'true' or 'false')"
    }
}
if ($parsedHedgeSkews.Count -eq 0 -or $parsedCapTier1.Count -eq 0) {
    throw "HedgeSkewMults and CapTier1Hedges must each contain at least one value"
}
$parsedT1Triggers = @($Tier1HedgeTriggers | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) {
        "off"
    } else {
        $p = [double]::Parse($_, $inv)
        if ([double]::IsNaN($p) -or [double]::IsInfinity($p) -or $p -le 0.0 -or $p -ge 1.0) {
            throw "Invalid Tier1HedgeTriggers entry '$_' (expected 'off' or finite number in (0.0, 1.0))"
        }
        $p.ToString("R", $inv)
    }
})
$parsedEntryDelays = @($EntryOpenDelays | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $d = [uint64]::Parse($_, $inv)
    if ($d -gt 240) {
        throw "Invalid EntryOpenDelays entry '$_' (expected 0..=240)"
    }
    $d
})
$parsedEntryCutoffs = @($EntryCutoffs | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) {
        "off"
    } else {
        $c = [uint64]::Parse($_, $inv)
        if ($c -eq 0 -or $c -gt 300) {
            throw "Invalid EntryCutoffs entry '$_' (expected 'off' or 1..=300)"
        }
        $c.ToString($inv)
    }
})
if ($parsedT1Triggers.Count -eq 0 -or $parsedEntryDelays.Count -eq 0 -or $parsedEntryCutoffs.Count -eq 0) {
    throw "Tier1HedgeTriggers, EntryOpenDelays, and EntryCutoffs must each contain at least one value"
}
if ((@($parsedT1Triggers | Where-Object { $_ -ne "off" }).Count -gt 0) -and (@($parsedCapTier1 | Where-Object { $_ -eq "false" }).Count -gt 0)) {
    throw "Non-'off' Tier1HedgeTriggers requires CapTier1Hedges=true"
}
foreach ($d in $parsedEntryDelays) {
    foreach ($c in $parsedEntryCutoffs) {
        if ($c -ne "off" -and $d -ge [uint64]$c) {
            throw "EntryOpenDelays ($d) must be strictly less than EntryCutoffs ($c)"
        }
    }
}

$showCrossLoss = @($parsedCrossLosses | Where-Object { $_ -ne "off" }).Count -gt 0
$showEntryProb = @($parsedMaxEntryProbs | Where-Object { $_ -ne "off" }).Count -gt 0
$showEntryPrice = if ([double]::IsNaN($defaultEntryPriceNum)) {
    @($parsedMaxEntryPrices | Where-Object { $_ -ne "off" }).Count -gt 0
} else {
    Test-EntryPriceSwept -Prices $parsedMaxEntryPrices -Culture $inv -DefaultEntryPrice $defaultEntryPriceNum
}
$showLLThresh = ($parsedLLThresholds.Count -gt 1) -or (@($parsedLLThresholds | Where-Object { [double]::Parse($_, $inv) -ne $defaultLLThreshNum }).Count -gt 0)
$showLLWin = ($parsedLLWindows.Count -gt 1) -or (@($parsedLLWindows | Where-Object { $_ -ne $defaultLLWinNum }).Count -gt 0)
$showLLCd = ($parsedLLCooldowns.Count -gt 1) -or (@($parsedLLCooldowns | Where-Object { $_ -ne $defaultLLCdNum }).Count -gt 0)
$showLLDir = ($parsedLLDirectionals.Count -gt 1) -or (@($parsedLLDirectionals | Where-Object { $_ -ne $defaultLLDirStr }).Count -gt 0)
$showHedgeSkew = ($parsedHedgeSkews.Count -gt 1) -or (@($parsedHedgeSkews | Where-Object { $_ -ne $defaultHedgeSkewNum }).Count -gt 0)
$showCapTier1 = ($parsedCapTier1.Count -gt 1) -or (@($parsedCapTier1 | Where-Object { $_ -ne $defaultCapTier1Str }).Count -gt 0)
$showT1Trigger = ($parsedT1Triggers.Count -gt 1) -or (@($parsedT1Triggers | Where-Object { $_ -ne $defaultT1TrigStr }).Count -gt 0)
$showEntryDelay = ($parsedEntryDelays.Count -gt 1) -or (@($parsedEntryDelays | Where-Object { $_ -ne $defaultEntryDelayNum }).Count -gt 0)
$showEntryCutoff = ($parsedEntryCutoffs.Count -gt 1) -or (@($parsedEntryCutoffs | Where-Object { $_ -ne $defaultEntryCutoffStr }).Count -gt 0)

$parsedFeeFloors = @($FeeSpreadFloors | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -ne '' })
foreach ($ff in $parsedFeeFloors) {
    if ($ff -ne "true" -and $ff -ne "false") { throw "Invalid FeeSpreadFloors entry '$ff' (expected 'true' or 'false')" }
}
$parsedHysts = @($HysteresisTickBuffers | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $h = [double]::Parse($_, $inv)
    if ([double]::IsNaN($h) -or [double]::IsInfinity($h) -or $h -lt 0.0 -or $h -gt 10.0) {
        throw "Invalid HysteresisTickBuffers entry '$_' (expected finite number in [0.0, 10.0])"
    }
    $h.ToString("R", $inv)
})
$parsedToxicSpreads = @($ToxicEntrySpreads | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) { "off" }
    else {
        $v = [uint64]::Parse($_, $inv)
        if ($v -eq 0) { throw "Invalid ToxicEntrySpreads entry '$_' (expected 'off' or > 0 micro-USDC)" }
        $v.ToString($inv)
    }
})
$parsedToxicUsdFlows = @($ToxicEntryUsdFlows | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) { "off" }
    else {
        $v = [uint64]::Parse($_, $inv)
        if ($v -eq 0) { throw "Invalid ToxicEntryUsdFlows entry '$_' (expected 'off' or > 0 micro-USDC)" }
        $v.ToString($inv)
    }
})
$parsedToxicFlowWindows = @($ToxicEntryFlowWindows | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    $v = [uint64]::Parse($_, $inv)
    if ($v -eq 0) { throw "Invalid ToxicEntryFlowWindows entry '$_' (expected > 0 ms)" }
    $v.ToString($inv)
})
$parsedAdmitCancels = @($AdmitCancelOrders | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -ne '' })
foreach ($ac in $parsedAdmitCancels) {
    if ($ac -ne "true" -and $ac -ne "false") { throw "Invalid AdmitCancelOrders entry '$ac' (expected 'true' or 'false')" }
}
$parsedToxicFlatTols = @($ToxicEntryFlatTols | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    ([uint64]::Parse($_, $inv)).ToString($inv)
})
$parsedLeg1MaxNotionals = @($Leg1MaxNotionals | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) { "off" }
    else {
        $v = [uint64]::Parse($_, $inv)
        if ($v -eq 0) { throw "Invalid Leg1MaxNotionals entry '$_' (expected 'off' or > 0 micro-USDC)" }
        $v.ToString($inv)
    }
})
$parsedLeg2Edges = @($Leg2ProfitCrossEdges | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) { "off" }
    else {
        $v = [uint64]::Parse($_, $inv)
        if ($v -eq 0 -or $v -ge 1000000UL) { throw "Invalid Leg2ProfitCrossEdges entry '$_' (expected 'off' or 1..999999 micro-USDC)" }
        $v.ToString($inv)
    }
})
$parsedLeg2Modes = @($Leg2ProfitCrossModes | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -ne '' })
foreach ($m in $parsedLeg2Modes) {
    if ($m -ne "on-crosses-book" -and $m -ne "always") { throw "Invalid Leg2ProfitCrossModes entry '$m' (expected 'on-crosses-book' or 'always')" }
}
$parsedLeg2Taus = @($Leg2ProfitCrossMaxTaus | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | ForEach-Object {
    if ($_.Equals("off", [System.StringComparison]::OrdinalIgnoreCase) -or $_.Equals("none", [System.StringComparison]::OrdinalIgnoreCase)) { "off" }
    else {
        $v = [uint64]::Parse($_, $inv)
        if ($v -eq 0 -or $v -gt 300) { throw "Invalid Leg2ProfitCrossMaxTaus entry '$_' (expected 'off' or 1..=300)" }
        $v.ToString($inv)
    }
})

$hasAnyToxicGate = (@($parsedToxicSpreads | Where-Object { $_ -ne "off" }).Count -gt 0) -or (@($parsedToxicUsdFlows | Where-Object { $_ -ne "off" }).Count -gt 0)
if (-not $hasAnyToxicGate) {
    if (@($parsedAdmitCancels | Where-Object { $_ -eq "true" }).Count -gt 0) {
        throw "AdmitCancelOrders=true requires ToxicEntrySpreads or ToxicEntryUsdFlows to be non-'off'"
    }
    if (@($parsedToxicFlatTols | Where-Object { [uint64]$_ -gt 0 }).Count -gt 0) {
        throw "ToxicEntryFlatTols > 0 requires ToxicEntrySpreads or ToxicEntryUsdFlows to be non-'off'"
    }
}
$hasAnyLeg2Edge = (@($parsedLeg2Edges | Where-Object { $_ -ne "off" }).Count -gt 0)
if (-not $hasAnyLeg2Edge) {
    if (@($parsedLeg2Modes | Where-Object { $_ -ne $defaultLeg2ModeStr }).Count -gt 0) {
        throw "Non-default Leg2ProfitCrossModes requires Leg2ProfitCrossEdges to be non-'off'"
    }
    if (@($parsedLeg2Taus | Where-Object { $_ -ne "off" }).Count -gt 0) {
        throw "Non-'off' Leg2ProfitCrossMaxTaus requires Leg2ProfitCrossEdges to be non-'off'"
    }
}

$showFeeFloor = ($parsedFeeFloors.Count -gt 1) -or (@($parsedFeeFloors | Where-Object { $_ -ne $defaultFeeFloorStr }).Count -gt 0)
$showHyst = ($parsedHysts.Count -gt 1) -or (@($parsedHysts | Where-Object { [double]::Parse($_, $inv) -ne $defaultHystNum }).Count -gt 0)
$showToxicSpread = ($parsedToxicSpreads.Count -gt 1) -or (@($parsedToxicSpreads | Where-Object { $_ -ne $defaultToxicSprStr }).Count -gt 0)
$showToxicUsd = ($parsedToxicUsdFlows.Count -gt 1) -or (@($parsedToxicUsdFlows | Where-Object { $_ -ne $defaultToxicUsdStr }).Count -gt 0)
$showToxicWin = $hasAnyToxicGate -and (($parsedToxicFlowWindows.Count -gt 1) -or (@($parsedToxicFlowWindows | Where-Object { $_ -ne $defaultToxicWinStr }).Count -gt 0))
$showAdmitCancel = $hasAnyToxicGate -and (($parsedAdmitCancels.Count -gt 1) -or (@($parsedAdmitCancels | Where-Object { $_ -ne $defaultAdmitCxlStr }).Count -gt 0))
$showToxicTol = $hasAnyToxicGate -and (($parsedToxicFlatTols.Count -gt 1) -or (@($parsedToxicFlatTols | Where-Object { [uint64]$_ -ne $defaultToxicTolNum }).Count -gt 0))
$showLeg1Cap = ($parsedLeg1MaxNotionals.Count -gt 1) -or (@($parsedLeg1MaxNotionals | Where-Object { $_ -ne $defaultLeg1CapStr }).Count -gt 0)
$showLeg2Edge = ($parsedLeg2Edges.Count -gt 1) -or (@($parsedLeg2Edges | Where-Object { $_ -ne $defaultLeg2EdgeStr }).Count -gt 0)
$showLeg2Mode = $hasAnyLeg2Edge -and (($parsedLeg2Modes.Count -gt 1) -or (@($parsedLeg2Modes | Where-Object { $_ -ne $defaultLeg2ModeStr }).Count -gt 0))
$showLeg2Tau = $hasAnyLeg2Edge -and (($parsedLeg2Taus.Count -gt 1) -or (@($parsedLeg2Taus | Where-Object { $_ -ne $defaultLeg2TauStr }).Count -gt 0))

if ($SampleWindows -lt 0) {
    throw "SampleWindows must be >= 0 (got $SampleWindows)"
}
if ($SampleWindows -gt 0 -and ($Quick -or $Latest)) {
    throw "SampleWindows cannot be combined with -Quick or -Latest"
}
if ($SampleSplit -eq "holdback") {
    throw "SampleSplit 'holdback' was removed after PR #200: -AllCaptures loads all pristine windows and overlaps Stage 1 (233/603 windows). Use -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt instead for zero-overlap Stage 2 holdback."
}
if ($SampleSplit -ne "primary") {
    throw "Invalid -SampleSplit '$SampleSplit' (only 'primary' is supported; for Stage 2 holdback use -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt)."
}

foreach ($v in $parsedVarSpreads) {
    if ($v -ne "true" -and $v -ne "false") {
        throw "Invalid VarianceSpreads entry '$v' (expected 'true' or 'false')"
    }
}

if ($MinWindows -lt 1) {
    throw "MinWindows must be >= 1 (got $MinWindows)"
}

foreach ($minTicks in $parsedMinTicks) {
    $sumMicro = [int64]$MaxCombinedBidMicro + ([int64]$minTicks * 10000L)
    if ($sumMicro -gt 1000000L) {
        $maxAllowedBid = 1000000L - ([int64]$minTicks * 10000L)
        throw "Invalid config invariant: MaxCombinedBidMicro ($MaxCombinedBidMicro) + MinSpreadTicks ($minTicks) * 10000 = $sumMicro > 1000000. Lower -MaxCombinedBidMicro to <= $maxAllowedBid or lower -MinSpreadTicks."
    }
}

$parsedInputPaths = @($InputPath | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })

# -InputPath, -InputList, -Latest, -AllCaptures and -Quick all choose the input set: at most one may be given.
$inputSelectors = @()
if ($parsedInputPaths.Count -gt 0) { $inputSelectors += "-InputPath" }
if (-not [string]::IsNullOrWhiteSpace($InputList)) { $inputSelectors += "-InputList" }
if ($Latest) { $inputSelectors += "-Latest" }
if ($AllCaptures) { $inputSelectors += "-AllCaptures" }
if ($Quick) { $inputSelectors += "-Quick" }
if ($inputSelectors.Count -gt 1) {
    throw "Pass at most one input selector (got $($inputSelectors -join ' + '))"
}
if ($SampleWindows -gt 0 -and -not $AllCaptures) {
    throw "-SampleWindows requires -AllCaptures (cannot combine with -Quick, -Latest, -InputPath, or -InputList)."
}

$resolvedInputs = [System.Collections.Generic.List[string]]::new()
$seenStems = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($p in $parsedInputPaths) {
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {
        throw "Input capture file not found: $p"
    }
    $resolved = (Resolve-Path -LiteralPath $p).Path
    $stem = [System.IO.Path]::GetFileNameWithoutExtension($resolved)
    if (-not $seenStems.Add($stem)) {
        throw "Duplicate capture stem '$stem' in -InputPath (cannot disambiguate output subfolders): $resolved"
    }
    $resolvedInputs.Add($resolved)
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$origPwd = (Get-Location).Path
Push-Location $repoRoot
# logs/ is gitignored and never shared by worktrees: when this script is run from another
# checkout (e.g. a worktree script against the main repo's captures), fall back to the
# caller's logs directory so -AllCaptures / -Latest / sweep output resolve where the data is.
$logsRoot = Join-Path $repoRoot "logs"
$pristineDir = Join-Path (Join-Path $repoRoot "data") "pristine"
if (-not (Test-Path -LiteralPath $pristineDir)) {
    $callerPristine = Join-Path (Join-Path $origPwd "data") "pristine"
    if (Test-Path -LiteralPath $callerPristine) {
        $pristineDir = $callerPristine
    } else {
        $gitCommon = (& git -C $repoRoot rev-parse --path-format=absolute --git-common-dir 2>$null)
        if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($gitCommon)) {
            $commonPristine = Join-Path (Join-Path (Split-Path $gitCommon.Trim() -Parent) "data") "pristine"
            if (Test-Path -LiteralPath $commonPristine) { $pristineDir = $commonPristine }
        }
    }
}
$samplingApplied = $false
try {
    if ($resolvedInputs.Count -eq 0) {
        if (-not [string]::IsNullOrWhiteSpace($InputList)) {
            $listResolved = @(Resolve-InputListCaptures -ListPath $InputList -PristineDir $pristineDir -OrigPwd $origPwd -RepoRoot $repoRoot)
            foreach ($lp in $listResolved) {
                $resolvedInputs.Add($lp)
            }
            Write-Host (Format-ColorText -Text ("📋 [LIST] Loaded {0} captures chronologically from {1}" -f $listResolved.Count, $InputList) -Code $AnsiBoldCyan)
        } elseif ($Quick -or $AllCaptures) {
            if (-not (Test-Path -LiteralPath $pristineDir)) {
                throw "Pristine directory not found: $pristineDir (pass -InputPath, -InputList with explicit paths, or run scripts/data_export_pristine.py)"
            }
            $allFinalized = @(Get-ChildItem -LiteralPath $pristineDir -Filter "*.jsonl" -File |
                Where-Object {
                    -not $_.Name.EndsWith(".inprogress.jsonl", [System.StringComparison]::OrdinalIgnoreCase) -and
                    $_.Name -match '_(\d+)w\.jsonl$' -and
                    [int]$Matches[1] -ge $MinWindows
                })
            $matchedFiles = @($allFinalized | Sort-Object -Property Name, LastWriteTimeUtc)
            if ($Quick) {
                $matchedFiles = @($matchedFiles | Select-Object -First 10)
                Write-Host ("⚡ [QUICK] Captures ({0}): {1}" -f $matchedFiles.Count, (($matchedFiles | ForEach-Object { $_.Name }) -join ", "))
            } elseif ($SampleWindows -gt 0) {
                $poolCount = $matchedFiles.Count
                $matchedFiles = @(Select-SampledCaptures -Files $matchedFiles -SampleWindows $SampleWindows -Seed $SampleSeed -Mode $SampleMode -Split $SampleSplit)
                $samplingApplied = $true
                Write-Host (Format-ColorText -Text ("🎲 [SAMPLE] Mode={0} | Split={1} ({2}/{3} captures) | Seed={4} | Order gates DEFERRED (IS_NET_0_USD..MAX_DD_PCT)" -f $SampleMode, $SampleSplit, $matchedFiles.Count, $poolCount, $SampleSeed) -Code $AnsiBoldCyan)
            }
            if ($matchedFiles.Count -eq 0) {
                throw "No finalized .jsonl captures matching _<N>w.jsonl with N >= $MinWindows found in $pristineDir"
            }
            foreach ($f in $matchedFiles) {
                $resolvedInputs.Add($f.FullName)
            }
        } else {
            if (-not (Test-Path -LiteralPath $pristineDir)) {
                throw "Pristine directory not found: $pristineDir (pass -InputPath, -InputList with explicit paths, or run scripts/data_export_pristine.py)"
            }
            $allFinalized = @(Get-ChildItem -LiteralPath $pristineDir -Filter "*.jsonl" -File |
                Where-Object { -not $_.Name.EndsWith(".inprogress.jsonl", [System.StringComparison]::OrdinalIgnoreCase) })
            $latestFile = $allFinalized |
                Sort-Object -Property LastWriteTimeUtc -Descending |
                Select-Object -First 1
            if ($null -eq $latestFile) {
                throw "No finalized .jsonl captures found in $pristineDir (pass -InputPath or run scripts/data_export_pristine.py)"
            }
            $resolvedInputs.Add($latestFile.FullName)
        }
    }

    $captures = [System.Collections.Generic.List[PSCustomObject]]::new()
    $totalWindows = 0
    $seenLabels = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    foreach ($capPath in $resolvedInputs) {
        # Identity stays raw (output paths, result matching); only the displayed label is sanitized.
        $capName = [System.IO.Path]::GetFileName($capPath)
        $capStem = [System.IO.Path]::GetFileNameWithoutExtension($capPath)
        $capLabel = $capStem -replace '[\x00-\x1F\x7F]', '?'
        if (-not $seenLabels.Add($capLabel)) {
            $capLabel = "{0} #{1}" -f $capLabel, ($captures.Count + 1)
        }
        $capWindows = if ($capName -match '_(\d+)w\.jsonl$') { [int]$Matches[1] } else { 0 }
        $totalWindows += $capWindows
        $captures.Add([PSCustomObject]@{
            Path    = $capPath
            Name    = $capName
            Stem    = $capStem
            Label   = $capLabel
            Windows = $capWindows
        })
    }
    $isMultiCapture = $captures.Count -gt 1

    if ($BinPath -ne "") {
        $binPath = $BinPath
        if (-not [System.IO.Path]::IsPathRooted($binPath)) { $binPath = Join-Path $origPwd $binPath }
        if (-not (Test-Path -LiteralPath $binPath)) {
            throw "Explicit -BinPath not found: $binPath"
        }
    } else {
        $targetDir = $env:CARGO_TARGET_DIR
        if ([string]::IsNullOrWhiteSpace($targetDir)) {
            $targetDir = Join-Path $repoRoot "target"
        }
        if ($IsWindows) { $exeName = "poly-as.exe" } else { $exeName = "poly-as" }
        $binPath = Join-Path (Join-Path $targetDir "release") $exeName
        if (-not $SkipBuild) {
            Write-Host (Format-ColorText -Text "🔨 [BUILD] Building release binary (cargo build --release -p cli --bin poly-as)..." -Code $AnsiCyan)
            & cargo build --release -p cli --bin poly-as
            if ($LASTEXITCODE -ne 0) {
                throw "Release build failed with exit code $LASTEXITCODE"
            }
            $cargoExe = (& cargo build --release -p cli --bin poly-as --message-format=json-render-diagnostics 2>$null | ConvertFrom-Json -ErrorAction SilentlyContinue | Where-Object { $_.reason -eq "compiler-artifact" -and $_.target.name -eq "poly-as" } | Select-Object -Last 1)
            if ($null -ne $cargoExe -and $null -ne $cargoExe.executable) {
                $binPath = $cargoExe.executable
            }
        }
        if (-not (Test-Path -LiteralPath $binPath)) {
            throw "Release binary not found at $binPath (re-run without -SkipBuild; CARGO_TARGET_DIR=$targetDir)"
        }
    }

    $totalRuns = $parsedGammas.Count * $parsedVarSpreads.Count * $parsedMinTicks.Count * $parsedCrossLosses.Count * $parsedMaxEntryProbs.Count * $parsedMaxEntryPrices.Count * $parsedLLThresholds.Count * $parsedLLWindows.Count * $parsedLLCooldowns.Count * $parsedLLDirectionals.Count * $parsedHedgeSkews.Count * $parsedCapTier1.Count * $parsedT1Triggers.Count * $parsedEntryDelays.Count * $parsedEntryCutoffs.Count

    if (-not [string]::IsNullOrWhiteSpace($ResumeDir)) {
        $candidateResume = if ([System.IO.Path]::IsPathRooted($ResumeDir)) { $ResumeDir } else { Join-Path $origPwd $ResumeDir }
        if (-not (Test-Path -LiteralPath $candidateResume -PathType Container)) {
            throw "Resume directory not found: $candidateResume"
        }
        $sweepDir = (Resolve-Path -LiteralPath $candidateResume).Path
    } elseif (-not [string]::IsNullOrWhiteSpace($OutputDir)) {
        $sweepDir = Resolve-NewSweepOutputDir -OutputDir $OutputDir -OrigPwd $origPwd
    } else {
        $stamp = [DateTime]::UtcNow.ToString("dd-MM_HH-mm-ssZ", $inv)
        $sweepBase = Join-Path $logsRoot "sweeps"
        if (-not (Test-Path -LiteralPath $sweepBase)) {
            New-Item -ItemType Directory -Force -Path $sweepBase | Out-Null
        }
        $baseDirName = if ($isMultiCapture) {
            "{0}_{1}runs_{2}caps-{3}w" -f $stamp, $totalRuns, $captures.Count, $totalWindows
        } else {
            "{0}_{1}runs_{2}" -f $stamp, $totalRuns, $captures[0].Stem
        }
        $sweepDir = $null
        for ($suffix = 1; $suffix -le 10000; $suffix++) {
            $dirName = if ($suffix -eq 1) { $baseDirName } else { "{0}-{1}" -f $baseDirName, $suffix }
            $candidate = Join-Path $sweepBase $dirName
            try {
                New-Item -ItemType Directory -Path $candidate -ErrorAction Stop | Out-Null
                $sweepDir = $candidate
                break
            } catch [System.IO.IOException] {
                continue
            }
        }
        if ($null -eq $sweepDir) {
            throw "Failed to allocate unique sweep directory under $sweepBase for $baseDirName"
        }
    }

    foreach ($cap in $captures) {
        if ($cap.Path.StartsWith($sweepDir, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Input capture must not live inside this sweep output folder: $($cap.Path)"
        }
        if ($isMultiCapture) {
            $capSubDir = Join-Path $sweepDir $cap.Stem
            New-Item -ItemType Directory -Force -Path $capSubDir | Out-Null
        }
    }

    $effectiveDeferOrderGates = $DeferOrderGates.IsPresent -or $samplingApplied
    $deferredVerdictLabel = "SCREENING"

    # -----------------------------------------------------------------------
    # Flatten Parameter Grid Into Deterministic Config Specs
    # -----------------------------------------------------------------------
    $maxPairFormatted = ($MaxCombinedBidMicro / 1e6).ToString("0.00", $inv)
    $configSpecs = [System.Collections.Generic.List[PSCustomObject]]::new()
    $seenConfigStems = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    $runIdx = 0
    $prevParamMap = $null

    foreach ($gamma in $parsedGammas) {
        $gammaStr = $gamma.ToString("R", $inv)
        $gammaTag = $gammaStr.Replace(".", "p").Replace("-", "m")

        foreach ($varStr in $parsedVarSpreads) {
            foreach ($minTicks in $parsedMinTicks) {
                foreach ($crossLoss in $parsedCrossLosses) {
                    foreach ($entryProb in $parsedMaxEntryProbs) {
                        foreach ($entryPrice in $parsedMaxEntryPrices) {
                        foreach ($llThresh in $parsedLLThresholds) {
                            foreach ($llWin in $parsedLLWindows) {
                                foreach ($llCd in $parsedLLCooldowns) {
                                    foreach ($llDir in $parsedLLDirectionals) {
                                        foreach ($hedgeSkew in $parsedHedgeSkews) {
                                            $hsStr = $hedgeSkew.ToString("R", $inv)
                                            $hsTag = $hsStr.Replace(".", "p").Replace("-", "m")
                                            foreach ($capT1 in $parsedCapTier1) {
                                                foreach ($t1Trig in $parsedT1Triggers) {
                                                    foreach ($entryDelay in $parsedEntryDelays) {
                                                        foreach ($entryCutoff in $parsedEntryCutoffs) {
                                                            foreach ($bk in $parsedBankrolls) {
                                                                $kfListForBk = if ($bk.Label -eq "off") { @("off") } else { $parsedKellyFracs }
                                                                foreach ($kfStr in $kfListForBk) {
                                                                    foreach ($feeFloor in $parsedFeeFloors) {
                                                                        foreach ($hystStr in $parsedHysts) {
                                                                            $hystTag = $hystStr.Replace(".", "p")
                                                                            foreach ($toxicSpr in $parsedToxicSpreads) {
                                                                                foreach ($toxicUsd in $parsedToxicUsdFlows) {
                                                                                    foreach ($toxicWin in $parsedToxicFlowWindows) {
                                                                                        foreach ($admitCxl in $parsedAdmitCancels) {
                                                                                            foreach ($toxicTol in $parsedToxicFlatTols) {
                                                                                                foreach ($leg1Cap in $parsedLeg1MaxNotionals) {
                                                                                                    foreach ($leg2Edge in $parsedLeg2Edges) {
                                                                                                        foreach ($leg2Mode in $parsedLeg2Modes) {
                                                                                                            foreach ($leg2Tau in $parsedLeg2Taus) {
                                                $toxicActive = ($toxicSpr -ne "off") -or ($toxicUsd -ne "off")
                                                $effToxicWin = if ($toxicActive) { $toxicWin } else { $defaultToxicWinStr }
                                                $effAdmitCxl = if ($toxicActive) { $admitCxl } else { "false" }
                                                $effToxicTol = if ($toxicActive) { $toxicTol } else { "0" }
                                                $leg2Active = ($leg2Edge -ne "off")
                                                $effLeg2Mode = if ($leg2Active) { $leg2Mode } else { $defaultLeg2ModeStr }
                                                $effLeg2Tau  = if ($leg2Active) { $leg2Tau } else { "off" }

                                                $stem = "g${gammaTag}_var-${varStr}_t${minTicks}_b${MaxCombinedBidMicro}_${QueueDecay}"
                                                if ($showCrossLoss)  { $stem += "_xt-${crossLoss}" }
                                                if ($showEntryProb)  { $stem += "_ep-$($entryProb.Replace('.', 'p'))" }
                                                if ($showEntryPrice) { $stem += "_epx-$($entryPrice.Replace('.', 'p'))" }
                                                if ($showLLThresh)   { $stem += "_llt-$($llThresh.Replace('.', 'p'))" }
                                                if ($showLLWin)      { $stem += "_llw-${llWin}" }
                                                if ($showLLCd)       { $stem += "_llc-${llCd}" }
                                                if ($showLLDir)      { $stem += "_lld-${llDir}" }
                                                if ($showHedgeSkew)  { $stem += "_hs-${hsTag}" }
                                                if ($showCapTier1)   { $stem += "_t1c-${capT1}" }
                                                if ($showT1Trigger)  { $stem += "_t1t-$($t1Trig.Replace('.', 'p'))" }
                                                if ($showEntryDelay) { $stem += "_ed-${entryDelay}" }
                                                if ($showEntryCutoff){ $stem += "_ec-${entryCutoff}" }
                                                if ($showKelly) {
                                                    $stem += "_bk-$($bk.Label)"
                                                    if ($kfStr -ne "off") { $stem += "_kf-$($kfStr.Replace('.', 'p'))" }
                                                }
                                                if ($showFeeFloor)   { $stem += "_ff-${feeFloor}" }
                                                if ($showHyst)       { $stem += "_hy-${hystTag}" }
                                                if ($showToxicSpread){ $stem += "_ts-${toxicSpr}" }
                                                if ($showToxicUsd)   { $stem += "_tu-${toxicUsd}" }
                                                if ($showToxicWin)   { $stem += "_tw-${effToxicWin}" }
                                                if ($showAdmitCancel){ $stem += "_ac-${effAdmitCxl}" }
                                                if ($showToxicTol)   { $stem += "_ft-${effToxicTol}" }
                                                if ($showLeg1Cap)    { $stem += "_l1c-${leg1Cap}" }
                                                if ($showLeg2Edge)   { $stem += "_l2e-${leg2Edge}" }
                                                if ($showLeg2Mode)   { $stem += "_l2m-${effLeg2Mode}" }
                                                if ($showLeg2Tau)    { $stem += "_l2t-${effLeg2Tau}" }

                                                # Deduplicate collapsed 'off' sub-combinations when sweeping off + active values.
                                                if (-not $seenConfigStems.Add($stem)) {
                                                    continue
                                                }

                                                $runIdx++
                                                $crossLossDisplay  = Format-DollarParam -RawVal $crossLoss -Scale 1e6 -MinDecimals 2 -Culture $inv
                                                $entryPriceDisplay = Format-DollarParam -RawVal $entryPrice -Scale 1.0 -MinDecimals 2 -Culture $inv
                                                $llThreshDisplay   = Format-DollarParam -RawVal $llThresh -Scale 1.0 -MinDecimals 2 -Culture $inv
                                                $t1TrigDisplay     = Format-DollarParam -RawVal $t1Trig -Scale 1.0 -MinDecimals 2 -Culture $inv
                                                $entryDelayDisplay = ("{0}s" -f $entryDelay)
                                                $entryCutDisplay   = if ($entryCutoff -eq "off") { "off" } else { ("{0}s" -f $entryCutoff) }
                                                $bankrollDisplay   = Format-BankrollDisplay -Spec $bk
                                                $kellyFracDisplay  = if ($bk.Label -eq "off") { "off" } else { $kfStr }
                                                $toxicSprDisplay   = Format-DollarParam -RawVal $toxicSpr -Scale 1e6 -MinDecimals 2 -Culture $inv
                                                $toxicUsdDisplay   = Format-DollarParam -RawVal $toxicUsd -Scale 1e6 -MinDecimals 0 -Culture $inv
                                                $toxicTolDisplay   = if ($effToxicTol -eq "0") { "0sh" } else { ("{0:0.##}sh" -f ([double]$effToxicTol / 1e6)) }
                                                $leg1CapDisplay    = Format-DollarParam -RawVal $leg1Cap -Scale 1e6 -MinDecimals 0 -Culture $inv
                                                $leg2EdgeDisplay   = Format-DollarParam -RawVal $leg2Edge -Scale 1e6 -MinDecimals 2 -Culture $inv
                                                $leg2TauDisplay    = if ($effLeg2Tau -eq "off") { "off" } else { ("{0}s" -f $effLeg2Tau) }

                                                $currParamMap = @{
                                                    "V Max"       = $(if ($bk.Label -ne "off") { "kelly" } else { "`$$VMax" })
                                                    "Base Size"   = $(if ($bk.Label -ne "off") { "kelly" } else { "${BaseSize}sh" })
                                                    "Max Pair"    = "`$$maxPairFormatted"
                                                    "Queue Decay" = $QueueDecay
                                                    "Gamma"       = $gammaStr
                                                    "Variance"    = $varStr
                                                    "Min Ticks"   = $minTicks.ToString($inv)
                                                    "Cross Loss"  = $crossLossDisplay
                                                    "Entry Prob"  = $entryProb
                                                    "Entry Price" = $entryPriceDisplay
                                                    "Threshold"   = $llThreshDisplay
                                                    "Window Ms"   = $llWin.ToString($inv)
                                                    "Cooldown Ms" = $llCd.ToString($inv)
                                                    "Direction"   = $llDir
                                                    "Hedge Skew"  = $hsStr
                                                    "Tier 1 Cap"  = $capT1
                                                    "T1 Trigger"  = $t1TrigDisplay
                                                    "Entry Delay" = $entryDelayDisplay
                                                    "Entry Cut"   = $entryCutDisplay
                                                    "Bankroll"    = $bankrollDisplay
                                                    "Kelly c"     = $kellyFracDisplay
                                                }
                                                if ($showFeeFloor)    { $currParamMap["Fee Floor"]  = $feeFloor }
                                                if ($showHyst)        { $currParamMap["Hysteresis"] = $hystStr }
                                                if ($showToxicSpread) { $currParamMap["Toxic Spr"]  = $toxicSprDisplay }
                                                if ($showToxicUsd)    { $currParamMap["Toxic USD"]  = $toxicUsdDisplay }
                                                if ($showToxicWin)    { $currParamMap["Toxic Win"]  = $effToxicWin }
                                                if ($showAdmitCancel) { $currParamMap["Admit Cxl"]  = $effAdmitCxl }
                                                if ($showToxicTol)    { $currParamMap["Flat Tol"]   = $toxicTolDisplay }
                                                if ($showLeg1Cap)     { $currParamMap["Leg1 Cap"]   = $leg1CapDisplay }
                                                if ($showLeg2Edge)    { $currParamMap["L2 Edge"]    = $leg2EdgeDisplay }
                                                if ($showLeg2Mode)    { $currParamMap["L2 Mode"]    = $effLeg2Mode }
                                                if ($showLeg2Tau)     { $currParamMap["L2 Tau"]     = $leg2TauDisplay }

                                                $envOverrides = @{
                                                    "MAX_CROSS_TICK_LOSS_MICRO"   = $crossLoss
                                                    "MAX_ENTRY_PROB"              = $entryProb
                                                    "MAX_ENTRY_PRICE"             = $entryPrice
                                                    "LEAD_LAG_CANCEL_THRESHOLD"   = $llThresh
                                                    "LEAD_LAG_WINDOW_MS"          = $llWin.ToString($inv)
                                                    "LEAD_LAG_COOLDOWN_MS"        = $llCd.ToString($inv)
                                                    "LEAD_LAG_DIRECTIONAL"        = $llDir
                                                    "HEDGE_SKEW_MULT"             = $hsStr
                                                    "CAP_TIER1_REDUCING_TO_DELTA" = $capT1
                                                    "TIER1_HEDGE_TRIGGER_PRICE"   = $t1Trig
                                                    "ENTRY_OPEN_DELAY_SECS"       = $entryDelay.ToString($inv)
                                                    "ENTRY_CUTOFF_SECS"           = $entryCutoff
                                                    "ENFORCE_FEE_FLOOR"           = $feeFloor
                                                    "HYSTERESIS_TICK_BUFFER"      = $hystStr
                                                }

                                                $configSpecs.Add([PSCustomObject]@{
                                                    Index             = $runIdx
                                                    Total             = 0
                                                    Stem              = $stem
                                                    GammaStr          = $gammaStr
                                                    VarStr            = $varStr
                                                    MinTicks          = $minTicks
                                                    CrossLoss         = $crossLoss
                                                    CrossLossDisplay  = $crossLossDisplay
                                                    EntryProb         = $entryProb
                                                    EntryPrice        = $entryPrice
                                                    EntryPriceDisplay = $entryPriceDisplay
                                                    LLThresh          = $llThresh
                                                    LLThreshDisplay   = $llThreshDisplay
                                                    LLWin             = $llWin
                                                    LLCd              = $llCd
                                                    LLDir             = $llDir
                                                    HedgeSkewStr      = $hsStr
                                                    CapT1             = $capT1
                                                    T1Trig            = $t1Trig
                                                    T1TrigDisplay     = $t1TrigDisplay
                                                    EntryDelay        = $entryDelay
                                                    EntryDelayDisplay = $entryDelayDisplay
                                                    EntryCutoff       = $entryCutoff
                                                    EntryCutDisplay   = $entryCutDisplay
                                                    Bankroll          = $bk.Label
                                                    BankrollUsd       = $bk.Usd
                                                    BankrollDisplay   = $bankrollDisplay
                                                    KellyFracStr      = $kfStr
                                                    KellyFracDisplay  = $kellyFracDisplay
                                                    FeeFloor          = $feeFloor
                                                    HystStr           = $hystStr
                                                    ToxicSpr          = $toxicSpr
                                                    ToxicSprDisplay   = $toxicSprDisplay
                                                    ToxicUsd          = $toxicUsd
                                                    ToxicUsdDisplay   = $toxicUsdDisplay
                                                    ToxicWin          = $effToxicWin
                                                    AdmitCxl          = $effAdmitCxl
                                                    ToxicTol          = $effToxicTol
                                                    ToxicTolDisplay   = $toxicTolDisplay
                                                    Leg1Cap           = $leg1Cap
                                                    Leg1CapDisplay    = $leg1CapDisplay
                                                    Leg2Edge          = $leg2Edge
                                                    Leg2EdgeDisplay   = $leg2EdgeDisplay
                                                    Leg2Mode          = $effLeg2Mode
                                                    Leg2Tau           = $effLeg2Tau
                                                    Leg2TauDisplay    = $leg2TauDisplay
                                                    CurrParamMap      = $currParamMap
                                                    PrevParamMap      = $prevParamMap
                                                    EnvOverrides      = $envOverrides
                                                })
                                                $prevParamMap = $currParamMap
                                                                                                            }
                                                                                                        }
                                                                                                    }
                                                                                                }
                                                                                            }
                                                                                        }
                                                                                    }
                                                                                }
                                                                            }
                                                                        }
                                                                    }
                                                                }
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        }
                    }
                }
            }
        }
    }
    $totalRuns = $configSpecs.Count
    foreach ($cs in $configSpecs) { $cs.Total = $totalRuns }

    # -----------------------------------------------------------------------
    # Sweep Input Manifest (guards -ResumeDir against mismatched inputs)
    # -----------------------------------------------------------------------
    $axisNames = @(
        "gamma", "var_spreads", "min_ticks", "cross_losses", "max_entry_probs", "max_entry_prices",
        "ll_thresholds", "ll_windows", "ll_cooldowns", "ll_directionals", "hedge_skews",
        "cap_tier1", "t1_triggers", "entry_delays", "entry_cutoffs",
        "fee_spread_floors", "hysteresis_tick_buffers",
        "toxic_entry_spreads", "toxic_entry_usd_flows", "toxic_entry_flow_windows",
        "admit_cancel_orders", "toxic_entry_flat_tols",
        "leg1_max_notionals", "leg2_profit_cross_edges", "leg2_profit_cross_modes", "leg2_profit_cross_max_taus",
        "bankrolls", "kelly_fractions"
    )
    $kellyAxisBankrolls = @($parsedBankrolls | ForEach-Object { $_.Label })
    $kellyAxisFracs = if ($showKelly) { $parsedKellyFracs } else { @("off") }
    $axisValues = @(
        $parsedGammas, $parsedVarSpreads, $parsedMinTicks, $parsedCrossLosses, $parsedMaxEntryProbs,
        $parsedMaxEntryPrices, $parsedLLThresholds, $parsedLLWindows, $parsedLLCooldowns,
        $parsedLLDirectionals, $parsedHedgeSkews, $parsedCapTier1, $parsedT1Triggers,
        $parsedEntryDelays, $parsedEntryCutoffs,
        $parsedFeeFloors, $parsedHysts,
        $parsedToxicSpreads, $parsedToxicUsdFlows, $parsedToxicFlowWindows,
        $parsedAdmitCancels, $parsedToxicFlatTols,
        $parsedLeg1MaxNotionals, $parsedLeg2Edges, $parsedLeg2Modes, $parsedLeg2Taus,
        $kellyAxisBankrolls, $kellyAxisFracs
    )
    $axisMap = [ordered]@{}
    for ($ai = 0; $ai -lt $axisNames.Count; $ai++) {
        $axisMap[$axisNames[$ai]] = @($axisValues[$ai] | ForEach-Object { [string]$_ })
    }
    $manifest = [ordered]@{
        base_size         = [int]$BaseSize
        v_max             = [double]$VMax
        queue_decay       = [string]$QueueDecay
        sample_windows    = [int]$SampleWindows
        sample_seed       = [int]$SampleSeed
        sample_mode       = [string]$SampleMode
        sample_split      = [string]$SampleSplit
        defer_order_gates = [bool]$effectiveDeferOrderGates
        capture_stems     = @($captures | ForEach-Object { [string]$_.Stem })
        axes              = $axisMap
        latency_ms        = [int]$latencyMsVal
    }
    if (-not [string]::IsNullOrWhiteSpace($InputList)) {
        $manifest["input_list"] = [string]$InputList
    }
    if ($showKelly) {
        $manifest["kelly_hard_cap"] = [uint64]$kellyHardCapVal
        $manifest["kelly_slice_alpha"] = [double]$kellySliceAlphaVal
    }
    $manifestPath = Join-Path $sweepDir "sweep-manifest.json"
    if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
        if (-not [string]::IsNullOrWhiteSpace($ResumeDir)) {
            $priorManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
            $inputMismatch = [System.Collections.Generic.List[string]]::new()
            if ([int]$priorManifest.base_size -ne [int]$BaseSize) { $inputMismatch.Add(("- base_size: prior={0} now={1}" -f $priorManifest.base_size, $BaseSize)) }
            if ([Math]::Abs([double]$priorManifest.v_max - [double]$VMax) -gt 1e-9) { $inputMismatch.Add(("- v_max: prior={0} now={1}" -f $priorManifest.v_max, $VMax)) }
            if ([string]$priorManifest.queue_decay -ne [string]$QueueDecay) { $inputMismatch.Add(("- queue_decay: prior={0} now={1}" -f $priorManifest.queue_decay, $QueueDecay)) }
            if ($null -ne $priorManifest.PSObject.Properties["sample_windows"] -and [int]$priorManifest.sample_windows -ne [int]$SampleWindows) { $inputMismatch.Add(("- sample_windows: prior={0} now={1}" -f $priorManifest.sample_windows, $SampleWindows)) }
            if ($null -ne $priorManifest.PSObject.Properties["sample_seed"] -and [int]$priorManifest.sample_seed -ne [int]$SampleSeed) { $inputMismatch.Add(("- sample_seed: prior={0} now={1}" -f $priorManifest.sample_seed, $SampleSeed)) }
            if ($null -ne $priorManifest.PSObject.Properties["sample_mode"] -and [string]$priorManifest.sample_mode -ne [string]$SampleMode) { $inputMismatch.Add(("- sample_mode: prior={0} now={1}" -f $priorManifest.sample_mode, $SampleMode)) }
            if ($null -ne $priorManifest.PSObject.Properties["sample_split"] -and [string]$priorManifest.sample_split -ne [string]$SampleSplit) { $inputMismatch.Add(("- sample_split: prior={0} now={1}" -f $priorManifest.sample_split, $SampleSplit)) }
            if ((@($priorManifest.capture_stems) -join ",") -ne (@($manifest.capture_stems) -join ",")) {
                $inputMismatch.Add(("- captures: prior={0} now={1}" -f (@($priorManifest.capture_stems) -join ","), (@($manifest.capture_stems) -join ",")))
            }
            if ($showKelly) {
                if ($null -eq $priorManifest.PSObject.Properties["kelly_hard_cap"] -or [uint64]$priorManifest.kelly_hard_cap -ne [uint64]$kellyHardCapVal) {
                    $inputMismatch.Add(("- kelly_hard_cap: prior={0} now={1}" -f $priorManifest.kelly_hard_cap, $kellyHardCapVal))
                }
                if ($null -eq $priorManifest.PSObject.Properties["kelly_slice_alpha"] -or [Math]::Abs([double]$priorManifest.kelly_slice_alpha - [double]$kellySliceAlphaVal) -gt 1e-9) {
                    $inputMismatch.Add(("- kelly_slice_alpha: prior={0} now={1}" -f $priorManifest.kelly_slice_alpha, $kellySliceAlphaVal))
                }
            }
            # Latency is not an axis, so the axis loop below cannot see it. A resume
            # at a different delay would mix two arms in one directory.
            if ($null -eq $priorManifest.PSObject.Properties["latency_ms"] -or [int]$priorManifest.latency_ms -ne [int]$latencyMsVal) {
                $priorLatency = if ($null -ne $priorManifest.PSObject.Properties["latency_ms"]) { $priorManifest.latency_ms } else { "absent" }
                $inputMismatch.Add(("- latency_ms: prior={0} now={1}" -f $priorLatency, $latencyMsVal))
            }
            foreach ($an in $axisNames) {
                $priorProp = $priorManifest.axes.PSObject.Properties[$an]
                $priorVals = if ($null -ne $priorProp) { @($priorProp.Value | ForEach-Object { [string]$_ }) -join "," } else { "" }
                $nowVals = @($manifest.axes[$an] | ForEach-Object { [string]$_ }) -join ","
                if ($priorVals -ne $nowVals) { $inputMismatch.Add(("- axis {0}: prior={1} now={2}" -f $an, $priorVals, $nowVals)) }
            }
            if ($inputMismatch.Count -gt 0) {
                throw ("Resume safety abort — sweep inputs differ from the original run (write to a new directory instead):`n" + ($inputMismatch -join "`n"))
            }
        }
    } else {
        ($manifest | ConvertTo-Json -Depth 5) | Set-Content -LiteralPath $manifestPath -Encoding UTF8
    }

    # -----------------------------------------------------------------------
    # Inspect Resume State (Before Launching Any Worker)
    # -----------------------------------------------------------------------
    $resumedSpecs = [System.Collections.Generic.List[PSCustomObject]]::new()
    $pendingSpecs = [System.Collections.Generic.List[PSCustomObject]]::new()
    $partialErrors = [System.Collections.Generic.List[string]]::new()
    $earliestRunTime = $null

    if (-not [string]::IsNullOrWhiteSpace($ResumeDir)) {
        foreach ($spec in $configSpecs) {
            $disk = Get-ConfigDiskStatus -SweepDir $sweepDir -Captures $captures -IsMultiCapture $isMultiCapture -Stem $spec.Stem
            if ($disk.Status -eq "Complete") {
                $cfgStart = $null
                foreach ($lp in $disk.ExistingLogs) {
                    $ct = (Get-Item -LiteralPath $lp).CreationTime
                    if ($null -eq $cfgStart -or $ct -lt $cfgStart) { $cfgStart = $ct }
                    if ($null -eq $earliestRunTime -or $ct -lt $earliestRunTime) { $earliestRunTime = $ct }
                }
                $resumedSpecs.Add([PSCustomObject]@{
                    Spec          = $spec
                    StartTimeText = if ($null -ne $cfgStart) { $cfgStart.ToString("HH:mm", $inv) } else { [DateTime]::Now.ToString("HH:mm", $inv) }
                })
            } elseif ($disk.Status -eq "Pending") {
                $pendingSpecs.Add($spec)
            } else {
                $partialErrors.Add(("Config #{0}/{1} ({2}): valid={3}/{4}, jsonl={5}, log={6}, missing/incomplete={7}" -f `
                    $spec.Index, $spec.Total, $spec.Stem, $disk.ValidSummaryCount, $captures.Count, $disk.ExistingJsonlCount, $disk.ExistingLogCount, ($disk.MissingOrIncomplete -join ", ")))
            }
        }
        if ($partialErrors.Count -gt 0) {
            throw ("Resume safety abort — partial config state detected (will not overwrite or duplicate):`n" + ($partialErrors -join "`n"))
        }
    } else {
        foreach ($spec in $configSpecs) {
            $pendingSpecs.Add($spec)
        }
    }

    # -----------------------------------------------------------------------
    # Phase 2: Top-Level Run Header & Tabular Streaming / Parallel Loop
    # -----------------------------------------------------------------------
    $sweepStartedStamp = if ($null -ne $earliestRunTime) {
        $earliestRunTime.ToString("HH:mm", $inv)
    } else {
        [DateTime]::Now.ToString("HH:mm", $inv)
    }
    $majorRule = Format-ColorText -Text ("=" * 100) -Code $AnsiGray
    $sweepTitle = if ($isMultiCapture) {
        "🚀 OFFLINE MULTI-CAPTURE PARAMETER SWEEP ({0} config sets)"
    } else {
        "🚀 OFFLINE PARAMETER SWEEP ({0} config sets)"
    }
    Write-Host ""
    Write-Host $majorRule
    Write-Host (Format-ColorText -Text ($sweepTitle -f $totalRuns) -Code $AnsiBoldCyan)
    Write-Host ("Started  : {0}" -f $sweepStartedStamp)
    Write-Host ("Captures : {0} file(s) ({1} windows total)" -f $captures.Count, $totalWindows)
    Write-Host ("Output   : {0}" -f $sweepDir)
    if (-not [string]::IsNullOrWhiteSpace($ResumeDir)) {
        Write-Host ("Resumed  : {0} complete config(s) preserved | {1} pending config(s) on {2} worker(s)" -f $resumedSpecs.Count, $pendingSpecs.Count, $Workers)
    } elseif ($Workers -gt 1) {
        Write-Host ("Workers  : {0} parallel worker(s)" -f $Workers)
    }
    Write-Host $majorRule

    $winColW = [Math]::Max(12, ("SUBTOTAL {0}w" -f $totalWindows).Length)
    $tblMeta = Format-CaptureTableHeaderLines -WinColW $winColW
    $tblHdrLine     = $tblMeta[0]
    $tblDashColored = $tblMeta[1]
    $tblDash        = $tblMeta[2]
    $tblSep         = $tblMeta[3]

    $sweepStopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $replayStopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $resultsByIndex = @{}
    $stoppedEarly = $false

    foreach ($rItem in $resumedSpecs) {
        $spec = $rItem.Spec
        Write-ConfigBanner -Index $spec.Index -Total $spec.Total -Curr $spec.CurrParamMap -Prev $spec.PrevParamMap -StartTimeText $rItem.StartTimeText
        Write-HostHud $tblHdrLine
        Write-HostHud $tblDashColored

        $capRuns = [System.Collections.Generic.List[PSCustomObject]]::new()
        $minCt = $null
        $maxWt = $null
        for ($capIdx = 0; $capIdx -lt $captures.Count; $capIdx++) {
            $cap = $captures[$capIdx]
            $outJsonl = if ($isMultiCapture) {
                Join-Path (Join-Path $sweepDir $cap.Stem) "$($spec.Stem).jsonl"
            } else {
                Join-Path $sweepDir "$($spec.Stem).jsonl"
            }
            $fi = Get-Item -LiteralPath $outJsonl
            if ($null -eq $minCt -or $fi.CreationTime -lt $minCt) { $minCt = $fi.CreationTime }
            if ($null -eq $maxWt -or $fi.LastWriteTime -gt $maxWt) { $maxWt = $fi.LastWriteTime }

            $parsedCap = Read-CaptureJsonlMetrics -OutJsonl $outJsonl -Cap $cap -CapIdx $capIdx -BaseSize $BaseSize -MaxCombinedBidMicro $MaxCombinedBidMicro -WinColW $winColW -TblSep $tblSep -Culture $inv
            Write-HostHud $parsedCap.RowText
            $capRuns.Add($parsedCap.CapRun)
        }
        $elapsed = if ($null -ne $minCt -and $null -ne $maxWt) { [Math]::Max(0.0, ($maxWt - $minCt).TotalSeconds) } else { 0.0 }
        $agg = Complete-ConfigRunAggregation -Spec $spec -CapRuns $capRuns -CfgElapsedSec $elapsed -TotalWindows $totalWindows -IsMultiCapture $isMultiCapture -CaptureCount $captures.Count -WinColW $winColW -TblSep $tblSep -TblDash $tblDash -AllocatedCapital $(if ($spec.BankrollUsd -gt 0) { [double]$spec.BankrollUsd } else { [double]$script:DefaultOpeningBalanceUsd }) -Culture $inv
        foreach ($fl in $agg.FooterLines) { Write-HostHud $fl }
        $resultsByIndex[$spec.Index] = $agg.Result
    }

    $stopSentinelPath = Join-Path $sweepDir ".stop"

    if ($pendingSpecs.Count -gt 0) {
        if ($Workers -le 1) {
            foreach ($spec in $pendingSpecs) {
                if (Test-Path -LiteralPath $stopSentinelPath -PathType Leaf) {
                    Write-HostHud (Format-ColorText -Text ("⏹️  [STOP] Sentinel detected at {0}; halting before CONFIG #{1}/{2}." -f $stopSentinelPath, $spec.Index, $spec.Total) -Code $AnsiBoldYellow)
                    $stoppedEarly = $true
                    break
                }

                $cfgStartStamp = [DateTime]::Now.ToString("HH:mm", $inv)
                Update-BottomRightHud -ConfigIdx $spec.Index -ConfigTotal $spec.Total -FileIdx 1 -FileTotal $captures.Count
                Write-ConfigBanner -Index $spec.Index -Total $spec.Total -Curr $spec.CurrParamMap -Prev $spec.PrevParamMap -StartTimeText $cfgStartStamp
                Write-HostHud $tblHdrLine
                Write-HostHud $tblDashColored

                $cfgStopwatch = [System.Diagnostics.Stopwatch]::StartNew()
                $capRuns = [System.Collections.Generic.List[PSCustomObject]]::new()

                $kellyStatePath = if ($spec.Bankroll -ne "off") {
                    $ksp = Join-Path $sweepDir ("kelly-state_{0}.json" -f $spec.Stem)
                    if (Test-Path -LiteralPath $ksp -PathType Leaf) { Remove-Item -LiteralPath $ksp -Force }
                    $ksp
                } else { $null }

                for ($capIdx = 0; $capIdx -lt $captures.Count; $capIdx++) {
                    Update-BottomRightHud -ConfigIdx $spec.Index -ConfigTotal $spec.Total -FileIdx ($capIdx + 1) -FileTotal $captures.Count
                    $cap = $captures[$capIdx]
                    if ($isMultiCapture) {
                        $capOutDir = Join-Path $sweepDir $cap.Stem
                        $outJsonl = Join-Path $capOutDir "$($spec.Stem).jsonl"
                        $outLog = Join-Path $capOutDir "$($spec.Stem).log"
                    } else {
                        $outJsonl = Join-Path $sweepDir "$($spec.Stem).jsonl"
                        $outLog = Join-Path $sweepDir "$($spec.Stem).log"
                    }

                    $cliArgs = Build-SweepCliArgs -Spec $spec -CapturePath $cap.Path -OutJsonl $outJsonl -VMax $VMax -BaseSize $BaseSize -QueueDecay $QueueDecay -MaxCombinedBidMicro $MaxCombinedBidMicro -KellyHardCap $kellyHardCapVal -KellySliceAlpha $kellySliceAlphaVal -KellyStatePath $kellyStatePath -LatencyMs $latencyMsVal -Culture $inv

                    Invoke-CaptureReplayProcess -BinPath $binPath -CliArgs $cliArgs -EnvOverrides $spec.EnvOverrides -OutLog $outLog -WorkingDirectory $repoRoot -Label ("{0}/{1}" -f $cap.Stem, $spec.Stem)
                    $parsedCap = Read-CaptureJsonlMetrics -OutJsonl $outJsonl -Cap $cap -CapIdx $capIdx -BaseSize $BaseSize -MaxCombinedBidMicro $MaxCombinedBidMicro -WinColW $winColW -TblSep $tblSep -Culture $inv
                    Write-HostHud $parsedCap.RowText
                    $capRuns.Add($parsedCap.CapRun)
                }

                $cfgStopwatch.Stop()
                $agg = Complete-ConfigRunAggregation -Spec $spec -CapRuns $capRuns -CfgElapsedSec $cfgStopwatch.Elapsed.TotalSeconds -TotalWindows $totalWindows -IsMultiCapture $isMultiCapture -CaptureCount $captures.Count -WinColW $winColW -TblSep $tblSep -TblDash $tblDash -AllocatedCapital $(if ($spec.BankrollUsd -gt 0) { [double]$spec.BankrollUsd } else { [double]$script:DefaultOpeningBalanceUsd }) -Culture $inv
                foreach ($fl in $agg.FooterLines) { Write-HostHud $fl }
                $resultsByIndex[$spec.Index] = $agg.Result
            }
        } else {
            $scriptSelfText = Get-Content -LiteralPath $PSCommandPath -Raw
            $hStart = $scriptSelfText.IndexOf("# Ensure UTF-8 console rendering")
            $hEnd = $scriptSelfText.IndexOf("# Parameter Parsing & Validation")
            if ($hStart -lt 0 -or $hEnd -le $hStart) {
                throw "Failed to extract helper block for parallel workers"
            }
            $helperBlockText = $scriptSelfText.Substring($hStart, $hEnd - $hStart)
            $consoleLock = [object]::new()
            $capturesArr = @($captures.ToArray())
            $effectiveWorkers = [Math]::Min($Workers, $pendingSpecs.Count)

            $workerOutputs = @($pendingSpecs | ForEach-Object -ThrottleLimit $effectiveWorkers -Parallel {
                Set-StrictMode -Version Latest
                $ErrorActionPreference = "Stop"

                $spec = $_
                $wInv = [System.Globalization.CultureInfo]::InvariantCulture
                Invoke-Expression $using:helperBlockText
                $UseAnsi = $using:UseAnsi

                $wSweepDir = $using:sweepDir
                $wStopPath = $using:stopSentinelPath
                $wLock = $using:consoleLock

                if (Test-Path -LiteralPath $wStopPath -PathType Leaf) {
                    [System.Threading.Monitor]::Enter($wLock)
                    try {
                        Write-Host (Format-ColorText -Text ("⏹️  [STOP] Sentinel detected; skipping CONFIG #{0} / {1}." -f $spec.Index, $spec.Total) -Code $AnsiBoldYellow)
                    } finally {
                        [System.Threading.Monitor]::Exit($wLock)
                    }
                    return [PSCustomObject]@{ SkippedByStop = $true; Index = $spec.Index; Result = $null }
                }

                [System.Threading.Monitor]::Enter($wLock)
                try {
                    $cfgStartStamp = [DateTime]::Now.ToString("HH:mm", $wInv)
                    Write-Host (Format-ColorText -Text ("[{0}] ▶ Starting CONFIG #{1} / {2} ({3})" -f $cfgStartStamp, $spec.Index, $spec.Total, $spec.Stem) -Code $AnsiCyan)
                } finally {
                    [System.Threading.Monitor]::Exit($wLock)
                }

                $wCaptures = $using:capturesArr
                $wIsMulti = $using:isMultiCapture
                $wTotalWin = $using:totalWindows
                $wWinColW = $using:winColW
                $wVMax = [uint64]$using:VMax
                $wBaseSize = [uint64]$using:BaseSize
                $wQueueDecay = $using:QueueDecay
                $wMaxBidMicro = [uint64]$using:MaxCombinedBidMicro
                $wBinPath = $using:binPath
                $wRepoRoot = $using:repoRoot
                $wKellyHardCap = [uint64]$using:kellyHardCapVal
                $wLatencyMs = [int]$using:latencyMsVal
                $wKellySliceAlpha = [double]$using:kellySliceAlphaVal

                $tblMetaLocal = Format-CaptureTableHeaderLines -WinColW $wWinColW
                $tblHdrLocal = $tblMetaLocal[0]
                $tblDashColoredLocal = $tblMetaLocal[1]
                $tblDashLocal = $tblMetaLocal[2]
                $tblSepLocal = $tblMetaLocal[3]

                $buffer = [System.Collections.Generic.List[string]]::new()
                foreach ($bLine in (Format-ConfigBannerLines -Index $spec.Index -Total $spec.Total -Curr $spec.CurrParamMap -Prev $spec.PrevParamMap -StartTimeText $cfgStartStamp)) {
                    $buffer.Add($bLine)
                }
                $buffer.Add($tblHdrLocal)
                $buffer.Add($tblDashColoredLocal)

                $cfgSw = [System.Diagnostics.Stopwatch]::StartNew()
                $capRuns = [System.Collections.Generic.List[PSCustomObject]]::new()

                $kellyStatePath = if ($spec.Bankroll -ne "off") {
                    $ksp = Join-Path $wSweepDir ("kelly-state_{0}.json" -f $spec.Stem)
                    if (Test-Path -LiteralPath $ksp -PathType Leaf) { Remove-Item -LiteralPath $ksp -Force }
                    $ksp
                } else { $null }

                for ($capIdx = 0; $capIdx -lt $wCaptures.Count; $capIdx++) {
                    $cap = $wCaptures[$capIdx]
                    if ($wIsMulti) {
                        $capOutDir = Join-Path $wSweepDir $cap.Stem
                        $outJsonl = Join-Path $capOutDir "$($spec.Stem).jsonl"
                        $outLog = Join-Path $capOutDir "$($spec.Stem).log"
                    } else {
                        $outJsonl = Join-Path $wSweepDir "$($spec.Stem).jsonl"
                        $outLog = Join-Path $wSweepDir "$($spec.Stem).log"
                    }

                    $cliArgs = Build-SweepCliArgs -Spec $spec -CapturePath $cap.Path -OutJsonl $outJsonl -VMax $wVMax -BaseSize $wBaseSize -QueueDecay $wQueueDecay -MaxCombinedBidMicro $wMaxBidMicro -KellyHardCap $wKellyHardCap -KellySliceAlpha $wKellySliceAlpha -KellyStatePath $kellyStatePath -LatencyMs $wLatencyMs -Culture $wInv

                    Invoke-CaptureReplayProcess -BinPath $wBinPath -CliArgs $cliArgs -EnvOverrides $spec.EnvOverrides -OutLog $outLog -WorkingDirectory $wRepoRoot -Label ("{0}/{1}" -f $cap.Stem, $spec.Stem)
                    $parsedCap = Read-CaptureJsonlMetrics -OutJsonl $outJsonl -Cap $cap -CapIdx $capIdx -BaseSize $wBaseSize -MaxCombinedBidMicro $wMaxBidMicro -WinColW $wWinColW -TblSep $tblSepLocal -Culture $wInv
                    $buffer.Add($parsedCap.RowText)
                    $capRuns.Add($parsedCap.CapRun)
                }

                $cfgSw.Stop()
                $agg = Complete-ConfigRunAggregation -Spec $spec -CapRuns $capRuns -CfgElapsedSec $cfgSw.Elapsed.TotalSeconds -TotalWindows $wTotalWin -IsMultiCapture $wIsMulti -CaptureCount $wCaptures.Count -WinColW $wWinColW -TblSep $tblSepLocal -TblDash $tblDashLocal -AllocatedCapital $(if ($spec.BankrollUsd -gt 0) { [double]$spec.BankrollUsd } else { [double]$script:DefaultOpeningBalanceUsd }) -Culture $wInv
                foreach ($fl in $agg.FooterLines) { $buffer.Add($fl) }

                [System.Threading.Monitor]::Enter($wLock)
                try {
                    foreach ($line in $buffer) { Write-Host $line }
                } finally {
                    [System.Threading.Monitor]::Exit($wLock)
                }

                return [PSCustomObject]@{
                    SkippedByStop = $false
                    Index         = $spec.Index
                    Result        = $agg.Result
                }
            })

            foreach ($wo in $workerOutputs) {
                if ($wo.SkippedByStop) {
                    $stoppedEarly = $true
                } elseif ($null -ne $wo.Result) {
                    $resultsByIndex[$wo.Index] = $wo.Result
                }
            }
        }
    }

    $replayStopwatch.Stop()
    Clear-BottomRightHud
    $sweepStopwatch.Stop()

    if ($stoppedEarly) {
        Write-Host ""
        Write-Host (Format-ColorText -Text ("⏹️  Sweep stopped at config boundary ({0}/{1} configs complete). Remove `"{2}\.stop`" and re-run with the original capture/sweep options plus -ResumeDir `"{2}`" to finish." -f $resultsByIndex.Count, $totalRuns, $sweepDir) -Code $AnsiBoldYellow)
        return
    }

    $results = [System.Collections.Generic.List[PSCustomObject]]::new()
    foreach ($spec in $configSpecs) {
        if (-not $resultsByIndex.ContainsKey($spec.Index)) {
            throw "Missing aggregated result for Config #$($spec.Index)/$($spec.Total) ($($spec.Stem))"
        }
        $results.Add($resultsByIndex[$spec.Index])
    }

    $totalElapsedSec = [Math]::Max(0.001, $sweepStopwatch.Elapsed.TotalSeconds)
    $avgConfigSec = $totalElapsedSec / [Math]::Max(1, $results.Count)
    # Throughput covers replay work this invocation actually ran, not re-reading saved results.
    $replayedConfigCount = [Math]::Max(0, $results.Count - $resumedSpecs.Count)
    $replayElapsedSec = [Math]::Max(0.0, $replayStopwatch.Elapsed.TotalSeconds)
    $throughputText = if ($totalWindows -le 0) { "n/a (windows unknown)" }
        elseif ($replayedConfigCount -eq 0) { "n/a (no replays; resumed results only)" }
        elseif ($replayElapsedSec -le 0.001) { "n/a (elapsed unmeasurable)" }
        else { "{0:F2} win/s" -f (($replayedConfigCount * $totalWindows) / $replayElapsedSec) }

    # -----------------------------------------------------------------------
    # Phase 3: Final Aggregation & Split Tables (Parameters vs. Performance Metrics)
    # -----------------------------------------------------------------------
    $sorted = @($results | Sort-Object -Property NetPnLNum -Descending)

    # -----------------------------------------------------------------------
    # Phase 3b: semantic survival-gate evaluation (dual 0% floor & 3% Tier-1 paths)
    # -----------------------------------------------------------------------
    Update-SurvivalVerdicts -Sorted $sorted -DeferOrderGates $effectiveDeferOrderGates -DeferredVerdict $deferredVerdictLabel

    $cfgIdWidth = [Math]::Max(6, ("#{0}/{1}" -f $totalRuns, $totalRuns).Length)

    # --- Table A: Config Parameters Reference (All Parameters Shown) ---
    $paramCols = [System.Collections.Generic.List[hashtable]]::new()
    $paramCols.Add(@{ Name = "Rank";        Width = 4;           Prop = "Rank";     Kind = "rank" })
    $paramCols.Add(@{ Name = "Config";      Width = $cfgIdWidth; Prop = "ConfigId"; Kind = "cfg_id" })
    $paramCols.Add(@{ Name = "Gamma";       Width = -6;          Prop = "Gamma";    Kind = "param" })
    $paramCols.Add(@{ Name = "Variance";    Width = -8;          Prop = "VarSpr";   Kind = "param" })
    $paramCols.Add(@{ Name = "Min Ticks";   Width = 9;           Prop = "MinT";     Kind = "param" })
    $paramCols.Add(@{ Name = "Cross Loss";  Width = 10;          Prop = "XTick";    Kind = "param" })
    $paramCols.Add(@{ Name = "Entry Prob";  Width = 10;          Prop = "MaxP";     Kind = "param" })
    $paramCols.Add(@{ Name = "Entry Price"; Width = 11;          Prop = "MaxPx";    Kind = "param" })
    $paramCols.Add(@{ Name = "Threshold";   Width = 9;           Prop = "LLTh";     Kind = "param" })
    $paramCols.Add(@{ Name = "Window Ms";   Width = 9;           Prop = "LLWin";    Kind = "param" })
    $paramCols.Add(@{ Name = "Cooldown Ms"; Width = 11;          Prop = "LLCd";     Kind = "param" })
    $paramCols.Add(@{ Name = "Direction";   Width = 9;           Prop = "LLDir";    Kind = "param" })
    $paramCols.Add(@{ Name = "Hedge Skew";  Width = 10;          Prop = "HSkew";      Kind = "param" })
    $paramCols.Add(@{ Name = "Tier 1 Cap";  Width = 10;          Prop = "T1Cap";      Kind = "param" })
    $paramCols.Add(@{ Name = "T1 Trigger";  Width = 10;          Prop = "T1Trig";     Kind = "param" })
    $paramCols.Add(@{ Name = "Entry Delay"; Width = 11;          Prop = "EntryDelay"; Kind = "param" })
    $paramCols.Add(@{ Name = "Entry Cut";   Width = 9;           Prop = "EntryCut";   Kind = "param" })
    if ($showKelly) {
        $paramCols.Add(@{ Name = "Bankroll"; Width = -14; Prop = "Bankroll";  Kind = "param" })
        $paramCols.Add(@{ Name = "Kelly c";  Width = 7;   Prop = "KellyFrac"; Kind = "param" })
    }
    if ($showFeeFloor)    { $paramCols.Add(@{ Name = "Fee Floor";  Width = 9;  Prop = "FeeFloor"; Kind = "param" }) }
    if ($showHyst)        { $paramCols.Add(@{ Name = "Hysteresis"; Width = 10; Prop = "Hyst";     Kind = "param" }) }
    if ($showToxicSpread) { $paramCols.Add(@{ Name = "Toxic Spr";  Width = 9;  Prop = "ToxicSpr"; Kind = "param" }) }
    if ($showToxicUsd)    { $paramCols.Add(@{ Name = "Toxic USD";  Width = 9;  Prop = "ToxicUsd"; Kind = "param" }) }
    if ($showToxicWin)    { $paramCols.Add(@{ Name = "Toxic Win";  Width = 9;  Prop = "ToxicWin"; Kind = "param" }) }
    if ($showAdmitCancel) { $paramCols.Add(@{ Name = "Admit Cxl";  Width = 9;  Prop = "AdmitCxl"; Kind = "param" }) }
    if ($showToxicTol)    { $paramCols.Add(@{ Name = "Flat Tol";   Width = 8;  Prop = "ToxicTol"; Kind = "param" }) }
    if ($showLeg1Cap)     { $paramCols.Add(@{ Name = "Leg1 Cap";   Width = 8;  Prop = "Leg1Cap";  Kind = "param" }) }
    if ($showLeg2Edge)    { $paramCols.Add(@{ Name = "L2 Edge";    Width = 8;  Prop = "Leg2Edge"; Kind = "param" }) }
    if ($showLeg2Mode)    { $paramCols.Add(@{ Name = "L2 Mode";    Width = 15; Prop = "Leg2Mode"; Kind = "param" }) }
    if ($showLeg2Tau)     { $paramCols.Add(@{ Name = "L2 Tau";     Width = 7;  Prop = "Leg2Tau";  Kind = "param" }) }

    # --- Table B: Config Leaderboard (Logical Flow: Deployed -> Pairs -> Returned -> Win -> Gross ROI / P&L -> Fees -> Net @ 0% Rebate -> Rebate @ 3% -> Net @ 3% Rebate) ---
    $metricCols = [System.Collections.Generic.List[hashtable]]::new()
    $metricCols.Add(@{ Name = "Rank";            Width = 4;           Prop = "Rank";       Kind = "rank" })
    $metricCols.Add(@{ Name = "Config";          Width = $cfgIdWidth; Prop = "ConfigId";   Kind = "cfg_id" })
    $metricCols.Add(@{ Name = "Deployed";        Width = 9;           Prop = "VolumeIn";   NumProp = "VolumeInNum";    Kind = "money" })
    $metricCols.Add(@{ Name = "Pairs";           Width = 7;           Prop = "Pairs";      NumProp = "PairsNum";       Kind = "float" })
    $metricCols.Add(@{ Name = "Returned";        Width = 9;           Prop = "CloseVol";   NumProp = "CloseVolumeNum"; Kind = "money" })
    $metricCols.Add(@{ Name = "Win";             Width = 5;           Prop = "WinRate";    NumProp = "WinRatePct";     Kind = "winrate" })
    $metricCols.Add(@{ Name = "Gross ROI / P&L"; Width = 18;          Prop = "GrossPnl";   NumProp = "GrossPnlNum";    PctProp = "GrossPctNum"; Kind = "pnl_pct" })
    $metricCols.Add(@{ Name = "Fees";            Width = 8;           Prop = "Fees";       NumProp = "FeesNum";        Kind = "fee" })
    $metricCols.Add(@{ Name = "Net @ 0% Rebate"; Width = 18;          Prop = "Net0Plain";  NumProp = "NetPnLNum";      PctProp = "Net0PctNum";  Kind = "pnl_pct_bold" })
    $metricCols.Add(@{ Name = "Rebate @ 3%";     Width = 11;          Prop = "Rebate";     NumProp = "RebateNum";      Kind = "rebate_dollar" })
    $metricCols.Add(@{ Name = "Net @ 3% Rebate"; Width = 18;          Prop = "NetPlusReb"; NumProp = "NetPlusRebNum";  PctProp = "NetPctNum";   Kind = "pnl_pct_bold" })
    if ($showKelly) {
        $metricCols.Add(@{ Name = "End Equity"; Width = 10; Prop = "EndEquity"; NumProp = "EndEquityNum"; Kind = "money" })
    }

    function Format-TableHeaderLine {
        param(
            [System.Collections.Generic.List[hashtable]]$Columns,
            [bool]$Colorize
        )
        $sep = if ($Colorize) { Format-ColorText -Text " │ " -Code $AnsiGray } else { " | " }
        $cells = foreach ($col in $Columns) {
            $w = [Math]::Abs([int]$col.Width)
            $leftAlign = ([int]$col.Width -lt 0)
            $cell = if ($leftAlign) { $col.Name.PadRight($w) } else { $col.Name.PadLeft($w) }
            if ($Colorize) { Format-ColorText -Text $cell -Code $AnsiBoldWhite } else { $cell }
        }
        return ("  " + ($cells -join $sep))
    }

    function Format-TableDashLine {
        param(
            [System.Collections.Generic.List[hashtable]]$Columns,
            [bool]$Colorize
        )
        $sep = if ($Colorize) { "─┼─" } else { "-+-" }
        $parts = foreach ($col in $Columns) {
            $w = [Math]::Abs([int]$col.Width)
            ("-" * $w)
        }
        $line = "  " + ($parts -join $sep)
        if ($Colorize) { return (Format-ColorText -Text $line -Code $AnsiGray) }
        return $line
    }

    function Format-TableDataRow {
        param(
            [System.Collections.Generic.List[hashtable]]$Columns,
            [int]$RankNum,
            [PSCustomObject]$Row,
            [bool]$Colorize
        )
        $sep = if ($Colorize) { Format-ColorText -Text " │ " -Code $AnsiGray } else { " | " }
        $cells = [System.Collections.Generic.List[string]]::new()
        foreach ($col in $Columns) {
            $w = [Math]::Abs([int]$col.Width)
            $leftAlign = ([int]$col.Width -lt 0)
            switch ($col.Kind) {
                "rank" {
                    $medal = switch ($RankNum) {
                        1 { "🥇" }
                        2 { "🥈" }
                        3 { "🥉" }
                        default { $RankNum.ToString($inv) }
                    }
                    $raw = $medal.PadLeft($w)
                    if ($Colorize) {
                        if ($RankNum -eq 1) {
                            $cells.Add((Format-ColorText -Text $raw -Code $AnsiBoldYellow))
                        } elseif ($RankNum -eq 2) {
                            $cells.Add((Format-ColorText -Text $raw -Code $AnsiBoldWhite))
                        } elseif ($RankNum -eq 3) {
                            $cells.Add((Format-ColorText -Text $raw -Code $AnsiYellow))
                        } else {
                            $cells.Add($raw)
                        }
                    } else {
                        $cells.Add($raw)
                    }
                }
                "cfg_id" {
                    $raw = ([string]$Row.($col.Prop)).PadLeft($w)
                    if ($Colorize) {
                        $cells.Add((Format-ColorText -Text $raw -Code $AnsiCyan))
                    } else {
                        $cells.Add($raw)
                    }
                }
                "param" {
                    $valStr = [string]$Row.($col.Prop)
                    $padded = if ($leftAlign) { $valStr.PadRight($w) } else { $valStr.PadLeft($w) }
                    if ($Colorize) {
                        $pColor = Get-ParamStateColor -Val $valStr -DefaultColor $AnsiBoldWhite
                        $cells.Add((Format-ColorText -Text $padded -Code $pColor))
                    } else {
                        $cells.Add($padded)
                    }
                }
                { $_ -in @("int", "float", "qty", "money") } {
                    $valStr = [string]$Row.($col.Prop)
                    $cells.Add($(if ($leftAlign) { $valStr.PadRight($w) } else { $valStr.PadLeft($w) }))
                }
                { $_ -in @("pnl_pct", "pnl_pct_bold") } {
                    if ($Colorize) {
                        $isBold = ($col.Kind -eq "pnl_pct_bold")
                        $cells.Add((Format-SignedPnlWithPctCell -Value ([double]$Row.($col.NumProp)) -Pct ([double]$Row.($col.PctProp)) -Width $w -Bold $isBold -IncludeDollar $true -Decimals 2 -Culture $inv))
                    } else {
                        $cells.Add(([string]$Row.($col.Prop)).PadLeft($w))
                    }
                }
                { $_ -in @("rebate", "rebate_dollar") } {
                    if ($Colorize) {
                        $withDollar = ($col.Kind -eq "rebate_dollar")
                        $cells.Add((Format-RebateCell -Value ([double]$Row.($col.NumProp)) -Width $w -Bold $false -IncludeDollar $withDollar -Decimals 2 -Culture $inv))
                    } else {
                        $cells.Add(([string]$Row.($col.Prop)).PadLeft($w))
                    }
                }
                "fee" {
                    if ($Colorize) {
                        $cells.Add((Format-FeeCell -FeePaidPositive ([double]$Row.($col.NumProp)) -Width $w -Bold $false -IncludeDollar $true -Decimals 2 -Culture $inv))
                    } else {
                        $cells.Add(([string]$Row.($col.Prop)).PadLeft($w))
                    }
                }
                "winrate" {
                    if ($Colorize) {
                        $cells.Add((Format-WinRateCell -Pct ([double]$Row.WinRatePct) -Width $w -Bold $false -Culture $inv))
                    } else {
                        $cells.Add(([string]$Row.WinRate).PadLeft($w))
                    }
                }
            }
        }
        return ("  " + ($cells -join $sep))
    }

    $summaryPath = Join-Path $sweepDir "summary.txt"

    # -----------------------------------------------------------------------
    # Build Plain-Text Summary Lines (for summary.txt) & Color Console Output
    # -----------------------------------------------------------------------
    $plainSummary = [System.Collections.Generic.List[string]]::new()
    $plainSummary.Add("=" * 100)
    $plainSummary.Add(("SWEEP COMPLETE | Started: {0} | Total Elapsed: {1:F2}s | Avg/Config: {2:F2}s | Throughput: {3}" -f $sweepStartedStamp, $totalElapsedSec, $avgConfigSec, $throughputText))
    $plainSummary.Add(("Captures: {0} ({1}w total) | V_max=`${2} | Base={3}sh | MaxPair=`${4} | Decay={5}" -f $captures.Count, $totalWindows, $VMax, $BaseSize, $maxPairFormatted, $QueueDecay))
    $plainSummary.Add(("Latency  : {0} ms wire delay on place and cancel (--latency-ms)" -f $latencyMsVal))
    if ($isMultiCapture) {
        $plainSummary.Add("Included Captures:")
        for ($ci = 0; $ci -lt $captures.Count; $ci++) {
            $c = $captures[$ci]
            $winTag = if ($c.Windows -gt 0) { "{0}w" -f $c.Windows } else { "?w" }
            $plainSummary.Add(("  [{0}] {1}.jsonl ({2})" -f ($ci + 1), $c.Label, $winTag))
        }
    } else {
        $plainSummary.Add(("Input: {0}" -f $captures[0].Path))
    }
    if (-not [string]::IsNullOrWhiteSpace($InputList)) {
        $plainSummary.Add(("InputList: {0} ({1}w, chronological)" -f $InputList, $totalWindows))
    }
    if ($SampleWindows -gt 0) {
        $plainSummary.Add(("Sample   : Mode={0} | Split={1} ({2}w) | Seed={3} | Order gates DEFERRED (IS_NET_0_USD..MAX_DD_PCT)" -f $SampleMode, $SampleSplit, $totalWindows, $SampleSeed))
    } elseif ($effectiveDeferOrderGates) {
        $plainSummary.Add("Sample   : Full set with order gates DEFERRED (IS_NET_0_USD..MAX_DD_PCT)")
    }
    $plainSummary.Add(("Output Dir: {0}" -f $sweepDir))
    $plainSummary.Add("=" * 100)
    $plainSummary.Add("")
    $plainSummary.Add("CONFIG PARAMETERS (ranked by Net @ 0% Rebate desc)")
    $plainSummary.Add((Format-TableHeaderLine -Columns $paramCols -Colorize $false))
    $plainSummary.Add((Format-TableDashLine -Columns $paramCols -Colorize $false))
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        $plainSummary.Add((Format-TableDataRow -Columns $paramCols -RankNum ($ri + 1) -Row $sorted[$ri] -Colorize $false))
    }
    $plainSummary.Add((Format-TableDashLine -Columns $paramCols -Colorize $false))
    $plainSummary.Add("")
    $plainSummary.Add("CONFIG LEADERBOARD - PERFORMANCE METRICS (sorted by Net @ 0% Rebate desc)")
    $plainSummary.Add((Format-TableHeaderLine -Columns $metricCols -Colorize $false))
    $plainSummary.Add((Format-TableDashLine -Columns $metricCols -Colorize $false))
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        $plainSummary.Add((Format-TableDataRow -Columns $metricCols -RankNum ($ri + 1) -Row $sorted[$ri] -Colorize $false))
    }
    $plainSummary.Add((Format-TableDashLine -Columns $metricCols -Colorize $false))
    $plainSummary.Add("  Win = windows won / windows with results at 0% floor; n/a = no window results")
    $plainSummary.Add("  Split = seeded random 70/30 over window order; Out Sample is the median of repeated shuffles, not the last 30% of the file. Max Drawdown is peak-to-trough on the chronological equity curve. The Method column names the split each row used: random-median, chronological when only capture totals existed, or none when the series was too short.")
    $plainSummary.Add("  Chron Ret % = chronological tail retention, per window (CHRON_RET_PCT) / random-split median retention (diagnostic). OOS_NET_0_USD uses the random median. Two splits answer two questions: stability vs decay over time.")
    $plainSummary.Add("")
    $plainSummary.Add("  STRATEGY VERIFICATION - G1-G6 SURVIVAL GATES (semantic IDs; Dual 0% Floor vs. 3% Tier-1)")
    $plainSummary.Add(("  MIN_WIN_N>={0} windows | IS_NET_0_USD>`$0 | OOS_NET_0_USD>`$0 | CHRON_RET_PCT>=50% (per window) | MAX_DD_PCT<=25% (needs IS_NET_0_USD) | NBR_PCT>=60% | Drag/Tail = statistic only, never blocks | QueueDecay={1} (promotion requires conservative)" -f $script:MinValidationWindows, $QueueDecay))
    $plainSummary.Add(("  Split: seeded random 70/30 over window order (seed {0}, {1} repeats) | In/Out Sample = median repeat unless Method reads chronological | CHRON_RET_PCT = chronological tail, per window | MAX_DD_PCT = peak-to-trough of chronological equity, percent of peak equity (see docs/survival-gate-audit.md)" -f $script:OosSplitSeed, $script:OosSplitRepeats))
    $plainSummary.Add(("  IDs replace the old G1-G6 labels (G1=IS_NET_0_USD, G2=OOS_NET_0_USD, G3=CHRON_RET_PCT, G4=MAX_DD_PCT, G5 removed, G6=NBR_PCT). MIN_WIN_N below {0} windows reads UNDERPOWERED(MIN_WIN_N), neither a pass nor a failure. Fill count is a diagnostic, not a gate." -f $script:MinValidationWindows))
    if (-not $isMultiCapture) {
        $plainSummary.Add("  NOTE: single-capture run - In Sample / Out Sample + Max Drawdown report N/A. Re-run with -AllCaptures (or multi -InputPath) for full walk-forward verdicts.")
    }
    # 24 keeps a two-space gap even for the 23-character UNDERPOWERED(MIN_WIN_N) verdict cell.
    $vWidths = @(4, 5, 10, 10, 13, 12, 11, 9, 24)
    $vFmtParts = for ($vi = 0; $vi -lt $vWidths.Count; $vi++) { "{$vi,$($vWidths[$vi])}" }
    $vFmt = $vFmtParts -join " "
    $vHeaders = @("Rank", "Tier", "In Sample", "Out Sample", "Chron Ret %", "Max Drawdown", "Drag / Tail", "Neighbors", "Verdict")
    $vDashes = @($vWidths | ForEach-Object { "-" * $_ })
    $plainSummary.Add(("  " + ($vFmt -f $vHeaders)))
    $plainSummary.Add(("  " + ($vFmt -f $vDashes)))
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        $r = $sorted[$ri]
        $dragPlainText = if ([double]::IsNaN([double]$r.TailDragNum)) { "{0:F0}%" -f [double]$r.DragNum } else { "{0:F0}%/{1:F0}%" -f [double]$r.DragNum, [double]$r.TailDragNum }
        foreach ($tierSpec in @(
            @{ Tag = "0%"; IS = $r.ISNum;  OOS = $r.OOSNum;  Ret = $r.ChronRetainNum;  RetR = $r.RetainNum;  DD = $r.MaxDDNum;  Nbr = $r.NbrNum;  ISG = $r.IS_NET_0_USD;   OOSG = $r.OOS_NET_0_USD;   RetG = $r.CHRON_RET_PCT;  DDG = $r.MAX_DD_PCT;  Ver = $r.Verdict  },
            @{ Tag = "3%"; IS = $r.ISNum3; OOS = $r.OOSNum3; Ret = $r.ChronRetainNum3; RetR = $r.RetainNum3; DD = $r.MaxDDNum3; Nbr = $r.NbrNum3; ISG = $r.IS_NET_0_USD_3; OOSG = $r.OOS_NET_0_USD_3; RetG = $r.CHRON_RET_PCT_3; DDG = $r.MAX_DD_PCT_3; Ver = $r.Verdict3 }
        )) {
            $isS = if ($tierSpec.ISG -eq "DEFERRED") { 'deferred'.PadLeft(10) } elseif ([double]::IsNaN($tierSpec.IS)) { 'n/a'.PadLeft(10) } else { (Format-GateMoneyText -Value ([double]$tierSpec.IS) -Culture $inv).PadLeft(10) }
            $oosS = if ($tierSpec.OOSG -eq "DEFERRED") { 'deferred'.PadLeft(10) } elseif ([double]::IsNaN($tierSpec.OOS)) { 'n/a'.PadLeft(10) } else { (Format-GateMoneyText -Value ([double]$tierSpec.OOS) -Culture $inv).PadLeft(10) }
            $retS = if ($tierSpec.RetG -eq "DEFERRED") { 'deferred'.PadLeft(13) } elseif ([double]::IsNaN($tierSpec.Ret) -or [double]::IsInfinity($tierSpec.Ret)) { 'n/a'.PadLeft(13) } else { (("{0:F0}%/{1:F0}%" -f $tierSpec.Ret, $tierSpec.RetR).PadLeft(13)) }
            $ddS = if ($tierSpec.DDG -eq "DEFERRED") { 'deferred'.PadLeft(12) } elseif ([double]::IsNaN($tierSpec.DD)) { 'n/a'.PadLeft(12) } else { (("{0:F0}%" -f $tierSpec.DD).PadLeft(12)) }
            $dragS = $dragPlainText.PadLeft(11)
            $nbrS = if ([double]::IsNaN($tierSpec.Nbr)) { 'n/a'.PadLeft(9) } else { (("{0:F0}%" -f $tierSpec.Nbr).PadLeft(9)) }
            $plainSummary.Add(("  " + ($vFmt -f @(($ri + 1).ToString($inv).PadLeft(4), $tierSpec.Tag.PadLeft(5), $isS, $oosS, $retS, $ddS, $dragS, $nbrS, ([string]$tierSpec.Ver).PadLeft(24)))))
        }
    }
    $plainSummary.Add(("  " + ($vFmt -f $vDashes)))
    $approved0Count = @($sorted | Where-Object { $_.Verdict -eq "APPROVED" }).Count
    $approved3Count = @($sorted | Where-Object { $_.Verdict3 -eq "APPROVED" }).Count
    $underpoweredCount = @($sorted | Where-Object { $_.Verdict -eq "UNDERPOWERED(MIN_WIN_N)" -or $_.Verdict3 -eq "UNDERPOWERED(MIN_WIN_N)" }).Count
    $plainSummary.Add(("  Verdicts: @0% {0}/{3} APPROVED | @3% {1}/{3} APPROVED | {2} UNDERPOWERED(<{4} windows) | FAIL(ID) = first failed gate, in ID order | NEEDS-OOS = re-run multi-capture | N/A = inputs incomplete" -f $approved0Count, $approved3Count, $underpoweredCount, $sorted.Count, $script:MinValidationWindows))
    # Split diagnostics: the inputs behind OOS_NET_0_USD (random median) and CHRON_RET_PCT (chronological tail).
    # Saved so a reader can reproduce Chron Ret % after the run ends.
    $plainSummary.Add("")
    $plainSummary.Add("  SPLIT DIAGNOSTICS - OOS_NET_0_USD random-median and CHRON_RET_PCT chronological-tail inputs, per config and tier")
    $diagCell = { param($v, $w) if ($null -eq $v -or [double]::IsNaN([double]$v) -or [double]::IsInfinity([double]$v)) { 'n/a'.PadLeft($w) } else { (Format-GateMoneyText -Value ([double]$v) -Culture $inv).PadLeft($w) } }
    $diagWidths = @(4, 5, 8, 8, 13, 13, 13, 14)
    $diagHeaderCells = @("Rank", "Tier", "IS-Win", "OOS-Win", "OOS p10", "ChronOOS", "ChronIS", "Method")
    $diagHeaderLine = for ($ci = 0; $ci -lt $diagWidths.Count; $ci++) { $diagHeaderCells[$ci].PadLeft($diagWidths[$ci]) }
    $plainSummary.Add(("  " + ($diagHeaderLine -join " ")))
    $plainSummary.Add(("  " + (($diagWidths | ForEach-Object { '-' * $_ }) -join " ")))
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        $r = $sorted[$ri]
        $isWinText = if ([double]::IsNaN([double]$r.ISWindows) -or [double]$r.ISWindows -le 0) { 'n/a' } else { [string]$r.ISWindows }
        $oosWinText = if ([double]::IsNaN([double]$r.OOSWindows) -or [double]$r.OOSWindows -le 0) { 'n/a' } else { [string]$r.OOSWindows }
        foreach ($diagTier in @(
            @{ Tag = "0%"; P10 = $r.OOSP10Num; COOS = $r.ChronOOSNum; CIS = $r.ChronISNum },
            @{ Tag = "3%"; P10 = $r.OOSP10Num3; COOS = $r.ChronOOSNum3; CIS = $r.ChronISNum3 }
        )) {
            $plainSummary.Add(("  " + ((
                ($ri + 1).ToString($inv).PadLeft(4), $diagTier.Tag.PadLeft(5), $isWinText.PadLeft(8), $oosWinText.PadLeft(8),
                (& $diagCell $diagTier.P10 13), (& $diagCell $diagTier.COOS 13), (& $diagCell $diagTier.CIS 13),
                ([string]$r.SplitMethod).PadLeft(14)) -join " "))) 
        }
    }
    # Write the leaderboard before printing, so an interrupted console dump still leaves the ranked artifact.
    $plainSummary | Set-Content -LiteralPath $summaryPath -Encoding utf8

    # Write per-run JSON record and update the cumulative sweep coverage ledger.
    $axisDefaultsMap = @{
        "gamma"                      = $defaultGammaStr
        "var_spreads"                = $defaultVarStr
        "min_ticks"                  = $defaultMinTicksStr
        "cross_losses"               = $defaultCrossLossStr
        "max_entry_probs"            = $defaultEntryProbStr
        "max_entry_prices"           = $defaultEntryPriceStr
        "ll_thresholds"              = $defaultLLThreshStr
        "ll_windows"                 = $defaultLLWinStr
        "ll_cooldowns"               = $defaultLLCdStr
        "ll_directionals"            = $defaultLLDirStr
        "hedge_skews"                = $defaultHedgeSkewStr
        "cap_tier1"                  = $defaultCapTier1Str
        "t1_triggers"                = $defaultT1TrigStr
        "entry_delays"               = $defaultEntryDelayStr
        "entry_cutoffs"              = $defaultEntryCutoffStr
        "fee_spread_floors"          = $defaultFeeFloorStr
        "hysteresis_tick_buffers"    = $defaultHystStr
        "toxic_entry_spreads"        = $defaultToxicSprStr
        "toxic_entry_usd_flows"      = $defaultToxicUsdStr
        "toxic_entry_flow_windows"   = $defaultToxicWinStr
        "admit_cancel_orders"        = $defaultAdmitCxlStr
        "toxic_entry_flat_tols"      = $defaultToxicTolStr
        "leg1_max_notionals"         = $defaultLeg1CapStr
        "leg2_profit_cross_edges"    = $defaultLeg2EdgeStr
        "leg2_profit_cross_modes"    = $defaultLeg2ModeStr
        "leg2_profit_cross_max_taus" = $defaultLeg2TauStr
        "bankrolls"                  = "off"
        "kelly_fractions"            = "off"
    }
    $sweptAxesRecord = [ordered]@{}
    $fixedAxesRecord = [ordered]@{}
    foreach ($an in $axisNames) {
        $vals = @($axisMap[$an] | ForEach-Object { [string]$_ })
        $defVal = [string]$axisDefaultsMap[$an]
        if ($vals.Count -gt 1 -or ($vals.Count -eq 1 -and $vals[0] -ne $defVal)) {
            $sweptAxesRecord[$an] = $vals
        } else {
            $fixedAxesRecord[$an] = $vals
        }
    }
    $stageHint = if (-not [string]::IsNullOrWhiteSpace($InputList)) { "stage2-holdback" }
        elseif ($SampleWindows -gt 0) { "stage1-primary" }
        elseif ($Quick) { "quick" }
        elseif ($isMultiCapture) { "stage3-full-chrono" }
        else { "single-capture" }
    $topRow = if ($sorted.Count -gt 0) { $sorted[0] } else { $null }
    $topResultObj = if ($null -ne $topRow) {
        [ordered]@{
            config_id     = [string]$topRow.ConfigId
            net0_usd      = [Math]::Round([double]$topRow.NetPnLNum, 4)
            roi0_pct      = if ([double]::IsNaN([double]$topRow.Net0PctNum)) { $null } else { [Math]::Round([double]$topRow.Net0PctNum * 100.0, 2) }
            verdict       = [string]$topRow.Verdict
            drag_pct      = if ([double]::IsNaN([double]$topRow.DragNum)) { $null } else { [Math]::Round([double]$topRow.DragNum, 2) }
            tail_drag_pct = if ([double]::IsNaN([double]$topRow.TailDragNum)) { $null } else { [Math]::Round([double]$topRow.TailDragNum, 2) }
        }
    } else { $null }
    # Split diagnostics per configuration and tier. NaN and infinity become null so the JSON stays valid.
    $diagNum = { param($v) if ($null -eq $v -or [double]::IsNaN([double]$v) -or [double]::IsInfinity([double]$v)) { $null } else { [Math]::Round([double]$v, 4) } }
    $splitDiagRecords = @(foreach ($r in $sorted) {
        [ordered]@{
            config_id          = [string]$r.ConfigId
            split_method       = [string]$r.SplitMethod
            # 0 windows means no split was computed, which the summary prints as n/a. Store null, not 0.
            is_windows         = if ($r.ISWindows -gt 0) { [int]$r.ISWindows } else { $null }
            oos_windows        = if ($r.OOSWindows -gt 0) { [int]$r.OOSWindows } else { $null }
            random             = [ordered]@{ is = (& $diagNum $r.ISNum); oos = (& $diagNum $r.OOSNum); oos_p10 = (& $diagNum $r.OOSP10Num) }
            chronological      = [ordered]@{ is = (& $diagNum $r.ChronISNum); oos = (& $diagNum $r.ChronOOSNum) }
            random_3pct        = [ordered]@{ is = (& $diagNum $r.ISNum3); oos = (& $diagNum $r.OOSNum3); oos_p10 = (& $diagNum $r.OOSP10Num3) }
            chronological_3pct = [ordered]@{ is = (& $diagNum $r.ChronISNum3); oos = (& $diagNum $r.ChronOOSNum3) }
        }
    })
    $runRecordObj = [PSCustomObject]@{
        schema_version = 1
        run_id         = [System.IO.Path]::GetFileName($sweepDir)
        completed_utc  = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
        sweep_dir      = $sweepDir
        stage_hint     = $stageHint
        windows        = [int]$totalWindows
        captures       = [int]$captures.Count
        configs_run    = [int]$sorted.Count
        sample         = [ordered]@{
            windows           = [int]$SampleWindows
            seed              = [int]$SampleSeed
            mode              = [string]$SampleMode
            split             = [string]$SampleSplit
            input_list        = $(if ([string]::IsNullOrWhiteSpace($InputList)) { $null } else { [string]$InputList })
            defer_order_gates = [bool]$effectiveDeferOrderGates
        }
        session        = [ordered]@{
            v_max                   = [int]$VMax
            base_size               = [int]$BaseSize
            max_combined_bid_micro  = [uint64]$MaxCombinedBidMicro
            queue_decay             = [string]$QueueDecay
            latency_ms              = [int]$latencyMsVal
        }
        swept_axes     = $sweptAxesRecord
        fixed_axes     = $fixedAxesRecord
        top_result     = $topResultObj
        split_diagnostics = $splitDiagRecords
    }
    $runRecordPath = Join-Path $sweepDir "sweep-run-record.json"
    ($runRecordObj | ConvertTo-Json -Depth 10) | Set-Content -LiteralPath $runRecordPath -Encoding utf8
    $ledgerUpdatedMsg = $null
    if (-not $NoLedger) {
        $resolvedLedgerPath = if ([string]::IsNullOrWhiteSpace($LedgerPath)) {
            Join-Path (Join-Path $logsRoot "sweeps") "sweep-ledger.json"
        } elseif ([System.IO.Path]::IsPathRooted($LedgerPath)) {
            $LedgerPath
        } else {
            Join-Path $origPwd $LedgerPath
        }
        $updatedLedger = Update-SweepLedger -LedgerPath $resolvedLedgerPath -RunRecord $runRecordObj -CatalogAxes $axisNames -AxisDefaults $axisDefaultsMap
        $ledgerUpdatedMsg = "📒 Ledger updated: {0}/{1} axes tested -> {2}" -f $updatedLedger.coverage.tested_count, $updatedLedger.coverage.total_axes, $resolvedLedgerPath
    }

    # Print Completion Banner to Console
    Write-Host ""
    Write-Host $majorRule
    Write-Host (Format-ColorText -Text ("🏁 SWEEP COMPLETE  |  Total Elapsed: {0:F2}s  |  Avg/Config: {1:F2}s  |  Throughput: {2}" -f $totalElapsedSec, $avgConfigSec, $throughputText) -Code $AnsiBoldCyan)
    Write-Host ("Summary File : {0}" -f $summaryPath)
    Write-Host $majorRule

    # Table 1: Config Parameters Reference
    Write-Host ""
    Write-Host (Format-ColorText -Text "⚙️  CONFIG PARAMETERS (ranked by Net @ 0% Rebate desc)" -Code $AnsiBoldCyan)
    Write-Host (Format-TableHeaderLine -Columns $paramCols -Colorize $true)
    Write-Host (Format-TableDashLine -Columns $paramCols -Colorize $true)
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        Write-Host (Format-TableDataRow -Columns $paramCols -RankNum ($ri + 1) -Row $sorted[$ri] -Colorize $true)
    }
    Write-Host (Format-TableDashLine -Columns $paramCols -Colorize $true)

    # Table 2: Config Leaderboard (Performance Metrics matching per-config subtotals)
    Write-Host ""
    Write-Host (Format-ColorText -Text "🏆 CONFIG LEADERBOARD (sorted by Net @ 0% Rebate desc)" -Code $AnsiBoldCyan)
    Write-Host (Format-TableHeaderLine -Columns $metricCols -Colorize $true)
    Write-Host (Format-TableDashLine -Columns $metricCols -Colorize $true)
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        Write-Host (Format-TableDataRow -Columns $metricCols -RankNum ($ri + 1) -Row $sorted[$ri] -Colorize $true)
    }
    Write-Host (Format-TableDashLine -Columns $metricCols -Colorize $true)
    Write-Host (Format-ColorText -Text "  Win = windows won / windows with results at 0% floor; n/a = no window results" -Code $AnsiGray)

    # Print Strategy Verification table (same fixed-width contract: static columns, padded badges)
    Write-Host ""
    Write-Host (Format-ColorText -Text "🛡️  STRATEGY VERIFICATION - G1-G6 SURVIVAL GATES (semantic IDs; Dual 0% Floor vs. 3% Tier-1)" -Code $AnsiBoldCyan)
    Write-Host (Format-ColorText -Text ("  MIN_WIN_N>={0} windows | IS_NET_0_USD>`$0 | OOS_NET_0_USD>`$0 | CHRON_RET_PCT>=50% (per window) | MAX_DD_PCT<=25% (needs IS_NET_0_USD) | NBR_PCT>=60% | Drag/Tail = statistic only, never blocks" -f $script:MinValidationWindows) -Code $AnsiGray)
    Write-Host (Format-ColorText -Text ("  MIN_WIN_N below {0} completed windows reads UNDERPOWERED(MIN_WIN_N), not PASS or FAIL (gate cells stay measured)." -f $script:MinValidationWindows) -Code $AnsiGray)
    if ($QueueDecay -ne "conservative") {
        Write-Host (Format-ColorText -Text ("  NOTE: QueueDecay={0} (exploratory) - promotion requires -QueueDecay conservative." -f $QueueDecay) -Code $AnsiBoldYellow)
    }
    if (-not $isMultiCapture) {
        Write-Host (Format-ColorText -Text "  NOTE: single-capture run - In Sample / Out Sample + Max Drawdown report N/A. Re-run with -AllCaptures for full walk-forward verdicts." -Code $AnsiYellow)
    }
    Write-Host (Format-ColorText -Text ("  " + ($vFmt -f $vHeaders)) -Code $AnsiBoldWhite)
    Write-Host (Format-ColorText -Text ("  " + ($vFmt -f $vDashes)) -Code $AnsiGray)
    for ($ri = 0; $ri -lt $sorted.Count; $ri++) {
        $r = $sorted[$ri]
        $dragConsoleText = if ([double]::IsNaN([double]$r.TailDragNum)) { "{0:F0}%" -f [double]$r.DragNum } else { "{0:F0}%/{1:F0}%" -f [double]$r.DragNum, [double]$r.TailDragNum }
        foreach ($tierSpec in @(
            @{ Tag = "0%"; IS = $r.ISNum;  OOS = $r.OOSNum;  Ret = $r.ChronRetainNum; RetR = $r.RetainNum;  DD = $r.MaxDDNum;  Nbr = $r.NbrNum;  ISG = $r.IS_NET_0_USD;   OOSG = $r.OOS_NET_0_USD;   RetG = $r.CHRON_RET_PCT;  DDG = $r.MAX_DD_PCT;  NbrG = $r.NBR_PCT;  Ver = $r.Verdict  },
            @{ Tag = "3%"; IS = $r.ISNum3; OOS = $r.OOSNum3; Ret = $r.ChronRetainNum3; RetR = $r.RetainNum3; DD = $r.MaxDDNum3; Nbr = $r.NbrNum3; ISG = $r.IS_NET_0_USD_3; OOSG = $r.OOS_NET_0_USD_3; RetG = $r.CHRON_RET_PCT_3; DDG = $r.MAX_DD_PCT_3; NbrG = $r.NBR_PCT_3; Ver = $r.Verdict3 }
        )) {
            $rkRaw = (($ri + 1).ToString($inv)).PadLeft(4)
            $tierCell = $tierSpec.Tag.PadLeft(5)
            $isCell = Format-GateCell -RawText (Format-GateMoneyText -Value ([double]$tierSpec.IS) -Culture $inv) -Pass ($tierSpec.ISG -eq "PASS") -IsNA ($tierSpec.ISG -eq "N/A") -Width 10 -IsDeferred ($tierSpec.ISG -eq "DEFERRED")
            $oosCell = Format-GateCell -RawText (Format-GateMoneyText -Value ([double]$tierSpec.OOS) -Culture $inv) -Pass ($tierSpec.OOSG -eq "PASS") -IsNA ($tierSpec.OOSG -eq "N/A") -Width 10 -IsDeferred ($tierSpec.OOSG -eq "DEFERRED")
            $retCell = Format-GateCell -RawText ("{0:F0}%/{1:F0}%" -f ([double]$tierSpec.Ret), ([double]$tierSpec.RetR)) -Pass ($tierSpec.RetG -eq "PASS") -IsNA (($tierSpec.RetG -eq "N/A")) -Width 13 -IsDeferred ($tierSpec.RetG -eq "DEFERRED")
            $ddCell = Format-GateCell -RawText ("{0:F0}%" -f ([double]$tierSpec.DD)) -Pass ($tierSpec.DDG -eq "PASS") -IsNA ($tierSpec.DDG -eq "N/A") -Width 12 -IsDeferred ($tierSpec.DDG -eq "DEFERRED")
            # Drag/Tail stays a statistic: neutral gray, never a pass/fail badge.
            $dragCell = Format-ColorText -Text $dragConsoleText.PadLeft(11) -Code $AnsiGray
            $nbrCell = Format-GateCell -RawText ("{0:F0}%" -f ([double]$tierSpec.Nbr)) -Pass ($tierSpec.NbrG -eq "PASS") -IsNA ($tierSpec.NbrG -eq "N/A") -Width 9
            $verCell = Format-VerdictCell -Verdict ([string]$tierSpec.Ver) -Width 24
            Write-Host ("  {0} {1} {2} {3} {4} {5} {6} {7} {8}" -f $rkRaw, $tierCell, $isCell, $oosCell, $retCell, $ddCell, $dragCell, $nbrCell, $verCell)
        }
    }
    Write-Host (Format-ColorText -Text ("  " + ($vFmt -f $vDashes)) -Code $AnsiGray)
    Write-Host ("  Verdicts: @0% {0}/{3} APPROVED  |  @3% {1}/{3} APPROVED  |  {2} UNDERPOWERED(MIN_WIN_N)  |  FAIL(ID) = first failed gate, in ID order  |  NEEDS-OOS = re-run multi-capture" -f $approved0Count, $approved3Count, $underpoweredCount, $sorted.Count)
    if (-not [string]::IsNullOrWhiteSpace($ledgerUpdatedMsg)) {
        Write-Host (Format-ColorText -Text ("  " + $ledgerUpdatedMsg) -Code $AnsiCyan)
    }

    Write-Host ""
}
finally {
    Clear-BottomRightHud
    Pop-Location
}
