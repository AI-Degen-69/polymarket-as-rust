<#
.SYNOPSIS
    Run the Stage 5 delay-envelope & benchmark blocks (20ms Ireland, 5ms London, 60ms Stress) with live 5-second window progress and ETA.
.DESCRIPTION
    Runs the 15 locked blocks of tournament/stage-5/PLAN.md (71-ie20-bench .. 85-s60-toxscale,
    48 configuration runs = 43,344 window replays) one block at a time on the pinned 903-window
    Stage 3 pool (0 virgin Stage 6 windows touched).
    Runs each block via sweep-params.ps1 in a child process while updating live window-by-window
    progress every HeartbeatSeconds (default 5s) directly in the same terminal: block %, total
    Stage 5 %, live windows/sec throughput, block ETA, total ETA, and estimated local finish time.
    Saves full per-block logs under logs/sweeps/stage-5/run-logs/ and prints each block's
    CONFIG LEADERBOARD and STRATEGY VERIFICATION immediately upon block completion.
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
    [int]$HeartbeatSeconds = 5,
    [string[]]$Block = @(),
    [string]$PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$PoolSha256 = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F",
    [string]$Root = "logs/sweeps/stage-5",
    [switch]$Resume,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($HeartbeatSeconds -lt 1) { $HeartbeatSeconds = 1 }

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

$windowsPerConfig = 903

# Locked 15 blocks of tournament/stage-5/PLAN.md section 3 (48 runs = 43,344 window replays).
$blocks = @(
    # Phase 5A — Ireland delay (20ms, AWS eu-west-1 smoke test)
    [pscustomobject]@{
        Phase = "5A"; Canon = "71-ie20-bench"; Name = "S5-00-bench-lat20"; Label = "Ireland 20ms · Bench"; Configs = 2
        Args = @{
            Bankrolls = @("off"); MaxEntryProbs = @("0.7", "0.8"); LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "72-ie20-ktoxic"; Name = "S5-01b-lat20"; Label = "Ireland 20ms"; Configs = 5
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false")
            KellyHardCap = 100; LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "73-ie20-capscale"; Name = "S5-02b-lat20"; Label = "Ireland 20ms"; Configs = 2
        Args = @{
            Bankrolls = @("750"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            KellyHardCap = 100; LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "74-ie20-ep08tox"; Name = "S5-01c-lat20"; Label = "Ireland 20ms"; Configs = 3
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000"); LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "5A"; Canon = "75-ie20-toxscale"; Name = "S5-02c-lat20"; Label = "Ireland 20ms"; Configs = 4
        Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 20
        }
    }

    # Phase 5B — London delay (5ms, AWS eu-west-2 / euw2-az1 post-KYC/KYB co-location)
    [pscustomobject]@{
        Phase = "5B"; Canon = "76-lon5-bench"; Name = "S5-00-bench-lat5"; Label = "London 5ms · Bench"; Configs = 2
        Args = @{
            Bankrolls = @("off"); MaxEntryProbs = @("0.7", "0.8"); LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "77-lon5-ktoxic"; Name = "S5-01b-lat5"; Label = "London 5ms"; Configs = 5
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false")
            KellyHardCap = 100; LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "78-lon5-capscale"; Name = "S5-02b-lat5"; Label = "London 5ms"; Configs = 2
        Args = @{
            Bankrolls = @("750"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            KellyHardCap = 100; LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "79-lon5-ep08tox"; Name = "S5-01c-lat5"; Label = "London 5ms"; Configs = 3
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000"); LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "5B"; Canon = "80-lon5-toxscale"; Name = "S5-02c-lat5"; Label = "London 5ms"; Configs = 4
        Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 5
        }
    }

    # Phase 5C — Upper network stress (60ms)
    [pscustomobject]@{
        Phase = "5C"; Canon = "81-s60-bench"; Name = "S5-00-bench-lat60"; Label = "Stress 60ms · Bench"; Configs = 2
        Args = @{
            Bankrolls = @("off"); MaxEntryProbs = @("0.7", "0.8"); LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "82-s60-ktoxic"; Name = "S5-01b-lat60"; Label = "Stress 60ms"; Configs = 5
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false")
            KellyHardCap = 100; LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "83-s60-capscale"; Name = "S5-02b-lat60"; Label = "Stress 60ms"; Configs = 2
        Args = @{
            Bankrolls = @("750"); KellyFractions = @("0.25", "0.30"); MaxEntryProbs = @("0.8")
            KellyHardCap = 100; LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "84-s60-ep08tox"; Name = "S5-01c-lat60"; Label = "Stress 60ms"; Configs = 3
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000"); LatencyMs = 60
        }
    }
    [pscustomobject]@{
        Phase = "5C"; Canon = "85-s60-toxscale"; Name = "S5-02c-lat60"; Label = "Stress 60ms"; Configs = 4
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

function Format-ProgressBar([double]$Done, [double]$Total, [int]$Width = 20) {
    if ($Total -le 0) { return ("[" + ("." * $Width) + "]   0.0%") }
    $ratio = [Math]::Min(1.0, [Math]::Max(0.0, $Done / $Total))
    $filled = [int][Math]::Round($ratio * $Width)
    $bar = ("#" * $filled) + ("." * ($Width - $filled))
    return ("[{0}] {1,5:0.0}%" -f $bar, ($ratio * 100.0))
}

function Get-CompletedJsonlCount([string]$DirPath) {
    if (-not (Test-Path -LiteralPath $DirPath -PathType Container)) { return 0 }
    try {
        $files = [System.IO.Directory]::GetFiles($DirPath, "*.jsonl", [System.IO.SearchOption]::AllDirectories)
        $cnt = 0
        foreach ($f in $files) {
            if (-not $f.EndsWith(".inprogress.jsonl", [System.StringComparison]::OrdinalIgnoreCase)) {
                $cnt++
            }
        }
        return $cnt
    } catch {
        return 0
    }
}

function Test-BlockComplete([string]$BlockDir) {
    $summary = Join-Path $BlockDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) { return $false }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) { return $false }
    return ([int]$capturesLine.Matches[0].Groups[1].Value -eq 903)
}

function Show-BlockSummary([string]$SummaryPath) {
    $lines = Get-Content -LiteralPath $SummaryPath
    $show = $false
    foreach ($ln in $lines) {
        if ($ln -match "^CONFIG LEADERBOARD|^STRATEGY VERIFICATION") { $show = $true }
        if ($show) { Write-Host ("  " + $ln) -ForegroundColor Gray }
    }
}

# --- Selection & Pre-flight ----------------------------------------------
if ($Phase -ne "all") {
    $blocks = @($blocks | Where-Object { $_.Phase -eq $Phase })
}

if ($Block.Count -gt 0) {
    $Block = @($Block | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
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
$totalWindowsPlanned = $totalConfigs * $windowsPerConfig
$estSecPerConfig = 385.0
$binHash = (Get-FileHash -LiteralPath $BinPath -Algorithm SHA256).Hash

Write-Host ""
Write-Host "================ STAGE 5 PRE-FLIGHT OK ================" -ForegroundColor Cyan
Write-Host ("Binary    : {0} (SHA-256 {1}...)" -f $BinPath, $binHash.Substring(0, 16))
Write-Host ("Pool      : {0} ({1} rows | SHA-256 {2}...)" -f $PoolList, $poolRows.Count, $poolHash.Substring(0, 12))
Write-Host ("Workers   : {0} | Phase: {1} | Heartbeat: {2}s | Skipped (Resume): {3}" -f $Workers, $Phase, $HeartbeatSeconds, $skippedCount)
Write-Host ("Queued    : {0} blocks | {1} configs ({2:n0} window replays) | Initial est: ~{3}" -f $queuedBlocks.Count, $totalConfigs, $totalWindowsPlanned, (Format-Duration ($totalConfigs * $estSecPerConfig)))
Write-Host "-------------------------------------------------------"
foreach ($b in $queuedBlocks) {
    Write-Host ("  [{0}] {1,-18} ({2,-17}) | {3,-19} | {4} configs" -f $b.Phase, $b.Canon, $b.Name, $b.Label, $b.Configs)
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

# --- Run with 5-second live window-by-window ticker & dynamic ETA --------
$logDir = Join-Path $Root "run-logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$startedUtc = [DateTime]::UtcNow
$stamp = $startedUtc.ToString("yyyyMMddTHHmmssZ")
$doneConfigs = 0
$doneBlocks = 0
$doneWindowsCompletedBlocks = 0

foreach ($b in $queuedBlocks) {
    $blockNum = $doneBlocks + 1
    $blockDir = Join-Path $Root $b.Name
    $blockTargetWindows = $b.Configs * $windowsPerConfig
    $logPath = Join-Path $logDir ("{0}_{1}.log" -f $stamp, $b.Name)
    $errLogPath = Join-Path $logDir ("{0}_{1}.stderr.log" -f $stamp, $b.Name)

    Write-Host ""
    Write-Host "================================================================================" -ForegroundColor Cyan
    Write-Host ("START Block {0}/{1}: {2} ({3}) | {4} | {5} configs ({6:n0}w)" -f $blockNum, $queuedBlocks.Count, $b.Canon, $b.Name, $b.Label, $b.Configs, $blockTargetWindows) -ForegroundColor White
    Write-Host ("LOG   {0}" -f $logPath) -ForegroundColor DarkGray
    Write-Host "================================================================================" -ForegroundColor Cyan

    $argv = @(
        "-NoProfile", "-File", "scripts/sweep-params.ps1",
        "-InputList", $fixed.InputList,
        "-QueueDecay", $fixed.QueueDecay,
        "-G5ReportOnly",
        "-Workers", [string]$fixed.Workers,
        "-SkipBuild",
        "-BinPath", $fixed.BinPath,
        "-OutputDir", $blockDir
    )
    foreach ($k in $b.Args.Keys) {
        $v = $b.Args[$k]
        $argv += "-$k"
        $argv += $(if ($v -is [array]) { $v -join "," } else { [string]$v })
    }

    $blockStartUtc = [DateTime]::UtcNow
    $proc = $null
    try {
        $proc = Start-Process -FilePath "pwsh" -ArgumentList $argv -WorkingDirectory $repoRoot `
            -NoNewWindow -PassThru -RedirectStandardOutput $logPath -RedirectStandardError $errLogPath

        while (-not $proc.HasExited) {
            Start-Sleep -Seconds $HeartbeatSeconds
            $proc.Refresh()
            $nowUtc = [DateTime]::UtcNow
            $blockWinDone = [Math]::Min($blockTargetWindows, (Get-CompletedJsonlCount $blockDir))
            $totalWinDone = [Math]::Min($totalWindowsPlanned, $doneWindowsCompletedBlocks + $blockWinDone)
            $blockElapsed = ($nowUtc - $blockStartUtc).TotalSeconds
            $totalElapsed = ($nowUtc - $startedUtc).TotalSeconds

            $rateTotal = if ($totalElapsed -gt 5 -and $totalWinDone -gt 0) { $totalWinDone / $totalElapsed } else { 0.0 }
            $rateBlock = if ($blockElapsed -gt 5 -and $blockWinDone -gt 0) { $blockWinDone / $blockElapsed } else { $rateTotal }

            $blockEtaStr = if ($rateBlock -gt 0.05) {
                Format-Duration (($blockTargetWindows - $blockWinDone) / $rateBlock)
            } else { "calc..." }
            $totalEtaStr = if ($rateTotal -gt 0.05) {
                $remSec = ($totalWindowsPlanned - $totalWinDone) / $rateTotal
                "{0} (~{1})" -f (Format-Duration $remSec), (Get-Date).AddSeconds($remSec).ToString("HH:mm")
            } else { "calc..." }

            $bar = Format-ProgressBar -Done $totalWinDone -Total $totalWindowsPlanned -Width 18
            $blkPct = if ($blockTargetWindows -gt 0) { 100.0 * $blockWinDone / $blockTargetWindows } else { 0.0 }
            $tsNow = (Get-Date).ToString("HH:mm:ss")
            Write-Host ("[{0}] {1} | Blk {2}/{3} ({4}): {5,5:n0}/{6:n0}w ({7,5:F1}%) | Total: {8:n0}/{9:n0}w | {10,4:F1} w/s | Blk ETA {11} | All ETA {12}" -f `
                $tsNow, $bar, $blockNum, $queuedBlocks.Count, $b.Canon, $blockWinDone, $blockTargetWindows, $blkPct, $totalWinDone, $totalWindowsPlanned, $rateTotal, $blockEtaStr, $totalEtaStr) -ForegroundColor Yellow
        }
        $proc.WaitForExit()
        $exitCode = $proc.ExitCode
    } finally {
        if ($null -ne $proc -and -not $proc.HasExited) {
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        }
    }

    if ($exitCode -ne 0) {
        Write-Host "--- Last 25 lines of $logPath ---" -ForegroundColor Red
        if (Test-Path -LiteralPath $logPath) { Get-Content -LiteralPath $logPath -Tail 25 | ForEach-Object { Write-Host $_ } }
        if ((Test-Path -LiteralPath $errLogPath) -and ((Get-Item -LiteralPath $errLogPath).Length -gt 0)) {
            Write-Host "--- Stderr ($errLogPath) ---" -ForegroundColor Red
            Get-Content -LiteralPath $errLogPath -Tail 25 | ForEach-Object { Write-Host $_ -ForegroundColor Red }
        }
        Stop-Run ("block {0} ({1}) failed with exit code {2}. Log: {3}" -f $b.Canon, $b.Name, $exitCode, $logPath)
    }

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

    $blockSec = ([DateTime]::UtcNow - $blockStartUtc).TotalSeconds
    $doneBlocks++
    $doneConfigs += $b.Configs
    $doneWindowsCompletedBlocks += $blockTargetWindows
    $remConfigsAfter = $totalConfigs - $doneConfigs
    $totalElapsedNow = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
    $avgSecPerCfg = $totalElapsedNow / $doneConfigs
    $etaAfterSec = $remConfigsAfter * $avgSecPerCfg
    $etaAfterLocal = (Get-Date).AddSeconds($etaAfterSec).ToString("HH:mm")
    $doneBar = Format-ProgressBar -Done $doneWindowsCompletedBlocks -Total $totalWindowsPlanned -Width 18

    Write-Host ("DONE [{0}/{1}] {2} in {3} ({4:n0}s/cfg) | {5} | Left: {6} configs (~{7}, finish ~{8})" -f `
        $doneBlocks, $queuedBlocks.Count, $b.Canon, (Format-Duration $blockSec), ($blockSec / $b.Configs), $doneBar, $remConfigsAfter, (Format-Duration $etaAfterSec), $etaAfterLocal) -ForegroundColor Green
    Show-BlockSummary $summary
}

$totalSec = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
Write-Host ""
Write-Host "================ STAGE 5 RUN COMPLETE ================" -ForegroundColor Green
Write-Host ("Completed {0} blocks ({1} configs, {2:n0} window replays) in {3}." -f $doneBlocks, $doneConfigs, $doneWindowsCompletedBlocks, (Format-Duration $totalSec)) -ForegroundColor Green
Write-Host "Next: rebuild dashboard with:"
Write-Host "  py -3 tournament/stage-5/dashboard/build_dashboard.py" -ForegroundColor Cyan
Write-Host "======================================================" -ForegroundColor Green
