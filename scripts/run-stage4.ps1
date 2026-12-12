<#
.SYNOPSIS
    Run the Stage 4 mechanism-ablation blocks one at a time.
.DESCRIPTION
    Runs the nine blocks of tournament/stage-4/PLAN.md section 5 in order.
    Each block replays the pinned 903-window Stage 3 pool on 903 windows.
    Pre-flight checks stop the run when a condition of PLAN.md section 10 fails.
    A failed block stops the run. A finished block is never rerun.
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage4.ps1 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage4.ps1
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage4.ps1 -Block S4-L01b-lat100
#>
[CmdletBinding()]
param(
    [string]$BinPath = "target/release/poly-as.exe",
    [int]$Workers = 12,
    [string[]]$Block = @(),
    [string]$PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$PoolSha256 = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F",
    [string]$Root = "logs/sweeps/stage-4",
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

# Single-variable arms, PLAN.md section 4. One row per block.
$blocks = @(
    [pscustomobject]@{ Name = "S4-01a-cap100"; Arm = "cap"; Args = @{
            Bankrolls = @("off", "large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7", "0.8"); KellyHardCap = 100 } }
    [pscustomobject]@{ Name = "S4-01b-cap100"; Arm = "cap"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false"); KellyHardCap = 100 } }
    [pscustomobject]@{ Name = "S4-02b-cap100"; Arm = "cap"; Args = @{
            Bankrolls = @("500", "750", "1000"); KellyFractions = @("0.25", "0.30"); KellyHardCap = 100 } }
    [pscustomobject]@{ Name = "S4-01c-ep08-toxic"; Arm = "tox"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("off", "20000", "30000") } }
    [pscustomobject]@{ Name = "S4-02b-tox20000"; Arm = "tox"; Args = @{
            Bankrolls = @("750", "1000"); KellyFractions = @("0.25", "0.30"); ToxicEntrySpreads = @("20000") } }
    [pscustomobject]@{ Name = "S4-L01a-lat100"; Arm = "lat"; Args = @{
            Bankrolls = @("off", "large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7", "0.8"); LatencyMs = 100 } }
    [pscustomobject]@{ Name = "S4-L01b-lat100"; Arm = "lat"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("off", "20000", "30000", "40000", "50000"); AdmitCancelOrders = @("false"); LatencyMs = 100 } }
    [pscustomobject]@{ Name = "S4-L02a-lat100"; Arm = "lat"; Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7"); KellyHardCap = 100
            ToxicEntrySpreads = @("off", "20000", "30000", "40000"); AdmitCancelOrders = @("false"); LatencyMs = 100 } }
    [pscustomobject]@{ Name = "S4-L02b-lat100"; Arm = "lat"; Args = @{
            Bankrolls = @("500", "750", "1000"); KellyFractions = @("0.25", "0.30"); LatencyMs = 100 } }
)

# Stage 4 is a promotion run. These flags never change.
$fixed = @{
    InputList  = $PoolList
    QueueDecay = "conservative"
    G5ReportOnly = $true
    Workers    = $Workers
    SkipBuild  = $true
    BinPath    = $BinPath
}

function Stop-Run([string]$Message) {
    Write-Host "STOP: $Message" -ForegroundColor Red
    exit 1
}

# --- Pre-flight, PLAN.md section 10 --------------------------------------
if (-not ($Block.Count -eq 0)) {
    $unknown = @($Block | Where-Object { $b = $_; -not ($blocks | Where-Object { $_.Name -eq $b }) })
    if ($unknown.Count -gt 0) { Stop-Run "unknown block name: $($unknown -join ', ')" }
    # A repeated name would run the same block once and then fail on its own directory.
    $wanted = @($Block | Select-Object -Unique)
    $blocks = @($blocks | Where-Object { $wanted -contains $_.Name })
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
    Stop-Run ("poly-as.exe is running (pid {0}). Stop it or pick another profile before a Stage 4 replay." -f (($running | ForEach-Object { $_.ProcessId }) -join ", "))
}

foreach ($b in $blocks) {
    $dir = Join-Path $Root $b.Name
    if (Test-Path -LiteralPath $dir) {
        Stop-Run "block directory already exists: $dir. A finished block is not rerun."
    }
}

$binHash = (Get-FileHash -LiteralPath $BinPath -Algorithm SHA256).Hash
Write-Host ("Pre-flight OK | binary {0} | SHA-256 {1}" -f $BinPath, $binHash)
Write-Host ("Pool {0} | {1} rows | SHA-256 {2}" -f $PoolList, $poolRows.Count, $poolHash)
Write-Host ("Blocks queued: {0}" -f $blocks.Count)
foreach ($b in $blocks) { Write-Host ("  [{0}] {1}" -f $b.Arm, $b.Name) }

if ($DryRun) {
    Write-Host "Dry run: no block started."
    exit 0
}

# --- Run ---------------------------------------------------------------
$logDir = Join-Path $Root "run-logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$startedUtc = (Get-Date).ToUniversalTime()
$stamp = $startedUtc.ToString("yyyyMMddTHHmmssZ")

foreach ($b in $blocks) {
    $blockStart = Get-Date
    $logPath = Join-Path $logDir ("{0}_{1}.log" -f $stamp, $b.Name)
    Write-Host ""
    Write-Host ("=== {0} (arm {1}) -> {2} ===" -f $b.Name, $b.Arm, $logPath) -ForegroundColor Cyan

    # Build a string array. A hashtable cannot splat into a native command: an
    # array value is emitted once per element and the sweep rejects the repeat.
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
        Stop-Run ("block {0} failed with exit code {1}. Log: {2}" -f $b.Name, $LASTEXITCODE, $logPath)
    }

    $summary = Join-Path (Join-Path $Root $b.Name) "summary.txt"
    if (-not (Test-Path -LiteralPath $summary)) {
        Stop-Run ("block {0} ended without summary.txt. Log: {1}" -f $b.Name, $logPath)
    }
    # A summary over the wrong pool is not a Stage 4 read, even with exit code 0.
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

# Compare UTC with UTC. Mixing local Now with a UTC stamp adds the timezone offset.
$totalMin = ([DateTime]::UtcNow - $startedUtc).TotalMinutes
Write-Host ""
Write-Host ("All {0} blocks complete in {1:n0} min." -f $blocks.Count, $totalMin) -ForegroundColor Green
Write-Host "Read the result: py -3 scripts/stage4-report.py"
Write-Host "Check the tail and the log sums: py -3 scripts/stage3-tailcheck.py --stage 4"
