<#
.SYNOPSIS
    Run the Stage 5 delay-envelope blocks (20ms Ireland, 5ms London, 60ms Stress) with live terminal progress and ETA.
.DESCRIPTION
    Runs the 12 locked blocks of tournament/stage-5/PLAN.md (71-ie20-ktoxic .. 82-s60-toxscale)
    one at a time on the pinned 903-window Stage 3 pool (0 virgin Stage 6 windows touched).
    Streams live sweep-params.ps1 output directly to the terminal and saves per-block logs.
    Displays overall progress bar, configs completed/remaining, elapsed time, and live ETA before
    and after every block.
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -Phase 5A
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -Resume
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "5A", "5B", "5C")]
    [string]$Phase = "all",
    [string]$BinPath = "target/release/poly-as.exe",
    [int]$Workers = 12,
    [string[]]$Block = @(),
    [string]$PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$PoolSha256 = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F",
    [string]$Root = "logs/sweeps/stage-5",
    [switch]$Resume,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

# Locked 12 blocks of tournament/stage-5/PLAN.md section 3 (42 runs total).
$blocks = @(
    # Phase 5A — Ireland delay (20ms, AWS eu-west-1 smoke test)
    [pscustomobject]@{
        Phase = "5A"; Canon = "71-ie20-ktoxic"; Name = "S5-01b-lat20"; Label = "Ireland 20ms"; Configs = 5
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false")
            KellyHardCap = 100; LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "72-ie20-capscale"; Name = "S5-02b-lat20"; Label = "Ireland 20ms"; Configs = 2
        Args = @{
            Bankrolls = @("750"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            KellyHardCap = 100; LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "73-ie20-ep08tox"; Name = "S5-01c-lat20"; Label = "Ireland 20ms"; Configs = 3
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000"); LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "74-ie20-toxscale"; Name = "S5-02c-lat20"; Label = "Ireland 20ms"; Configs = 4
        Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 20
        }
    }

    # Phase 5B — London delay (5ms, AWS eu-west-2 / euw2-az1 post-KYC/KYB co-location)
    [pscustomobject]@{
        Phase = "5B"; Canon = "75-lon5-ktoxic"; Name = "S5-01b-lat5"; Label = "London 5ms"; Configs = 5
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false")
            KellyHardCap = 100; LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "76-lon5-capscale"; Name = "S5-02b-lat5"; Label = "London 5ms"; Configs = 2
        Args = @{
            Bankrolls = @("750"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            KellyHardCap = 100; LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "77-lon5-ep08tox"; Name = "S5-01c-lat5"; Label = "London 5ms"; Configs = 3
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000"); LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "78-lon5-toxscale"; Name = "S5-02c-lat5"; Label = "London 5ms"; Configs = 4
        Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 5
        }
    }

    # Phase 5C — Upper network stress (60ms)
    [pscustomobject]@{
        Phase = "5C"; Canon = "79-s60-ktoxic"; Name = "S5-01b-lat60"; Label = "Stress 60ms"; Configs = 5
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false")
            KellyHardCap = 100; LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "80-s60-capscale"; Name = "S5-02b-lat60"; Label = "Stress 60ms"; Configs = 2
        Args = @{
            Bankrolls = @("750"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            KellyHardCap = 100; LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "81-s60-ep08tox"; Name = "S5-01c-lat60"; Label = "Stress 60ms"; Configs = 3
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000"); LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "82-s60-toxscale"; Name = "S5-02c-lat60"; Label = "Stress 60ms"; Configs = 4
        Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 60
        }
    }
)

$fixed = @{
    InputList    = $PoolList
    QueueDecay   = "conservative"
    G5ReportOnly = $true
    Workers      = $Workers
    SkipBuild    = $true
    BinPath      = $BinPath
}

function Stop-Run([string]$Message) {
    Write-Host "STOP: $Message" -ForegroundColor Red
    exit 1
}

function Format-Duration([double]$Seconds) {
    if ($Seconds -lt 0) { $Seconds = 0 }
    $ts = [TimeSpan]::FromSeconds([Math]::Round($Seconds))
    if ($ts.Days -gt 0) {
        return ("{0}d {1:00}:{2:00}:{3:00}" -f $ts.Days, $ts.Hours, $ts.Minutes, $ts.Seconds)
    }
    return ("{0:00}:{1:00}:{2:00}" -f [int][Math]::Floor($ts.TotalHours), $ts.Minutes, $ts.Seconds)
}

function Format-ProgressBar([int]$Done, [int]$Total, [int]$Width = 24) {
    if ($Total -le 0) { return ("[" + ("." * $Width) + "]   0.0%") }
    $ratio = [Math]::Min(1.0, [Math]::Max(0.0, $Done / [double]$Total))
    $filled = [int][Math]::Round($ratio * $Width)
    $bar = ("#" * $filled) + ("." * ($Width - $filled))
    return ("[{0}] {1,5:0.0}%" -f $bar, ($ratio * 100.0))
}

function Test-BlockComplete([string]$BlockDir) {
    $summary = Join-Path $BlockDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) { return $false }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) { return $false }
    return ([int]$capturesLine.Matches[0].Groups[1].Value -eq 903)
}

# --- Selection & Pre-flight ----------------------------------------------
if ($Phase -ne "all") {
    $blocks = @($blocks | Where-Object { $_.Phase -eq $Phase })
}

if ($Block.Count -gt 0) {
    $unknown = @($Block | Where-Object { $needle = $_; -not ($blocks | Where-Object { $_.Name -eq $needle -or $_.Canon -eq $needle }) })
    if ($unknown.Count -gt 0) { Stop-Run "unknown block name: $($unknown -join ', ')" }
    $wanted = @($Block | Select-Object -Unique)
    $blocks = @($blocks | Where-Object { $wanted -contains $_.Name -or $wanted -contains $_.Canon })
}

if (-not (Test-Path -LiteralPath $BinPath -PathType Leaf)) {
    Stop-Run "release binary not found at $BinPath. Build it with: cargo build --release -p cli --bin poly-as"
}

if (-not (Test-Path -LiteralPath $PoolList -PathType Leaf)) {
    Stop-Run "pool list not found at $PoolList"
}
$poolRows = @(Get-Content -LiteralPath $PoolList | Where-Object { $_.Trim() -ne "" -and -not $_.TrimStart().StartsWith("#") })
if ($poolRows.Count -ne 903) {
    Stop-Run "pool list holds $($poolRows.Count) rows, expected 903"
}
$poolHash = (Get-FileHash -LiteralPath $PoolList -Algorithm SHA256).Hash.ToUpperInvariant()
if ($poolHash -ne $PoolSha256.ToUpperInvariant()) {
    Stop-Run "pool SHA-256 $poolHash does not match the pinned $PoolSha256"
}

$running = @(Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'" -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    $pids = ($running | ForEach-Object { $_.ProcessId }) -join ", "
    Stop-Run "poly-as.exe is running (pid $pids). Wait for the active capture/process to finish before starting Stage 5."
}

$queuedBlocks = @()
$skippedCount = 0
foreach ($b in $blocks) {
    $dir = Join-Path $Root $b.Name
    if (Test-Path -LiteralPath $dir) {
        if ($Resume -and (Test-BlockComplete $dir)) {
            $skippedCount++
            continue
        }
        Stop-Run "block directory already exists: $dir. Use -Resume to skip completed 903w blocks, or inspect an incomplete directory first."
    }
    $queuedBlocks += $b
}

$totalConfigs = ($queuedBlocks | Measure-Object -Property Configs -Sum).Sum
if ($null -eq $totalConfigs) { $totalConfigs = 0 }
$estSecPerConfig = 385.0
$binHash = (Get-FileHash -LiteralPath $BinPath -Algorithm SHA256).Hash

Write-Host ""
Write-Host "================ STAGE 5 PRE-FLIGHT OK ================" -ForegroundColor Cyan
Write-Host ("Binary   : {0} (SHA-256 {1}...)" -f $BinPath, $binHash.Substring(0, 16))
Write-Host ("Pool     : {0} ({1} rows | SHA-256 {2}...)" -f $PoolList, $poolRows.Count, $poolHash.Substring(0, 12))
Write-Host ("Workers  : {0} | Phase: {1} | Skipped (Resume): {2}" -f $Workers, $Phase, $skippedCount)
Write-Host ("Queued   : {0} blocks | {1} configs | Initial est: ~{2}" -f $queuedBlocks.Count, $totalConfigs, (Format-Duration ($totalConfigs * $estSecPerConfig)))
Write-Host "-------------------------------------------------------"
foreach ($b in $queuedBlocks) {
    Write-Host ("  [{0}] {1,-18} ({2,-14}) | {3,-12} | {4} configs" -f $b.Phase, $b.Canon, $b.Name, $b.Label, $b.Configs)
}
Write-Host "=======================================================" -ForegroundColor Cyan

if ($queuedBlocks.Count -eq 0) {
    Write-Host "All requested Stage 5 blocks are already complete." -ForegroundColor Green
    exit 0
}

if ($DryRun) {
    Write-Host "Dry run: no block started." -ForegroundColor Yellow
    exit 0
}

# --- Run with live streaming output & dynamic ETA ------------------------
$logDir = Join-Path $Root "run-logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$startedUtc = [DateTime]::UtcNow
$stamp = $startedUtc.ToString("yyyyMMddTHHmmssZ")
$doneConfigs = 0
$doneBlocks = 0
$measuredSecTotal = 0.0

foreach ($b in $queuedBlocks) {
    $blockNum = $doneBlocks + 1
    $remConfigsBefore = $totalConfigs - $doneConfigs
    $remBlocksBefore = $queuedBlocks.Count - $doneBlocks
    $elapsedSec = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
    $secPerCfg = if ($doneConfigs -gt 0) { $measuredSecTotal / $doneConfigs } else { $estSecPerConfig }
    $etaRemSec = $remConfigsBefore * $secPerCfg
    $etaFinishLocal = (Get-Date).AddSeconds($etaRemSec).ToString("HH:mm")
    $bar = Format-ProgressBar -Done $doneConfigs -Total $totalConfigs
    $logPath = Join-Path $logDir ("{0}_{1}.log" -f $stamp, $b.Name)

    Write-Host ""
    Write-Host "=========================================================================" -ForegroundColor Cyan
    Write-Host ("STAGE 5 PROGRESS {0} | Configs: {1}/{2} done ({3} left)" -f $bar, $doneConfigs, $totalConfigs, $remConfigsBefore) -ForegroundColor Cyan
    Write-Host ("NOW RUNNING      Block {0}/{1}: {2} ({3}) | {4} | {5} configs" -f $blockNum, $queuedBlocks.Count, $b.Canon, $b.Name, $b.Label, $b.Configs) -ForegroundColor White
    Write-Host ("TIME             Elapsed: {0} | Est. remaining: ~{1} (finish ~{2}) | Blocks left: {3}" -f (Format-Duration $elapsedSec), (Format-Duration $etaRemSec), $etaFinishLocal, $remBlocksBefore) -ForegroundColor Yellow
    Write-Host ("LOG              {0}" -f $logPath) -ForegroundColor DarkGray
    Write-Host "=========================================================================" -ForegroundColor Cyan

    $blockStart = Get-Date
    $argv = @(
        "-InputList", $fixed.InputList,
        "-QueueDecay", $fixed.QueueDecay,
        "-G5ReportOnly",
        "-Workers", [string]$fixed.Workers,
        "-SkipBuild",
        "-BinPath", $fixed.BinPath,
        "-OutputDir", (Join-Path $Root $b.Name)
    )
    foreach ($k in $b.Args.Keys) {
        $v = $b.Args[$k]
        $argv += "-$k"
        $argv += $(if ($v -is [array]) { $v -join "," } else { [string]$v })
    }

    & pwsh -NoProfile -File scripts/sweep-params.ps1 @argv *>&1 | Tee-Object -FilePath $logPath
    if ($LASTEXITCODE -ne 0) {
        Stop-Run ("block {0} ({1}) failed with exit code {2}. Log: {3}" -f $b.Canon, $b.Name, $LASTEXITCODE, $logPath)
    }

    $blockDir = Join-Path $Root $b.Name
    $summary = Join-Path $blockDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) {
        Stop-Run ("block {0} ended without summary.txt. Log: {1}" -f $b.Canon, $logPath)
    }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) {
        Stop-Run ("block {0} summary has no Captures line. Summary: {1}" -f $b.Canon, $summary)
    }
    $summaryRows = [int]$capturesLine.Matches[0].Groups[1].Value
    if ($summaryRows -ne 903) {
        Stop-Run ("block {0} scored {1} windows, expected 903. Summary: {2}" -f $b.Canon, $summaryRows, $summary)
    }

    $blockSec = ((Get-Date) - $blockStart).TotalSeconds
    $measuredSecTotal += $blockSec
    $doneBlocks++
    $doneConfigs += $b.Configs
    $remConfigsAfter = $totalConfigs - $doneConfigs
    $newBar = Format-ProgressBar -Done $doneConfigs -Total $totalConfigs
    $avgSecPerCfg = $measuredSecTotal / $doneConfigs
    $etaAfterSec = $remConfigsAfter * $avgSecPerCfg
    $etaAfterLocal = (Get-Date).AddSeconds($etaAfterSec).ToString("HH:mm")

    Write-Host ("DONE [{0}/{1}] {2} in {3} ({4:n0}s/cfg) | {5} | Remaining: {6} configs (~{7}, ETA {8})" -f $doneBlocks, $queuedBlocks.Count, $b.Canon, (Format-Duration $blockSec), ($blockSec / $b.Configs), $newBar, $remConfigsAfter, (Format-Duration $etaAfterSec), $etaAfterLocal) -ForegroundColor Green
}

$totalSec = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
Write-Host ""
Write-Host "================ STAGE 5 RUN COMPLETE ================" -ForegroundColor Green
Write-Host ("Completed {0} blocks ({1} configs) in {2}." -f $doneBlocks, $doneConfigs, (Format-Duration $totalSec)) -ForegroundColor Green
Write-Host "Next: rebuild dashboard with:"
Write-Host "  py -3 tournament/stage-5/dashboard/build_dashboard.py" -ForegroundColor Cyan
Write-Host "======================================================" -ForegroundColor Green
