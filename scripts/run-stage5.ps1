<#
.SYNOPSIS
    Run the Stage 5 Twin-2 latency blocks one at a time.
.DESCRIPTION
    Runs the six blocks of tournament/stage-5/PLAN.md section 4 in order.
    Each block replays the pinned 903-window Stage 3 pool.
    Pre-flight checks stop the run when a condition of PLAN.md section 7 fails.
    A failed block stops the run. A finished block is never rerun.
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1
#>
[CmdletBinding()]
param(
    [string]$BinPath = "target/release/poly-as.exe",
    [int]$Workers = 12,
    [string[]]$Block = @(),
    [string]$PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$PoolSha256 = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F",
    [string]$BinSha256 = "72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A",
    [string]$Root = "logs/sweeps/stage-5",
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

# Six blocks, PLAN.md section 4. B1 is the cap-$100 family. B2 is the scale family.
$blocks = @(
    [pscustomobject]@{ Name = "S5-B1-lat40"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000")
            AdmitCancelOrders = @("false"); KellyHardCap = 100; LatencyMs = 40 } }
    [pscustomobject]@{ Name = "S5-B1-lat100"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000")
            AdmitCancelOrders = @("false"); KellyHardCap = 100; LatencyMs = 100 } }
    [pscustomobject]@{ Name = "S5-B1-lat250"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000")
            AdmitCancelOrders = @("false"); KellyHardCap = 100; LatencyMs = 250 } }
    [pscustomobject]@{ Name = "S5-B2-lat40"; Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30")
            ToxicEntrySpreads = @("20000"); LatencyMs = 40 } }
    [pscustomobject]@{ Name = "S5-B2-lat100"; Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30")
            ToxicEntrySpreads = @("20000"); LatencyMs = 100 } }
    [pscustomobject]@{ Name = "S5-B2-lat250"; Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30")
            ToxicEntrySpreads = @("20000"); LatencyMs = 250 } }
)

function Stop-Run([string]$Message) {
    Write-Host "STOP: $Message" -ForegroundColor Red
    exit 1
}

if (-not ($Block.Count -eq 0)) {
    $unknown = @($Block | Where-Object { $b = $_; -not ($blocks | Where-Object { $_.Name -eq $b }) })
    if ($unknown.Count -gt 0) { Stop-Run "unknown block name: $($unknown -join ', ')" }
    $wanted = @($Block | Select-Object -Unique)
    $blocks = @($blocks | Where-Object { $wanted -contains $_.Name })
    if ($blocks.Count -ne $wanted.Count) {
        Stop-Run "one or more block names repeat; a block runs once"
    }
}

if (-not (Test-Path -LiteralPath $BinPath -PathType Leaf)) {
    Stop-Run "release binary not found at $BinPath. Pass the absolute path to the Stage 4 binary."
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

$binHash = (Get-FileHash -LiteralPath $BinPath -Algorithm SHA256).Hash.ToUpperInvariant()
if ($binHash -ne $BinSha256.ToUpperInvariant()) {
    Stop-Run "binary SHA-256 $binHash does not match the Stage 4 binary $BinSha256"
}

$running = @(Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'" -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    Stop-Run ("poly-as.exe is running (pid {0}). A capture is protected; wait for it to finish." -f (($running | ForEach-Object { $_.ProcessId }) -join ", "))
}

foreach ($b in $blocks) {
    $dir = Join-Path $Root $b.Name
    if (Test-Path -LiteralPath $dir) {
        Stop-Run "block directory already exists: $dir. A finished block is not rerun."
    }
}

Write-Host ("Pre-flight OK | binary {0} | SHA-256 {1}" -f $BinPath, $binHash)
Write-Host ("Pool {0} | {1} rows | SHA-256 {2}" -f $PoolList, $poolRows.Count, $poolHash)
Write-Host ("Blocks queued: {0}" -f $blocks.Count)

if ($DryRun) {
    Write-Host "Dry run: no block started."
    exit 0
}

$logDir = Join-Path $Root "run-logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$startedUtc = (Get-Date).ToUniversalTime()
$stamp = $startedUtc.ToString("yyyyMMddTHHmmssZ")

foreach ($b in $blocks) {
    $blockStart = Get-Date
    $logPath = Join-Path $logDir ("{0}_{1}.log" -f $stamp, $b.Name)
    Write-Host ""
    Write-Host ("=== {0} -> {1} ===" -f $b.Name, $logPath) -ForegroundColor Cyan

    $argv = @(
        "-InputList", $PoolList,
        "-QueueDecay", "conservative",
        "-G5ReportOnly",
        "-Workers", [string]$Workers,
        "-SkipBuild",
        "-BinPath", $BinPath,
        "-OutputDir", (Join-Path $Root $b.Name)
    )
    foreach ($k in $b.Args.Keys) {
        $v = $b.Args[$k]
        $argv += "-$k"
        $argv += $(if ($v -is [array]) { $v -join "," } else { [string]$v })
    }

    & pwsh -NoProfile -File scripts/sweep-params.ps1 @argv *>&1 | Tee-Object -FilePath $logPath
    if ($LASTEXITCODE -ne 0) {
        Stop-Run ("block {0} failed with exit code {1}. Log: {2}" -f $b.Name, $LASTEXITCODE, $logPath)
    }

    $summary = Join-Path (Join-Path $Root $b.Name) "summary.txt"
    if (-not (Test-Path -LiteralPath $summary)) {
        Stop-Run ("block {0} ended without summary.txt. Log: {1}" -f $b.Name, $logPath)
    }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) {
        Stop-Run ("block {0} summary has no Captures line. Summary: {1}" -f $b.Name, $summary)
    }
    $summaryRows = [int]$capturesLine.Matches[0].Groups[1].Value
    if ($summaryRows -ne 903) {
        Stop-Run ("block {0} scored {1} windows, expected 903. Summary: {2}" -f $b.Name, $summaryRows, $summary)
    }
    Write-Host ("=== {0} DONE in {1:n0}s ===" -f $b.Name, ((Get-Date) - $blockStart).TotalSeconds) -ForegroundColor Green
}

$totalMin = ([DateTime]::UtcNow - $startedUtc).TotalMinutes
Write-Host ""
Write-Host ("All {0} blocks complete in {1:n0} min." -f $blocks.Count, $totalMin) -ForegroundColor Green
Write-Host "Read the result: py -3 scripts/stage5-report.py"
