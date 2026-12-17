<#
.SYNOPSIS
    Run one tournament stage's locked blocks with live heartbeat progress.
.DESCRIPTION
    Single launcher for every stage (architecture review C6). Stage data —
    blocks/runs, pool, phases, resume support — lives in
    scripts/stages/stage<N>.json. This script owns the shared mechanics:
    pre-flight, the resume loop, the sweep argv, the heartbeat/ETA ticker,
    the Captures check after each block, and the failure tail.

    scripts/run-stage4.ps1, run-stage5.ps1, run-stage6.ps1, watch-stage3.ps1
    and watch-stage4.ps1 are thin wrappers that forward their original
    parameter surface to this launcher with -Stage set.

    Pool kinds:
      pinned  — fixed pool list, exact row count and SHA-256 (Stages 4-5).
      virgin  — Stage 6 only: gates.json thresholds, zero overlap with the
                Stage 3 pool, sealed-Holdout markers, pinned binary hash,
                one-shot -FreezePool, automatic dashboard rebuild.

    Stage 3 exists as a descriptor for -Watch only. It has no pool and no
    runs, so a run attempt stops.

    A block runs sweep-params.ps1 in a child process. Full output goes to
    Root/run-logs/<stamp>_<block>.log (stderr beside it). A finished block
    is never rerun: an existing block directory stops the run, except that
    -Resume skips blocks whose summary.txt Captures line matches the pool
    size (only where the descriptor allows resume).
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage.ps1 -Stage 5 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage.ps1 -Stage 5 -Phase 5A -Resume
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage.ps1 -Stage 6 -FreezePool
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage.ps1 -Stage 4 -Watch
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet(3, 4, 5, 6)]
    [int]$Stage,

    [string]$Phase = "all",
    [string[]]$Block = @(),
    [string]$BinPath = "",
    [string]$PinnedBinSha256 = "",
    [switch]$AllowBinaryChange,
    [int]$Workers = 12,
    [int]$HeartbeatSeconds = 5,
    [string]$PoolList = "",
    [string]$PoolSha256 = "",
    [string]$Stage3PoolList = "",
    [string]$DataDir = "",
    [string]$Root = "",
    [int]$MinVirginWindows = 0,
    [int]$MinUtcDates = 0,
    [switch]$FreezePool,
    [switch]$SkipGateVerify,
    [switch]$SkipDashboard,
    [switch]$Resume,
    [switch]$DryRun,

    [switch]$Watch,
    [int]$IntervalSeconds = 15,
    [int]$Iterations = 0,
    [int]$Windows = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($HeartbeatSeconds -lt 1) { $HeartbeatSeconds = 1 }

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

function Get-Prop($Obj, [string]$Name) {
    if ($null -eq $Obj) { return $null }
    $p = $Obj.PSObject.Properties[$Name]
    if ($null -eq $p) { return $null }
    return $p.Value
}

# Config count per unit: explicit "configs" (watch-only descriptors), else
# the product of the sweep-arg value counts (a scalar counts once). This
# matches the per-block config counts the old watch scripts hardcoded.
function Get-UnitConfigs($Unit) {
    $explicit = Get-Prop $Unit "configs"
    if ($null -ne $explicit) { return [int]$explicit }
    $count = 1
    $argsObj = Get-Prop $Unit "args"
    if ($null -ne $argsObj) {
        foreach ($prop in $argsObj.PSObject.Properties) {
            if ($prop.Value -is [array]) { $count *= $prop.Value.Count }
        }
    }
    return $count
}

function Get-UnitDisplay($Unit) {
    $candId = Get-Prop $Unit "cand"
    if (-not [string]::IsNullOrWhiteSpace([string]$candId)) { return [string]$candId }
    $cfg = Get-Prop $Unit "cfgCanon"
    if (-not [string]::IsNullOrWhiteSpace([string]$cfg)) { return [string]$cfg }
    $canon = Get-Prop $Unit "canon"
    if (-not [string]::IsNullOrWhiteSpace([string]$canon)) { return [string]$canon }
    return [string](Get-Prop $Unit "name")
}

function Get-UnitGroup($Unit) {
    $phase = Get-Prop $Unit "phase"
    if (-not [string]::IsNullOrWhiteSpace([string]$phase)) { return [string]$phase }
    $group = Get-Prop $Unit "group"
    if (-not [string]::IsNullOrWhiteSpace([string]$group)) { return [string]$group }
    return "-"
}

function Format-UnitLine($Unit) {
    $display = Get-UnitDisplay $Unit
    $name = [string](Get-Prop $Unit "name")
    $head = "  [{0}] {1}" -f (Get-UnitGroup $Unit), $display
    if ($name -ne $display) { $head += (" ({0})" -f $name) }
    $parts = @($head)
    $label = [string](Get-Prop $Unit "label")
    if (-not [string]::IsNullOrWhiteSpace($label)) { $parts += $label }
    $parts += ("{0} configs" -f (Get-UnitConfigs $Unit))
    return ($parts -join " | ")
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

# Captures count from a unit's summary.txt. Returns -1 when the summary or
# the Captures line is missing.
function Get-SummaryCaptures([string]$UnitDir) {
    $summary = Join-Path $UnitDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) { return -1 }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) { return -1 }
    return [int]$capturesLine.Matches[0].Groups[1].Value
}

function Test-UnitComplete([string]$UnitDir, [int]$ExpectedWindows) {
    return ((Get-SummaryCaptures $UnitDir) -eq $ExpectedWindows)
}

function Show-BlockSummary([string]$SummaryPath) {
    $lines = Get-Content -LiteralPath $SummaryPath
    $show = $false
    foreach ($ln in $lines) {
        if ($ln -match "^CONFIG LEADERBOARD|^STRATEGY VERIFICATION") { $show = $true }
        if ($show) { Write-Host ("  " + $ln) -ForegroundColor Gray }
    }
}

# --- Virgin-pool helpers (Stage 6 descriptor pool.kind = "virgin" only) ---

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
    & $exe @($prefix + $ScriptArgs) | Out-Host
    return $LASTEXITCODE
}

$holdoutMarkers = @(
    "holdout-sealed",
    "holdout-unsealed",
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

function Get-Stage3UsedSlugs([string]$Path, [int]$ExpectedSlugs) {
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
    if ($set.Count -ne $ExpectedSlugs) {
        Stop-Run "Stage 3 pool list $Path holds $($set.Count) unique slugs, expected $ExpectedSlugs."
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
        if ($origin -like "holdout-unsealed-*") { continue }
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

# --- Descriptor -------------------------------------------------------------
$descriptorPath = Join-Path $PSScriptRoot ("stages/stage{0}.json" -f $Stage)
if (-not (Test-Path -LiteralPath $descriptorPath -PathType Leaf)) {
    Stop-Run "stage descriptor not found at $descriptorPath"
}
$desc = Get-Content -LiteralPath $descriptorPath -Raw | ConvertFrom-Json
$stageTitle = [string](Get-Prop $desc "title")
if ([string]::IsNullOrWhiteSpace($stageTitle)) { $stageTitle = "STAGE $Stage" }
$allUnits = @($desc.units)

# --- Watch mode -------------------------------------------------------------
# Runs before Set-Location so a relative -Root resolves against the caller,
# exactly as watch-stage3.ps1 and watch-stage4.ps1 behaved.
if ($Watch) {
    if (-not (Get-Prop $desc "watch")) {
        Stop-Run "stage $Stage descriptor does not support -Watch. No watch-stage$Stage.ps1 existed; the launcher heartbeat covers run progress."
    }
    $watchRoot = $Root
    if ([string]::IsNullOrWhiteSpace($watchRoot)) { $watchRoot = [string](Get-Prop $desc "root") }
    $watchLabel = [string](Get-Prop $desc "watchLabel")
    if ([string]::IsNullOrWhiteSpace($watchLabel)) { $watchLabel = "Stage $Stage" }
    $watchWindows = $Windows
    if ($watchWindows -le 0) { $watchWindows = [int](Get-Prop $desc "windows") }

    $expected = @($allUnits | ForEach-Object {
        [pscustomobject]@{ Name = [string](Get-Prop $_ "name"); Configs = (Get-UnitConfigs $_) }
    })

    function Get-BlockState([string]$BlockRoot, [string]$Name, [int]$Configs, [int]$Win) {
        $dir = Join-Path $BlockRoot $Name
        if (-not (Test-Path -LiteralPath $dir)) { return $null }
        $info = Get-Item -LiteralPath $dir
        $done = Test-Path -LiteralPath (Join-Path $dir "summary.txt")
        $files = Get-CompletedJsonlCount $dir
        $expect = $Configs * $Win
        $last = Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        [pscustomobject]@{
            Name = $Name; Configs = $Configs; Done = $done; Files = $files; Expect = $expect
            Started = $info.CreationTime; LastWrite = if ($last) { $last.LastWriteTime } else { $null }
            Elapsed = (Get-Date) - $info.CreationTime
        }
    }

    $tick = 0
    while ($true) {
        $tick++
        $stamp = (Get-Date).ToString("HH:mm:ss")
        $rows = @()
        foreach ($e in $expected) {
            $s = Get-BlockState $watchRoot $e.Name $e.Configs $watchWindows
            if ($s) { $rows += $s }
        }
        if ($rows.Count -eq 0) {
            Write-Host "[$stamp] no $watchLabel output yet under $watchRoot"
        }
        foreach ($r in $rows) {
            $pct = if ($r.Expect -gt 0) { 100.0 * $r.Files / $r.Expect } else { 0 }
            $age = if ($r.LastWrite) { [int]((Get-Date) - $r.LastWrite).TotalSeconds } else { -1 }
            $eta = ""
            if ($pct -ge 3 -and -not $r.Done) {
                $perMin = $r.Files / [Math]::Max(1, ($r.Elapsed.TotalMinutes))
                if ($perMin -gt 0) { $eta = "  eta {0:n0}m" -f (($r.Expect - $r.Files) / $perMin) }
            }
            $state = if ($r.Done) { "DONE" } elseif ($age -ge 0 -and $age -lt 120) { "run " } else { "idle" }
            Write-Host ("[{0}] {1} {2}  files {3}/{4} ({5:n1}%)  configs {6}  elapsed {7:n0}m  last write {8}s ago{9}" -f `
                $stamp, $state, $r.Name, $r.Files, $r.Expect, $pct, $r.Configs, $r.Elapsed.TotalMinutes, $age, $eta)
        }
        $doneCount = @($rows | Where-Object { $_.Done }).Count
        $allDone = $doneCount -eq $expected.Count
        Write-Host ("[{0}] blocks done {1}/{2}{3}" -f $stamp, $doneCount, $expected.Count,
            $(if ($allDone) { "  ALL BLOCKS COMPLETE - read the summaries" } else { "" }))
        if ($allDone) { break }
        if ($Iterations -gt 0 -and $tick -ge $Iterations) { break }
        Start-Sleep -Seconds $IntervalSeconds
    }
    exit 0
}

# --- Run mode ---------------------------------------------------------------
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

$poolDesc = Get-Prop $desc "pool"
if ($null -eq $poolDesc) {
    Stop-Run "stage $Stage descriptor is watch-only (no pool, no runs). Use -Watch."
}
$poolKind = [string](Get-Prop $poolDesc "kind")
if ([string]::IsNullOrWhiteSpace($Root)) { $Root = [string](Get-Prop $desc "root") }
if ([string]::IsNullOrWhiteSpace($PoolList)) { $PoolList = [string](Get-Prop $poolDesc "list") }
if ([string]::IsNullOrWhiteSpace($PoolSha256)) { $PoolSha256 = [string](Get-Prop $poolDesc "sha256") }
$descResume = [bool](Get-Prop $desc "resume")
if ($Resume -and -not $descResume) {
    Stop-Run "stage $Stage descriptor does not support -Resume."
}

$windowsPerConfig = 0
$poolHash = $null
$poolCheck = $null
$planHash = $null
$planPath = $null
$binExists = $false
$binHash = $null
$pristineDir = $null
$manifestPath = $null
$stage3Slugs = $null

if ($poolKind -eq "virgin") {
    # Thresholds live in the descriptor's gates registry. PLAN.md owns the
    # rule; the registry holds the number, and the builder and page read it.
    $gatesPath = Join-Path $repoRoot ([string](Get-Prop $poolDesc "gates"))
    if (-not (Test-Path -LiteralPath $gatesPath)) {
        Stop-Run "gate registry missing at $gatesPath"
    }
    $gates = Get-Content -LiteralPath $gatesPath -Raw | ConvertFrom-Json
    if (-not $PSBoundParameters.ContainsKey('MinVirginWindows')) { $MinVirginWindows = [int]$gates.virginPoolMinWindows }
    if (-not $PSBoundParameters.ContainsKey('MinUtcDates')) { $MinUtcDates = [int]$gates.virginPoolMinUtcDates }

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
    if ([string]::IsNullOrWhiteSpace($Stage3PoolList)) {
        $Stage3PoolList = [string](Get-Prop $poolDesc "stage3PoolList")
    }
    if ([string]::IsNullOrWhiteSpace($PinnedBinSha256)) {
        $PinnedBinSha256 = [string](Get-Prop $poolDesc "pinnedBinSha256")
    }
    $pristineDir = Join-Path $DataDir "pristine"
    $manifestPath = Join-Path $pristineDir "manifest.json"
    $planPath = Join-Path $repoRoot ([string](Get-Prop $poolDesc "plan"))

    $expectedSlugs = Get-Prop $poolDesc "stage3ExpectedRows"
    if ($null -eq $expectedSlugs) { $expectedSlugs = 903 }
    $stage3Slugs = Get-Stage3UsedSlugs $Stage3PoolList ([int]$expectedSlugs)

    # --- Mode 1: -FreezePool (one-shot virgin pool export) ------------------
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
        Write-Host ("  pwsh -NoProfile -File scripts/run-stage{0}.ps1 -PoolSha256 {1}" -f $Stage, $newPoolSha) -ForegroundColor White
        Write-Host "============================================================" -ForegroundColor Green
        exit 0
    }
}

# --- Selection --------------------------------------------------------------
$units = @($allUnits)
$phases = @()
$phasesProp = Get-Prop $desc "phases"
if ($null -ne $phasesProp) { $phases = @($phasesProp | ForEach-Object { [string]$_ }) }

if ($Phase -ne "all") {
    if ($phases.Count -eq 0 -or $phases -notcontains $Phase) {
        $valid = (@("all") + $phases) -join ", "
        Stop-Run "unknown phase '$Phase' for stage $Stage (valid: $valid)"
    }
    $units = @($units | Where-Object { [string](Get-Prop $_ "phase") -eq $Phase })
}

if ($Block.Count -gt 0) {
    $Block = @($Block | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
    $unknown = @($Block | Where-Object {
        $needle = $_
        -not ($units | Where-Object {
            $u = $_
            $needle -eq [string](Get-Prop $u "name") -or
            $needle -eq [string](Get-Prop $u "canon") -or
            $needle -eq [string](Get-Prop $u "cand") -or
            $needle -eq [string](Get-Prop $u "cfgCanon") -or
            $needle -eq [string](Get-Prop $u "blockDir")
        })
    })
    if ($unknown.Count -gt 0) { Stop-Run "unknown block name: $($unknown -join ', ')" }
    $wanted = @($Block | Select-Object -Unique)
    $units = @($units | Where-Object {
        $u = $_
        $wanted -contains [string](Get-Prop $u "name") -or
        $wanted -contains [string](Get-Prop $u "canon") -or
        $wanted -contains [string](Get-Prop $u "cand") -or
        $wanted -contains [string](Get-Prop $u "cfgCanon") -or
        $wanted -contains [string](Get-Prop $u "blockDir")
    })
}

# --- Pre-flight -------------------------------------------------------------
if ($poolKind -eq "pinned") {
    $expectedRows = [int](Get-Prop $poolDesc "expectedRows")

    if ([string]::IsNullOrWhiteSpace($BinPath)) { $BinPath = "target/release/poly-as.exe" }
    if (-not (Test-Path -LiteralPath $BinPath -PathType Leaf)) {
        Stop-Run "release binary not found at $BinPath. Build it with: cargo build --release -p cli --bin poly-as"
    }
    $binExists = $true
    $binHash = (Get-FileHash -LiteralPath $BinPath -Algorithm SHA256).Hash

    if (-not (Test-Path -LiteralPath $PoolList -PathType Leaf)) {
        Stop-Run "pool list not found at $PoolList"
    }
    $poolRows = @(Get-Content -LiteralPath $PoolList | Where-Object { $_.Trim() -ne "" -and -not $_.TrimStart().StartsWith("#") })
    if ($poolRows.Count -ne $expectedRows) {
        Stop-Run "pool list holds $($poolRows.Count) rows, expected $expectedRows"
    }
    $poolHash = (Get-FileHash -LiteralPath $PoolList -Algorithm SHA256).Hash.ToUpperInvariant()
    if (-not [string]::IsNullOrWhiteSpace($PoolSha256) -and $poolHash -ne $PoolSha256.ToUpperInvariant()) {
        Stop-Run "pool SHA-256 $poolHash does not match the pinned $PoolSha256"
    }

    $running = @(Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'" -ErrorAction SilentlyContinue)
    if ($running.Count -gt 0) {
        Stop-Run ("poly-as.exe is running (pid {0}). Stop it or pick another profile before starting Stage {1}." -f (($running | ForEach-Object { $_.ProcessId }) -join ", "), $Stage)
    }

    $windowsPerConfig = $expectedRows
    $poolCheck = [pscustomobject]@{ Count = $expectedRows }
} elseif ($poolKind -eq "virgin") {
    if (-not (Test-Path -LiteralPath $planPath -PathType Leaf)) {
        Stop-Run "Stage 6 PLAN.md not found at $planPath"
    }
    $planHash = (Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash.ToUpperInvariant()

    $binExists = Test-Path -LiteralPath $BinPath -PathType Leaf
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
            Stop-Run "poly-as.exe is running (pid $pids). Wait for active capture/process to finish before starting Stage $Stage."
        }
    }

    $poolFrozen = Test-Path -LiteralPath $PoolList -PathType Leaf
    if (-not $poolFrozen) {
        if (-not $DryRun) {
            Stop-Run ("virgin pool list not found at {0}. Collect >= {1} virgin windows across >= {2} UTC dates, then run: pwsh -NoProfile -File scripts/run-stage{3}.ps1 -FreezePool" -f $PoolList, $MinVirginWindows, $MinUtcDates, $Stage)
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
        foreach ($u in $units) {
            Write-Host ("  [{0}] {1,-18} | {2,-4} | {3}" -f (Get-Prop $u "phase"), (Get-Prop $u "canon"), (Get-Prop $u "cand"), (Get-Prop $u "label"))
        }
        Write-Host "-----------------------------------------------------------------------"
        Write-Host "Next steps when collection reaches >= 300w across >= 7 UTC dates:" -ForegroundColor Cyan
        Write-Host ("  1. pwsh -NoProfile -File scripts/run-stage{0}.ps1 -FreezePool" -f $Stage)
        Write-Host "  2. Commit tournament/stage-6/inputs/pristine-virgin-oos.txt"
        Write-Host ("  3. pwsh -NoProfile -File scripts/run-stage{0}.ps1" -f $Stage)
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
} else {
    Stop-Run "unknown pool kind '$poolKind' in stage $Stage descriptor (expected pinned or virgin)."
}

# --- Queue / resume ---------------------------------------------------------
$queuedUnits = @()
$skippedCount = 0
foreach ($u in $units) {
    $unitDir = Join-Path $Root ([string](Get-Prop $u "name"))
    if (Test-Path -LiteralPath $unitDir) {
        if ($Resume -and (Test-UnitComplete $unitDir $windowsPerConfig)) {
            $skippedCount++
            continue
        }
        $hint = if ($descResume) { " Use -Resume to skip completed ${windowsPerConfig}w blocks, or inspect an incomplete directory first." } else { " A finished block is not rerun." }
        Stop-Run "block directory already exists: $unitDir.$hint"
    }
    $queuedUnits += $u
}

$totalUnitConfigs = 0
foreach ($u in $queuedUnits) { $totalUnitConfigs += (Get-UnitConfigs $u) }
$totalWindowsPlanned = $totalUnitConfigs * $windowsPerConfig

$estStr = ""
$estDesc = Get-Prop $desc "est"
if ($null -ne $estDesc) {
    $estMode = [string](Get-Prop $estDesc "mode")
    $estSecPerConfig = 0.0
    if ($estMode -eq "fixed") {
        $estSecPerConfig = [double](Get-Prop $estDesc "secondsPerConfig")
    } elseif ($estMode -eq "perWindow") {
        $estSecPerConfig = [Math]::Max([double](Get-Prop $estDesc "min"), $windowsPerConfig * [double](Get-Prop $estDesc "factor"))
    }
    if ($estSecPerConfig -gt 0) { $estStr = " | Initial est: ~{0}" -f (Format-Duration ($totalUnitConfigs * $estSecPerConfig)) }
}

Write-Host ""
Write-Host ("================ {0} PRE-FLIGHT OK ================" -f $stageTitle) -ForegroundColor Cyan
if ($poolKind -eq "virgin") {
    Write-Host ("PLAN.md   : {0} (SHA-256 {1}...)" -f $planPath, $planHash.Substring(0, 16))
}
if ($binExists) {
    Write-Host ("Binary    : {0} (SHA-256 {1}...)" -f $BinPath, $binHash.Substring(0, 16))
}
if ($poolKind -eq "virgin") {
    Write-Host ("Pool      : {0} ({1}w, {2} UTC dates, 0 overlap | SHA-256 {3}...)" -f $PoolList, $poolCheck.Count, $poolCheck.DateCount, $poolHash.Substring(0, 12))
} else {
    Write-Host ("Pool      : {0} ({1} rows | SHA-256 {2}...)" -f $PoolList, $windowsPerConfig, $poolHash.Substring(0, 12))
}
Write-Host ("Workers   : {0} | Phase: {1} | Heartbeat: {2}s | Skipped (Resume): {3}" -f $Workers, $Phase, $HeartbeatSeconds, $skippedCount)
Write-Host ("Queued    : {0} blocks | {1} configs ({2:n0} window replays){3}" -f $queuedUnits.Count, $totalUnitConfigs, $totalWindowsPlanned, $estStr)
Write-Host "-------------------------------------------------------"
foreach ($u in $queuedUnits) { Write-Host (Format-UnitLine $u) }
Write-Host "=======================================================" -ForegroundColor Cyan

if ($queuedUnits.Count -eq 0) {
    Write-Host ("All requested {0} blocks are already complete." -f $stageTitle) -ForegroundColor Green
    if ($poolKind -eq "virgin" -and -not $DryRun -and -not $SkipDashboard) {
        $pyCmd = Resolve-PythonCommand
        Write-Host "Building Stage 6 dashboard..." -ForegroundColor Cyan
        $rcDash = Invoke-PythonScript $pyCmd @([string](Get-Prop $poolDesc "dashboard"), "--run-dir", $Root, "--bin", $BinPath, "--data-dir", $DataDir, "--pool", $PoolList)
        if ($rcDash -ne 0) { Stop-Run "build_dashboard.py failed with exit code $rcDash." }
    }
    exit 0
}

if ($DryRun) {
    Write-Host "Dry run: no block started." -ForegroundColor Yellow
    exit 0
}

# --- Run loop with heartbeat ticker -----------------------------------------
$logDir = Join-Path $Root "run-logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$startedUtc = [DateTime]::UtcNow
$stamp = $startedUtc.ToString("yyyyMMddTHHmmssZ")
$doneConfigs = 0
$doneUnits = 0
$doneWindowsCompletedBlocks = 0

foreach ($u in $queuedUnits) {
    $unitNum = $doneUnits + 1
    $unitName = [string](Get-Prop $u "name")
    $display = Get-UnitDisplay $u
    $unitConfigs = Get-UnitConfigs $u
    $blockDir = Join-Path $Root $unitName
    $blockTargetWindows = $unitConfigs * $windowsPerConfig
    $safeName = ($unitName -replace "[\\/]+", "_")
    $logPath = Join-Path $logDir ("{0}_{1}.log" -f $stamp, $safeName)
    $errLogPath = Join-Path $logDir ("{0}_{1}.stderr.log" -f $stamp, $safeName)
    $label = [string](Get-Prop $u "label")

    $titleStr = $display
    if ($unitName -ne $display) { $titleStr += (" ({0})" -f $unitName) }
    if (-not [string]::IsNullOrWhiteSpace($label)) { $titleStr += " | $label" }

    Write-Host ""
    Write-Host "================================================================================" -ForegroundColor Cyan
    Write-Host ("START Block {0}/{1}: {2} | {3} configs ({4:n0}w)" -f $unitNum, $queuedUnits.Count, $titleStr, $unitConfigs, $blockTargetWindows) -ForegroundColor White
    Write-Host ("LOG   {0}" -f $logPath) -ForegroundColor DarkGray
    Write-Host "================================================================================" -ForegroundColor Cyan

    # Build an argv array. A hashtable cannot splat into a native command:
    # an array value is emitted once per element and the sweep rejects it.
    $argv = @(
        "-NoProfile", "-File", "scripts/sweep-params.ps1",
        "-InputList", $PoolList,
        "-QueueDecay", "conservative",
        "-G5ReportOnly",
        "-Workers", [string]$Workers,
        "-SkipBuild",
        "-BinPath", $BinPath,
        "-OutputDir", $blockDir
    )
    $argsObj = Get-Prop $u "args"
    if ($null -ne $argsObj) {
        foreach ($prop in $argsObj.PSObject.Properties) {
            $v = $prop.Value
            $argv += "-$($prop.Name)"
            $argv += $(if ($v -is [array]) { @($v | ForEach-Object { [string]$_ }) -join "," } else { [string]$v })
        }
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
                $tsNow, $bar, $unitNum, $queuedUnits.Count, $display, $blockWinDone, $blockTargetWindows, $blkPct, $totalWinDone, $totalWindowsPlanned, $rateTotal, $blockEtaStr, $totalEtaStr) -ForegroundColor Yellow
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
        Stop-Run ("block {0} ({1}) failed with exit code {2}. Log: {3}" -f $display, $unitName, $exitCode, $logPath)
    }

    $summary = Join-Path $blockDir "summary.txt"
    if (-not (Test-Path -LiteralPath $summary -PathType Leaf)) {
        Stop-Run ("block {0} ended without summary.txt. Log: {1}" -f $display, $logPath)
    }
    $capturesLine = Select-String -LiteralPath $summary -Pattern "^Captures:\s*(\d+)" | Select-Object -First 1
    if ($null -eq $capturesLine) {
        Stop-Run ("block {0} summary has no Captures line. Summary: {1}" -f $display, $summary)
    }
    $summaryRows = [int]$capturesLine.Matches[0].Groups[1].Value
    if ($summaryRows -ne $windowsPerConfig) {
        Stop-Run ("block {0} scored {1} windows, expected {2}. Summary: {3}" -f $display, $summaryRows, $windowsPerConfig, $summary)
    }

    $blockSec = ([DateTime]::UtcNow - $blockStartUtc).TotalSeconds
    $doneUnits++
    $doneConfigs += $unitConfigs
    $doneWindowsCompletedBlocks += $blockTargetWindows
    $remConfigsAfter = $totalUnitConfigs - $doneConfigs
    $totalElapsedNow = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
    $avgSecPerCfg = $totalElapsedNow / $doneConfigs
    $etaAfterSec = $remConfigsAfter * $avgSecPerCfg
    $etaAfterLocal = (Get-Date).AddSeconds($etaAfterSec).ToString("HH:mm")
    $doneBar = Format-ProgressBar -Done $doneWindowsCompletedBlocks -Total $totalWindowsPlanned -Width 18

    Write-Host ("DONE [{0}/{1}] {2} in {3} ({4:n0}s/cfg) | {5} | Left: {6} configs (~{7}, finish ~{8})" -f `
        $doneUnits, $queuedUnits.Count, $display, (Format-Duration $blockSec), ($blockSec / $unitConfigs), $doneBar, $remConfigsAfter, (Format-Duration $etaAfterSec), $etaAfterLocal) -ForegroundColor Green
    Show-BlockSummary $summary
}

$totalSec = ([DateTime]::UtcNow - $startedUtc).TotalSeconds
Write-Host ""
Write-Host ("================ {0} RUN COMPLETE ================" -f $stageTitle) -ForegroundColor Green
Write-Host ("Completed {0} blocks ({1} configs, {2:n0} window replays) in {3}." -f $doneUnits, $doneConfigs, $doneWindowsCompletedBlocks, (Format-Duration $totalSec)) -ForegroundColor Green

if ($poolKind -eq "virgin") {
    if (-not $SkipDashboard) {
        $pyCmd = Resolve-PythonCommand
        Write-Host "Building Stage 6 dashboard and evaluating 7 blocking gates..." -ForegroundColor Cyan
        $rcDash = Invoke-PythonScript $pyCmd @([string](Get-Prop $poolDesc "dashboard"), "--run-dir", $Root, "--bin", $BinPath, "--data-dir", $DataDir, "--pool", $PoolList)
        if ($rcDash -ne 0) {
            Stop-Run "build_dashboard.py failed with exit code $rcDash."
        }
        Write-Host "Dashboard ready: tournament/stage-6/dashboard/stage-6-dashboard.html" -ForegroundColor Green
    } else {
        Write-Host "Skipped dashboard build (-SkipDashboard). Run manually:" -ForegroundColor Yellow
        Write-Host "  py -3 tournament/stage-6/dashboard/build_dashboard.py" -ForegroundColor Cyan
    }
}

$afterRun = Get-Prop $desc "afterRun"
if ($null -ne $afterRun) {
    foreach ($line in @($afterRun)) {
        if ([string]::IsNullOrWhiteSpace([string]$line)) { continue }
        if ([string]$line -match "build_dashboard") {
            Write-Host ([string]$line) -ForegroundColor Cyan
        } else {
            Write-Host ([string]$line)
        }
    }
}
Write-Host "======================================================" -ForegroundColor Green
exit 0
