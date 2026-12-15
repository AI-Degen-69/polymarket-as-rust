<#
.SYNOPSIS
    Run the Stage 6 pre-registered clean virgin OOS evaluation (65-b & 46-b + 44-c Benchmark) with live 5-second progress and automatic dashboard build.
.DESCRIPTION
    Executes the locked 4 canonical blocks (6 configuration runs) of tournament/stage-6/PLAN.md:
      - Phase 6A (Ireland 20 ms, primary gated arm): 86-oos-ie20-cand (86-a 65-b, 86-b 46-b) + 87-oos-ie20-bench (87-a 44-c)
      - Phase 6B (London 5 ms, co-location arm):    88-oos-lon5-cand (88-a 65-b, 88-b 46-b) + 89-oos-lon5-bench (89-a 44-c)

    Fail-closed guards enforce:
      - Virgin pool floor >= 300 complete windows across >= 7 distinct UTC dates
      - 0 overlap with tournament/stage-3/inputs/pristine-903w.txt (Stages 1-5)
      - 0 sealed Holdout stems/markers and 0 .inprogress artifacts
      - Pinned release poly-as.exe SHA-256 (unless -AllowBinaryChange is explicitly passed)
      - Zero conflicting running poly-as.exe processes
      - Automatic Stage 6 dashboard rebuild and 7-gate verdict readout on completion (unless -SkipDashboard)

    One-shot pool freeze on 20.12 (after collecting >= 300w across >= 7 UTC dates):
      pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool
    Then commit tournament/stage-6/inputs/pristine-virgin-oos.txt and run:
      pwsh -NoProfile -File scripts/run-stage6.ps1
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1 -Phase 6A -Resume
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "6A", "6B")]
    [string]$Phase = "all",
    [string[]]$Block = @(),
    [string]$BinPath = "",
    [string]$PinnedBinSha256 = "72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A",
    [switch]$AllowBinaryChange,
    [int]$Workers = 12,
    [int]$HeartbeatSeconds = 5,
    [string]$PoolList = "tournament/stage-6/inputs/pristine-virgin-oos.txt",
    [string]$PoolSha256 = "",
    [string]$Stage3PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$DataDir = "",
    [string]$Root = "logs/sweeps/stage-6",
    [int]$MinVirginWindows = 0,
    [int]$MinUtcDates = 0,
    [switch]$FreezePool,
    [switch]$SkipGateVerify,
    [switch]$SkipDashboard,
    [switch]$Resume,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($HeartbeatSeconds -lt 1) { $HeartbeatSeconds = 1 }

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

# Thresholds live in tournament/stage-6/gates.json. PLAN.md owns the rule; the
# registry holds the number, and the builder and the page read the same file.
$gatesPath = Join-Path $repoRoot "tournament/stage-6/gates.json"
if (-not (Test-Path -LiteralPath $gatesPath)) {
    Write-Host "STOP: gate registry missing at $gatesPath" -ForegroundColor Red
    exit 1
}
$gates = Get-Content -LiteralPath $gatesPath -Raw | ConvertFrom-Json
if (-not $PSBoundParameters.ContainsKey('MinVirginWindows')) { $MinVirginWindows = [int]$gates.virginPoolMinWindows }
if (-not $PSBoundParameters.ContainsKey('MinUtcDates')) { $MinUtcDates = [int]$gates.virginPoolMinUtcDates }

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

function Resolve-RepoOrCommonPath([string]$RelPath) {
    $local = Join-Path $repoRoot $RelPath
    if (Test-Path -LiteralPath $local) { return $local }
    try {
        $common = (& git rev-parse --path-format=absolute --git-common-dir 2>$null)
        if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($common)) {
            $commonRoot = Split-Path -Parent $common.Trim()
            $cand = Join-Path $commonRoot $RelPath
            if (Test-Path -LiteralPath $cand) { return $cand }
        }
    } catch { }
    return $local
}

function Resolve-PythonCommand {
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -ne $pyCmd) { return @($pyCmd.Source) }
    $py3Cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($null -ne $py3Cmd) { return @($py3Cmd.Source, "-3") }
    return @()
}

function Invoke-PythonScript([string[]]$PyCmd, [string[]]$ScriptArgs) {
    if ($PyCmd.Count -eq 0) {
        Stop-Run "Python interpreter not found (checked python and py -3)."
    }
    $exe = $PyCmd[0]
    $prefix = if ($PyCmd.Count -gt 1) { @($PyCmd[1..($PyCmd.Count - 1)]) } else { @() }
    & $exe @($prefix + $ScriptArgs)
    return $LASTEXITCODE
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

function Test-RunComplete([string]$RunDir, [int]$ExpectedWindows) {
    $summary = Join-Path $RunDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) { return $false }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) { return $false }
    return ([int]$capturesLine.Matches[0].Groups[1].Value -eq $ExpectedWindows)
}

function Show-BlockSummary([string]$SummaryPath) {
    $lines = Get-Content -LiteralPath $SummaryPath
    $show = $false
    foreach ($ln in $lines) {
        if ($ln -match "^CONFIG LEADERBOARD|^STRATEGY VERIFICATION") { $show = $true }
        if ($show) { Write-Host ("  " + $ln) -ForegroundColor Gray }
    }
}

# Hard floor check (gates.json == PLAN.md section 4)
if ($MinVirginWindows -lt $gates.virginPoolMinWindows) {
    Stop-Run "MinVirginWindows=$MinVirginWindows violates PLAN.md hard floor (>= $($gates.virginPoolMinWindows))."
}
if ($MinUtcDates -lt $gates.virginPoolMinUtcDates) {
    Stop-Run "MinUtcDates=$MinUtcDates violates PLAN.md hard floor (>= $($gates.virginPoolMinUtcDates) UTC dates)."
}

if ([string]::IsNullOrWhiteSpace($BinPath)) {
    $BinPath = Resolve-RepoOrCommonPath "target/release/poly-as.exe"
}
if ([string]::IsNullOrWhiteSpace($DataDir)) {
    $DataDir = Resolve-RepoOrCommonPath "data"
}
$pristineDir = Join-Path $DataDir "pristine"
$manifestPath = Join-Path $pristineDir "manifest.json"
$planPath = Join-Path $repoRoot "tournament/stage-6/PLAN.md"

$holdoutMarkers = @(
    "holdout-sealed",
    "07-40-00z",
    "26-11_19-25-00z",
    "26-11_21-05-00z",
    "26-11_22-45-00z",
    "26-11_07-40-00z_1h15m_15w"
)

function Assert-NotHoldoutLine([string]$Text) {
    $low = $Text.ToLowerInvariant()
    if ($low.Contains(".inprogress") -or $low.Contains("inprogress")) {
        Stop-Run "In-progress marker found in pool entry: $Text"
    }
    foreach ($m in $holdoutMarkers) {
        if ($low.Contains($m)) {
            Stop-Run "Sealed Holdout marker '$m' found in pool entry: $Text"
        }
    }
}

function Get-Stage3UsedSlugs([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Stop-Run "Stage 3 pool list not found at $Path (required for zero-overlap check)."
    }
    $set = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    foreach ($raw in (Get-Content -LiteralPath $Path)) {
        $ln = $raw.Trim()
        if ($ln -eq "" -or $ln.StartsWith("#")) { continue }
        $parts = @($ln -split "\s+")
        if ($parts.Count -ge 2) {
            [void]$set.Add($parts[1])
        } else {
            $name = [System.IO.Path]::GetFileNameWithoutExtension($parts[0])
            if ($name -match "^\d{4}-\d{2}-\d{2}_(.+)_1w$") {
                [void]$set.Add($Matches[1])
            }
        }
    }
    if ($set.Count -ne 903) {
        Stop-Run "Stage 3 pool list $Path holds $($set.Count) unique slugs, expected 903."
    }
    return $set
}

function Test-VirginPoolRows {
    param(
        [string]$ListPath,
        [System.Collections.Generic.HashSet[string]]$Stage3Slugs,
        [string]$PristineDir,
        [int]$MinWindows,
        [int]$MinDates,
        [switch]$AllowMissingFilesInDryRun
    )
    $rawLines = @(Get-Content -LiteralPath $ListPath)
    $seenSlugs = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    $byDate = [ordered]@{}
    $rows = [System.Collections.Generic.List[object]]::new()
    $missingFiles = 0

    foreach ($raw in $rawLines) {
        $ln = $raw.Trim()
        if ($ln -eq "" -or $ln.StartsWith("#")) { continue }
        Assert-NotHoldoutLine $ln

        $parts = @($ln -split "\s+")
        $utcDate = $null
        $slug = $null
        if ($parts.Count -ge 2 -and $parts[0] -match "^\d{4}-\d{2}-\d{2}$") {
            $utcDate = $parts[0]
            $slug = $parts[1]
        } else {
            $bn = [System.IO.Path]::GetFileName($parts[0])
            if ($bn -match "^(\d{4}-\d{2}-\d{2})_(.+)_1w\.jsonl$") {
                $utcDate = $Matches[1]
                $slug = $Matches[2]
            } else {
                Stop-Run "Malformed line in $ListPath`: $ln"
            }
        }
        Assert-NotHoldoutLine $slug

        if ($Stage3Slugs.Contains($slug)) {
            Stop-Run "Overlap detected with Stage 3 pool (pristine-903w.txt): $slug"
        }
        if (-not $seenSlugs.Add($slug)) {
            Stop-Run "Duplicate slug in ${ListPath}: $slug"
        }

        $fname = "${utcDate}_${slug}_1w.jsonl"
        $fpath = Join-Path $PristineDir $fname
        if (-not (Test-Path -LiteralPath $fpath -PathType Leaf)) {
            $missingFiles++
            if (-not $AllowMissingFilesInDryRun) {
                Stop-Run "Virgin window file missing under ${PristineDir}: $fname"
            }
        }

        if (-not $byDate.Contains($utcDate)) { $byDate[$utcDate] = 0 }
        $byDate[$utcDate] = [int]$byDate[$utcDate] + 1
        $rows.Add([pscustomobject]@{ Date = $utcDate; Slug = $slug; File = $fname })
    }

    if ($rows.Count -lt $MinWindows) {
        Stop-Run "Virgin pool $ListPath has $($rows.Count) windows, below hard floor >= $MinWindows."
    }
    if ($byDate.Count -lt $MinDates) {
        Stop-Run "Virgin pool $ListPath spans $($byDate.Count) UTC dates, below hard floor >= $MinDates."
    }

    return [pscustomobject]@{
        Count        = $rows.Count
        DateCount    = $byDate.Count
        ByDate       = $byDate
        MissingFiles = $missingFiles
    }
}

function Get-ManifestVirginInventory {
    param(
        [string]$ManifestPath,
        [System.Collections.Generic.HashSet[string]]$Stage3Slugs
    )
    if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) {
        return $null
    }
    $m = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $wmap = $m.windows_by_slug
    $byDate = [ordered]@{}
    $entries = [System.Collections.Generic.List[object]]::new()

    foreach ($prop in $wmap.PSObject.Properties) {
        $slug = [string]$prop.Name
        if ($Stage3Slugs.Contains($slug)) { continue }
        $e = $prop.Value
        $utcDate = [string]$e.utc_date
        $origin = [string]$e.source_origin
        $fname = [string]$e.filename
        Assert-NotHoldoutLine $slug
        Assert-NotHoldoutLine $fname
        if (-not $byDate.Contains($utcDate)) { $byDate[$utcDate] = 0 }
        $byDate[$utcDate] = [int]$byDate[$utcDate] + 1
        $entries.Add([pscustomobject]@{
            Date     = $utcDate
            Slug     = $slug
            Origin   = $origin
            Filename = $fname
        })
    }

    $sortedEntries = @($entries | Sort-Object Date, Slug)
    $sortedByDate = [ordered]@{}
    foreach ($d in ($byDate.Keys | Sort-Object)) {
        $sortedByDate[$d] = $byDate[$d]
    }
    return [pscustomobject]@{
        UpdatedUtc    = [string]$m.updated_utc
        ManifestTotal = [int]$m.window_count
        Count         = $sortedEntries.Count
        DateCount     = $sortedByDate.Count
        ByDate        = $sortedByDate
        Entries       = $sortedEntries
    }
}

$stage3Slugs = Get-Stage3UsedSlugs $Stage3PoolList

# --- Mode 1: -FreezePool (one-shot virgin pool export on 20.12) ------------
if ($FreezePool) {
    if (Test-Path -LiteralPath $PoolList) {
        Stop-Run "Frozen pool already exists at $PoolList. Stage 6 allows single-shot freeze only; refusing to overwrite."
    }
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        Stop-Run "Pristine manifest not found at $manifestPath"
    }
    $inv = Get-ManifestVirginInventory -ManifestPath $manifestPath -Stage3Slugs $stage3Slugs
    if ($inv.Count -lt $MinVirginWindows -or $inv.DateCount -lt $MinUtcDates) {
        Write-Host ""
        Write-Host "Virgin inventory ($($inv.UpdatedUtc)): $($inv.Count)/$MinVirginWindows windows across $($inv.DateCount)/$MinUtcDates UTC dates." -ForegroundColor Yellow
        foreach ($d in $inv.ByDate.Keys) {
            Write-Host ("  {0} : {1,3}w" -f $d, $inv.ByDate[$d]) -ForegroundColor Gray
        }
        Stop-Run "Cannot freeze Stage 6 pool yet: need >= $MinVirginWindows virgin windows across >= $MinUtcDates UTC dates."
    }

    $pyCmd = Resolve-PythonCommand
    if (-not $SkipGateVerify) {
        Write-Host "Running data_guard.py --verify-pristine..." -ForegroundColor Cyan
        $rc1 = Invoke-PythonScript $pyCmd @("scripts/data_guard.py", "--verify-pristine", "--pristine-dir", $pristineDir)
        if ($rc1 -ne 0) { Stop-Run "data_guard.py --verify-pristine failed with exit code $rc1." }

        Write-Host "Running data_verify_gates.py..." -ForegroundColor Cyan
        $rc2 = Invoke-PythonScript $pyCmd @("scripts/data_verify_gates.py", "--pristine-dir", $pristineDir)
        if ($rc2 -ne 0) { Stop-Run "data_verify_gates.py failed with exit code $rc2." }
    }

    $poolParent = Split-Path -Parent $PoolList
    if (-not [string]::IsNullOrWhiteSpace($poolParent)) {
        New-Item -ItemType Directory -Force -Path $poolParent | Out-Null
    }
    $lines = @($inv.Entries | ForEach-Object { "{0} {1} {2}" -f $_.Date, $_.Slug, $_.Origin })
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllLines((Join-Path $repoRoot $PoolList), $lines, $utf8NoBom)

    $frozenCheck = Test-VirginPoolRows -ListPath $PoolList -Stage3Slugs $stage3Slugs -PristineDir $pristineDir -MinWindows $MinVirginWindows -MinDates $MinUtcDates
    $newPoolSha = (Get-FileHash -LiteralPath $PoolList -Algorithm SHA256).Hash.ToUpperInvariant()

    Write-Host ""
    Write-Host "================ STAGE 6 VIRGIN POOL FROZEN ================" -ForegroundColor Green
    Write-Host ("File      : {0}" -f $PoolList)
    Write-Host ("Windows   : {0} virgin pristine windows across {1} UTC dates (0 overlap)" -f $frozenCheck.Count, $frozenCheck.DateCount)
    Write-Host ("SHA-256   : {0}" -f $newPoolSha)
    Write-Host "Per-UTC-Date Breakdown:"
    foreach ($d in $frozenCheck.ByDate.Keys) {
        $n = [int]$frozenCheck.ByDate[$d]
        $flag = if ($n -lt 12) { "  [partial day < 12w]" } else { "" }
        Write-Host ("  {0} : {1,3}w{2}" -f $d, $n, $flag) -ForegroundColor $(if ($n -lt 12) { "Yellow" } else { "Gray" })
    }
    Write-Host "------------------------------------------------------------"
    Write-Host "Commit the frozen pool BEFORE running Stage 6 replays (PLAN.md section 4):" -ForegroundColor Cyan
    Write-Host ("  rtk git add {0}" -f $PoolList) -ForegroundColor White
    Write-Host ('  rtk git commit -m "chore(stage-6): lock virgin OOS pool (' + $frozenCheck.Count + 'w / ' + $frozenCheck.DateCount + 'd)"') -ForegroundColor White
    Write-Host "Then run Stage 6 in one command:" -ForegroundColor Cyan
    Write-Host ("  pwsh -NoProfile -File scripts/run-stage6.ps1 -PoolSha256 {0}" -f $newPoolSha) -ForegroundColor White
    Write-Host "============================================================" -ForegroundColor Green
    exit 0
}

# --- Locked Stage 6 Plan Definition (4 canonical blocks = 6 config runs) --
$runs = @(
    # Phase 6A — Ireland delay (20 ms, primary gated arm)
    [pscustomobject]@{
        Phase = "6A"; Canon = "86-oos-ie20-cand"; CfgCanon = "86-a"; Cand = "65-b"
        BlockDir = "S6-01-cand-lat20"; RelDir = "S6-01-cand-lat20/86-a_65-b"
        Label = 'Ireland 20ms · Primary Cap $300'
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "6A"; Canon = "86-oos-ie20-cand"; CfgCanon = "86-b"; Cand = "46-b"
        BlockDir = "S6-01-cand-lat20"; RelDir = "S6-01-cand-lat20/86-b_46-b"
        Label = 'Ireland 20ms · Conservative Cap $100'
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("20000"); AdmitCancelOrders = @("false"); KellyHardCap = 100; LatencyMs = 20
        }
    }
    [pscustomobject]@{
        Phase = "6A"; Canon = "87-oos-ie20-bench"; CfgCanon = "87-a"; Cand = "44-c"
        BlockDir = "S6-00-bench-lat20"; RelDir = "S6-00-bench-lat20"
        Label = "Ireland 20ms · Benchmark DEFAULTS"
        Args = @{
            Bankrolls = @("off"); MaxEntryProbs = @("0.8"); LatencyMs = 20
        }
    }

    # Phase 6B — London delay (5 ms, co-location arm)
    [pscustomobject]@{
        Phase = "6B"; Canon = "88-oos-lon5-cand"; CfgCanon = "88-a"; Cand = "65-b"
        BlockDir = "S6-01-cand-lat5"; RelDir = "S6-01-cand-lat5/88-a_65-b"
        Label = 'London 5ms · Primary Cap $300'
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.8")
            ToxicEntrySpreads = @("20000"); LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "6B"; Canon = "88-oos-lon5-cand"; CfgCanon = "88-b"; Cand = "46-b"
        BlockDir = "S6-01-cand-lat5"; RelDir = "S6-01-cand-lat5/88-b_46-b"
        Label = 'London 5ms · Conservative Cap $100'
        Args = @{
            Bankrolls = @("large"); KellyFractions = @("0.25"); MaxEntryProbs = @("0.7")
            ToxicEntrySpreads = @("20000"); AdmitCancelOrders = @("false"); KellyHardCap = 100; LatencyMs = 5
        }
    }
    [pscustomobject]@{
        Phase = "6B"; Canon = "89-oos-lon5-bench"; CfgCanon = "89-a"; Cand = "44-c"
        BlockDir = "S6-00-bench-lat5"; RelDir = "S6-00-bench-lat5"
        Label = "London 5ms · Benchmark DEFAULTS"
        Args = @{
            Bankrolls = @("off"); MaxEntryProbs = @("0.8"); LatencyMs = 5
        }
    }
)

if ($Phase -ne "all") {
    $runs = @($runs | Where-Object { $_.Phase -eq $Phase })
}

if ($Block.Count -gt 0) {
    $Block = @($Block | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
    $unknown = @($Block | Where-Object {
        $needle = $_
        -not ($runs | Where-Object { $_.BlockDir -eq $needle -or $_.Canon -eq $needle -or $_.CfgCanon -eq $needle })
    })
    if ($unknown.Count -gt 0) { Stop-Run "unknown block/config selector: $($unknown -join ', ')" }
    $wanted = @($Block | Select-Object -Unique)
    $runs = @($runs | Where-Object { $wanted -contains $_.BlockDir -or $wanted -contains $_.Canon -or $wanted -contains $_.CfgCanon })
}

# --- Pre-flight Checks -----------------------------------------------------
if (-not (Test-Path -LiteralPath $planPath -PathType Leaf)) {
    Stop-Run "Stage 6 PLAN.md not found at $planPath"
}
$planHash = (Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash.ToUpperInvariant()

$binExists = Test-Path -LiteralPath $BinPath -PathType Leaf
$binHash = $null
if (-not $binExists) {
    if (-not $DryRun) {
        Stop-Run "release binary not found at $BinPath. Build it with: cargo build --release -p cli --bin poly-as"
    }
} else {
    $binHash = (Get-FileHash -LiteralPath $BinPath -Algorithm SHA256).Hash.ToUpperInvariant()
    if ($binHash -ne $PinnedBinSha256.ToUpperInvariant() -and -not $AllowBinaryChange) {
        if ($DryRun) {
            Write-Host ("WARN: binary SHA-256 {0} differs from pinned {1} (pass -AllowBinaryChange to override)." -f $binHash, $PinnedBinSha256) -ForegroundColor Yellow
        } else {
            Stop-Run ("binary SHA-256 {0} differs from pinned PLAN.md hash {1}. Pass -AllowBinaryChange if intentionally rebuilt and verified." -f $binHash, $PinnedBinSha256)
        }
    }
}

$running = @(Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'" -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    $pids = ($running | ForEach-Object { $_.ProcessId }) -join ", "
    if ($DryRun) {
        Write-Host ("WARN: active poly-as.exe process detected (pid {0}). Live run will refuse to start until it finishes." -f $pids) -ForegroundColor Yellow
    } else {
        Stop-Run "poly-as.exe is running (pid $pids). Wait for active capture/process to finish before starting Stage 6."
    }
}

$poolFrozen = Test-Path -LiteralPath $PoolList -PathType Leaf
$poolCheck = $null
$poolHash = $null
$windowsPerConfig = 0

if (-not $poolFrozen) {
    if (-not $DryRun) {
        Stop-Run ("virgin pool list not found at {0}. Collect >= {1} virgin windows across >= {2} UTC dates, then run: pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool" -f $PoolList, $MinVirginWindows, $MinUtcDates)
    }
    $inv = Get-ManifestVirginInventory -ManifestPath $manifestPath -Stage3Slugs $stage3Slugs
    Write-Host ""
    Write-Host "================ STAGE 6 DRY-RUN (POOL NOT FROZEN YET) ================" -ForegroundColor Yellow
    Write-Host ("PLAN.md   : {0} (SHA-256 {1}...)" -f $planPath, $planHash.Substring(0, 16))
    if ($binExists) {
        Write-Host ("Binary    : {0} (SHA-256 {1}...)" -f $BinPath, $binHash.Substring(0, 16))
    } else {
        Write-Host ("Binary    : NOT FOUND at {0}" -f $BinPath) -ForegroundColor Yellow
    }
    if ($null -ne $inv) {
        Write-Host ("Virgin    : {0}/{1} windows across {2}/{3} UTC dates (manifest updated {4})" -f $inv.Count, $MinVirginWindows, $inv.DateCount, $MinUtcDates, $inv.UpdatedUtc)
        foreach ($d in $inv.ByDate.Keys) {
            Write-Host ("  {0} : {1,3}w" -f $d, $inv.ByDate[$d]) -ForegroundColor Gray
        }
    } else {
        Write-Host ("Virgin    : manifest.json not found at {0}" -f $manifestPath) -ForegroundColor Yellow
    }
    Write-Host "-----------------------------------------------------------------------"
    Write-Host "Locked Stage 6 Plan (6 runs across 4 canonical blocks):"
    foreach ($r in $runs) {
        Write-Host ("  [{0}] {1,-18} | {2,-4} ({3,-4}) | {4}" -f $r.Phase, $r.Canon, $r.CfgCanon, $r.Cand, $r.Label)
    }
    Write-Host "-----------------------------------------------------------------------"
    Write-Host "Next steps when collection reaches >= 300w across >= 7 UTC dates:" -ForegroundColor Cyan
    Write-Host "  1. pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool"
    Write-Host "  2. Commit tournament/stage-6/inputs/pristine-virgin-oos.txt"
    Write-Host "  3. pwsh -NoProfile -File scripts/run-stage6.ps1"
    Write-Host "=======================================================================" -ForegroundColor Yellow
    exit 0
}

$poolCheck = Test-VirginPoolRows -ListPath $PoolList -Stage3Slugs $stage3Slugs -PristineDir $pristineDir `
    -MinWindows $MinVirginWindows -MinDates $MinUtcDates -AllowMissingFilesInDryRun:$DryRun
$poolHash = (Get-FileHash -LiteralPath $PoolList -Algorithm SHA256).Hash.ToUpperInvariant()
if (-not [string]::IsNullOrWhiteSpace($PoolSha256) -and $poolHash -ne $PoolSha256.ToUpperInvariant()) {
    Stop-Run "Pool SHA-256 $poolHash does not match expected $($PoolSha256.ToUpperInvariant())."
}
$windowsPerConfig = $poolCheck.Count

if ($poolCheck.MissingFiles -gt 0 -and $DryRun) {
    Write-Host ("WARN: {0} listed files were not found under {1} (allowed in -DryRun only)." -f $poolCheck.MissingFiles, $pristineDir) -ForegroundColor Yellow
}

try {
    $gitStat = (& git status --porcelain -- $PoolList 2>$null)
    if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($gitStat)) {
        Write-Host "WARN: $PoolList has uncommitted changes. Commit the frozen pool before live Stage 6 execution (PLAN.md section 4)." -ForegroundColor Yellow
    }
} catch { }

$queuedRuns = @()
$skippedCount = 0
foreach ($r in $runs) {
    $runDir = Join-Path $Root $r.RelDir
    if (Test-Path -LiteralPath $runDir) {
        if ($Resume -and (Test-RunComplete -RunDir $runDir -ExpectedWindows $windowsPerConfig)) {
            $skippedCount++
            continue
        }
        Stop-Run "run directory already exists: $runDir. Use -Resume to skip completed ${windowsPerConfig}w runs, or inspect an incomplete directory first."
    }
    $queuedRuns += $r
}

$totalConfigs = $queuedRuns.Count
$totalWindowsPlanned = $totalConfigs * $windowsPerConfig
$estSecPerConfig = [Math]::Max(30.0, $windowsPerConfig * 0.43)

Write-Host ""
Write-Host "================ STAGE 6 PRE-FLIGHT OK ================" -ForegroundColor Cyan
Write-Host ("PLAN.md   : {0} (SHA-256 {1}...)" -f $planPath, $planHash.Substring(0, 16))
if ($binExists) {
    Write-Host ("Binary    : {0} (SHA-256 {1}...)" -f $BinPath, $binHash.Substring(0, 16))
}
Write-Host ("Pool      : {0} ({1}w, {2} UTC dates, 0 overlap | SHA-256 {3}...)" -f $PoolList, $poolCheck.Count, $poolCheck.DateCount, $poolHash.Substring(0, 12))
Write-Host ("Workers   : {0} | Phase: {1} | Heartbeat: {2}s | Skipped (Resume): {3}" -f $Workers, $Phase, $HeartbeatSeconds, $skippedCount)
Write-Host ("Queued    : {0} configs ({1:n0} window replays) | Initial est: ~{2}" -f $totalConfigs, $totalWindowsPlanned, (Format-Duration ($totalConfigs * $estSecPerConfig)))
Write-Host "-------------------------------------------------------"
foreach ($r in $queuedRuns) {
    Write-Host ("  [{0}] {1,-18} | {2,-4} ({3,-4}) | {4}" -f $r.Phase, $r.Canon, $r.CfgCanon, $r.Cand, $r.Label)
}
Write-Host "=======================================================" -ForegroundColor Cyan

if ($queuedRuns.Count -eq 0) {
    Write-Host "All requested Stage 6 runs are already complete." -ForegroundColor Green
    if (-not $DryRun -and -not $SkipDashboard) {
        $pyCmd = Resolve-PythonCommand
        Write-Host "Building Stage 6 dashboard..." -ForegroundColor Cyan
        $rcDash = Invoke-PythonScript $pyCmd @("tournament/stage-6/dashboard/build_dashboard.py", "--run-dir", $Root, "--bin", $BinPath, "--data-dir", $DataDir, "--pool", $PoolList)
        if ($rcDash -ne 0) { Stop-Run "build_dashboard.py failed with exit code $rcDash." }
    }
    exit 0
}

if ($DryRun) {
    Write-Host "Dry run: no replay started." -ForegroundColor Yellow
    exit 0
}

# --- Execution Loop with 5-second live window ticker & dynamic ETA ---------
$logDir = Join-Path $Root "run-logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$startedUtc = [DateTime]::UtcNow
$stamp = $startedUtc.ToString("yyyyMMddTHHmmssZ")
$doneConfigs = 0
$doneWindowsCompleted = 0

foreach ($r in $queuedRuns) {
    $runNum = $doneConfigs + 1
    $runDir = Join-Path $Root $r.RelDir
    $runTargetWindows = $windowsPerConfig
    $safeName = ($r.RelDir -replace "[\\/]+", "_")
    $logPath = Join-Path $logDir ("{0}_{1}.log" -f $stamp, $safeName)
    $errLogPath = Join-Path $logDir ("{0}_{1}.stderr.log" -f $stamp, $safeName)

    Write-Host ""
    Write-Host "================================================================================" -ForegroundColor Cyan
    Write-Host ("START Run {0}/{1}: {2} ({3} -> {4}) | {5} | {6:n0}w" -f $runNum, $queuedRuns.Count, $r.Canon, $r.CfgCanon, $r.Cand, $r.Label, $runTargetWindows) -ForegroundColor White
    Write-Host ("LOG   {0}" -f $logPath) -ForegroundColor DarkGray
    Write-Host "================================================================================" -ForegroundColor Cyan

    $argv = @(
        "-NoProfile", "-File", "scripts/sweep-params.ps1",
        "-InputList", $PoolList,
        "-QueueDecay", "conservative",
        "-G5ReportOnly",
        "-Workers", [string]$Workers,
        "-SkipBuild",
        "-BinPath", $BinPath,
        "-OutputDir", $runDir
    )
    foreach ($k in $r.Args.Keys) {
        $v = $r.Args[$k]
        $argv += "-$k"
        $argv += $(if ($v -is [array]) { $v -join "," } else { [string]$v })
    }

    $runStartUtc = [DateTime]::UtcNow
    $proc = $null
    try {
        $proc = Start-Process -FilePath "pwsh" -ArgumentList $argv -WorkingDirectory $repoRoot `
            -NoNewWindow -PassThru -RedirectStandardOutput $logPath -RedirectStandardError $errLogPath

        while (-not $proc.HasExited) {
            Start-Sleep -Seconds $HeartbeatSeconds
            $proc.Refresh()
            $nowUtc = [DateTime]::UtcNow
            $runWinDone = [Math]::Min($runTargetWindows, (Get-CompletedJsonlCount $runDir))
            $totalWinDone = [Math]::Min($totalWindowsPlanned, $doneWindowsCompleted + $runWinDone)
            $runElapsed = ($nowUtc - $runStartUtc).TotalSeconds
            $totalElapsed = ($nowUtc - $startedUtc).TotalSeconds

            $rateTotal = if ($totalElapsed -gt 5 -and $totalWinDone -gt 0) { $totalWinDone / $totalElapsed } else { 0.0 }
            $rateRun = if ($runElapsed -gt 5 -and $runWinDone -gt 0) { $runWinDone / $runElapsed } else { $rateTotal }

            $runEtaStr = if ($rateRun -gt 0.05) {
                Format-Duration (($runTargetWindows - $runWinDone) / $rateRun)
            } else { "calc..." }
            $totalEtaStr = if ($rateTotal -gt 0.05) {
                $remSec = ($totalWindowsPlanned - $totalWinDone) / $rateTotal
                "{0} (~{1})" -f (Format-Duration $remSec), (Get-Date).AddSeconds($remSec).ToString("HH:mm")
            } else { "calc..." }

            $bar = Format-ProgressBar -Done $totalWinDone -Total $totalWindowsPlanned -Width 18
            $runPct = if ($runTargetWindows -gt 0) { 100.0 * $runWinDone / $runTargetWindows } else { 0.0 }
            $tsNow = (Get-Date).ToString("HH:mm:ss")
            Write-Host ("[{0}] {1} | Run {2}/{3} ({4}): {5,4:n0}/{6:n0}w ({7,5:F1}%) | Total: {8:n0}/{9:n0}w | {10,4:F1} w/s | Run ETA {11} | All ETA {12}" -f `
                $tsNow, $bar, $runNum, $queuedRuns.Count, $r.CfgCanon, $runWinDone, $runTargetWindows, $runPct, $totalWinDone, $totalWindowsPlanned, $rateTotal, $runEtaStr, $totalEtaStr) -ForegroundColor Yellow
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
        Stop-Run ("run {0} ({1}) failed with exit code {2}. Log: {3}" -f $r.CfgCanon, $r.RelDir, $exitCode, $logPath)
    }

    $summary = Join-Path $runDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) {
        Stop-Run ("run {0} ended without summary.txt. Log: {1}" -f $r.CfgCanon, $logPath)
    }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) {
        Stop-Run ("run {0} summary has no Captures line. Summary: {1}" -f $r.CfgCanon, $summary)
    }
    $summaryRows = [int]$capturesLine.Matches[0].Groups[1].Value
    if ($summaryRows -ne $windowsPerConfig) {
        Stop-Run ("run {0} scored {1} windows, expected {2}. Summary: {3}" -f $r.CfgCanon, $summaryRows, $windowsPerConfig, $summary)
    }

    $runSec = ([DateTime]::UtcNow - $runStartUtc).TotalSeconds
    $doneConfigs++
    $doneWindowsCompleted += $runTargetWindows
    $remConfigsAfter = $totalConfigs - $doneConfigs
    $totalElapsedNow = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
    $avgSecPerCfg = $totalElapsedNow / $doneConfigs
    $etaAfterSec = $remConfigsAfter * $avgSecPerCfg
    $etaAfterLocal = (Get-Date).AddSeconds($etaAfterSec).ToString("HH:mm")
    $doneBar = Format-ProgressBar -Done $doneWindowsCompleted -Total $totalWindowsPlanned -Width 18

    Write-Host ("DONE [{0}/{1}] {2} ({3}) in {4} | {5} | Left: {6} configs (~{7}, finish ~{8})" -f `
        $doneConfigs, $queuedRuns.Count, $r.CfgCanon, $r.Cand, (Format-Duration $runSec), $doneBar, $remConfigsAfter, (Format-Duration $etaAfterSec), $etaAfterLocal) -ForegroundColor Green
    Show-BlockSummary $summary
}

$totalSec = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
Write-Host ""
Write-Host "================ STAGE 6 REPLAY COMPLETE ================" -ForegroundColor Green
Write-Host ("Completed {0} configs ({1:n0} virgin window replays) in {2}." -f $doneConfigs, $doneWindowsCompleted, (Format-Duration $totalSec)) -ForegroundColor Green

if (-not $SkipDashboard) {
    $pyCmd = Resolve-PythonCommand
    Write-Host "Building Stage 6 dashboard and evaluating 7 blocking gates..." -ForegroundColor Cyan
    $rcDash = Invoke-PythonScript $pyCmd @("tournament/stage-6/dashboard/build_dashboard.py", "--run-dir", $Root, "--bin", $BinPath, "--data-dir", $DataDir, "--pool", $PoolList)
    if ($rcDash -ne 0) {
        Stop-Run "build_dashboard.py failed with exit code $rcDash."
    }
    Write-Host "Dashboard ready: tournament/stage-6/dashboard/stage-6-dashboard.html" -ForegroundColor Green
} else {
    Write-Host "Skipped dashboard build (-SkipDashboard). Run manually:" -ForegroundColor Yellow
    Write-Host "  py -3 tournament/stage-6/dashboard/build_dashboard.py" -ForegroundColor Cyan
}
Write-Host "=========================================================" -ForegroundColor Green
