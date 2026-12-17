# Tests for the unified stage launcher (scripts/run-stage.ps1, C6).
# Run: pwsh -NoProfile -File scripts/stage-launcher.tests.ps1
#
# DryRun and Watch paths only. No sweep ever starts. Stage 4/5 DryRun tests
# accept the "poly-as.exe is running" stop while a capture is active, because
# pinned-pool DryRun refuses to proceed then (original launcher behaviour).
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$script:Failures = 0
$repoRoot = Split-Path -Parent $PSScriptRoot

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if ($Condition) {
        Write-Host "PASS: $Message"
    } else {
        Write-Host "FAIL: $Message" -ForegroundColor Red
        $script:Failures++
    }
}

function Invoke-Launcher {
    param([string[]]$ArgList)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = @(& pwsh -NoProfile -File @ArgList 2>&1 | ForEach-Object { "$_" })
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
    return [pscustomobject]@{ Code = $code; Text = ($out -join "`n") }
}

function Get-DescriptorConfigs($Unit) {
    $count = 1
    if ($null -ne $Unit.PSObject.Properties["configs"]) { return [int]$Unit.configs }
    foreach ($prop in $Unit.args.PSObject.Properties) {
        if ($prop.Value -is [array]) { $count *= $prop.Value.Count }
    }
    return $count
}

# --- AST parse (same gate as CONSTRAINTS.md for scripts/*.ps1) -------------
foreach ($name in @("run-stage.ps1", "run-stage4.ps1", "run-stage5.ps1", "run-stage6.ps1",
        "watch-stage3.ps1", "watch-stage4.ps1", "stage-launcher.tests.ps1")) {
    $path = Join-Path $PSScriptRoot $name
    $tokens = $null
    $errors = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
    Assert-True ($errors.Count -eq 0) "$name parses with zero errors"
}

# --- Descriptor shape --------------------------------------------------------
$desc4 = Get-Content -LiteralPath (Join-Path $PSScriptRoot "stages/stage4.json") -Raw | ConvertFrom-Json
$desc5 = Get-Content -LiteralPath (Join-Path $PSScriptRoot "stages/stage5.json") -Raw | ConvertFrom-Json
$desc6 = Get-Content -LiteralPath (Join-Path $PSScriptRoot "stages/stage6.json") -Raw | ConvertFrom-Json
$desc3 = Get-Content -LiteralPath (Join-Path $PSScriptRoot "stages/stage3.json") -Raw | ConvertFrom-Json

Assert-True (@($desc4.units).Count -eq 9) "stage4 descriptor holds 9 blocks"
Assert-True (@($desc5.units).Count -eq 15) "stage5 descriptor holds 15 blocks"
Assert-True (@($desc6.units).Count -eq 6) "stage6 descriptor holds 6 runs"
Assert-True (@($desc3.units).Count -eq 7) "stage3 descriptor holds 7 watch blocks"

$total4 = 0; foreach ($u in $desc4.units) { $total4 += Get-DescriptorConfigs $u }
$total5 = 0; foreach ($u in $desc5.units) { $total5 += Get-DescriptorConfigs $u }
$total6 = 0; foreach ($u in $desc6.units) { $total6 += Get-DescriptorConfigs $u }
$total3 = 0; foreach ($u in $desc3.units) { $total3 += Get-DescriptorConfigs $u }
Assert-True ($total4 -eq 41) "stage4 configs derive to 41 (got $total4)"
Assert-True ($total5 -eq 48) "stage5 configs derive to 48 (got $total5)"
Assert-True ($total6 -eq 6) "stage6 configs derive to 6 (got $total6)"
Assert-True ($total3 -eq 26) "stage3 watch configs total 26 (got $total3)"

Assert-True ($desc4.units[0].name -eq "S4-01a-cap100" -and $desc4.units[8].name -eq "S4-L02b-lat100") "stage4 first/last block names survive transcription"
Assert-True ($desc5.units[0].canon -eq "71-ie20-bench" -and $desc5.units[14].canon -eq "85-s60-toxscale") "stage5 first/last canon names survive transcription"
Assert-True ($desc6.units[0].cfgCanon -eq "86-a" -and $desc6.units[5].cfgCanon -eq "89-a") "stage6 first/last config names survive transcription"
Assert-True ($desc6.units[0].name -eq "S6-01-cand-lat20/86-a_65-b") "stage6 nested run dir survives transcription"
Assert-True ($desc4.pool.kind -eq "pinned" -and $desc4.pool.expectedRows -eq 903) "stage4 pool is pinned at 903 rows"
Assert-True ($desc6.pool.kind -eq "virgin") "stage6 pool kind stays virgin"
Assert-True ($desc5.resume -eq $true -and $desc4.resume -eq $false) "resume support matches the old launchers (5 yes, 4 no)"

# --- Behavioural DryRun / Watch ----------------------------------------------
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("stage-launcher-test-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null
$fakeBin = Join-Path $tmpRoot "fake-poly-as.exe"
"not a real binary; dry-run tests only hash it" | Set-Content -LiteralPath $fakeBin -Encoding UTF8

$runningNow = @(
    Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'" -ErrorAction SilentlyContinue
).Count -gt 0

try {
    # Stage 4 DryRun through the wrapper.
    $r4 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage4.ps1"), "-DryRun",
        "-Root", (Join-Path $tmpRoot "stage4"), "-BinPath", $fakeBin)
    if ($runningNow) {
        Assert-True ($r4.Code -eq 1 -and $r4.Text -match "poly-as\.exe is running") "stage4 wrapper DryRun stops on the running capture (exit $($r4.Code))"
    } else {
        Assert-True ($r4.Code -eq 0) "stage4 wrapper DryRun exits 0"
        Assert-True ($r4.Text -match "S4-01a-cap100" -and $r4.Text -match "S4-L02b-lat100") "stage4 DryRun lists first and last blocks"
        Assert-True ($r4.Text -match "41 configs") "stage4 DryRun totals 41 configs"
    }

    # Stage 5 DryRun filtered to one phase through the wrapper.
    $r5 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage5.ps1"), "-DryRun", "-Phase", "5B",
        "-Root", (Join-Path $tmpRoot "stage5"), "-BinPath", $fakeBin)
    if ($runningNow) {
        Assert-True ($r5.Code -eq 1 -and $r5.Text -match "poly-as\.exe is running") "stage5 wrapper DryRun stops on the running capture (exit $($r5.Code))"
    } else {
        Assert-True ($r5.Code -eq 0) "stage5 wrapper DryRun exits 0"
        Assert-True ($r5.Text -match "77-lon5-ktoxic") "stage5 DryRun lists a 5B block"
        Assert-True ($r5.Text -notmatch "71-ie20-bench") "stage5 DryRun -Phase 5B excludes 5A blocks"
        Assert-True ($r5.Text -match "16 configs") "stage5 DryRun -Phase 5B totals 16 configs"
    }

    # Stage 6 DryRun through the wrapper (pool frozen in this repo).
    $r6 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage6.ps1"), "-DryRun")
    Assert-True ($r6.Code -eq 0) "stage6 wrapper DryRun exits 0 (exit $($r6.Code))"
    Assert-True ($r6.Text -match "86-a_65-b") "stage6 DryRun lists the first locked block"
    Assert-True ($r6.Text -match "\[6A\] 65-b \(") "stage6 DryRun shows the candidate id as the identity"

    # Stage 6 selector by config id.
    $r6b = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage6.ps1"), "-DryRun", "-Block", "86-a")
    Assert-True ($r6b.Code -eq 0 -and $r6b.Text -match "65-b") "stage6 DryRun accepts -Block 86-a"
    Assert-True ($r6b.Text -notmatch "89-a") "stage6 DryRun -Block 86-a excludes other configs"

    # Stage 6 selector by candidate id covers both delay arms.
    $r6c = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage6.ps1"), "-DryRun", "-Block", "65-b")
    Assert-True ($r6c.Code -eq 0 -and $r6c.Text -match "86-a_65-b" -and $r6c.Text -match "88-a_65-b") "stage6 DryRun -Block 65-b selects both arms"
    Assert-True ($r6c.Text -notmatch "46-b") "stage6 DryRun -Block 65-b excludes other candidates"

    # Unknown block stops before any pre-flight.
    $rBad = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage5.ps1"), "-DryRun", "-Block", "NOPE-zzz",
        "-Root", (Join-Path $tmpRoot "stage5bad"), "-BinPath", $fakeBin)
    Assert-True ($rBad.Code -eq 1 -and $rBad.Text -match "unknown block") "unknown block name stops with exit 1"

    # Watch stage 4 with one finished block on disk.
    $watch4Root = Join-Path $tmpRoot "watch4/S4-01a-cap100"
    New-Item -ItemType Directory -Force -Path $watch4Root | Out-Null
    "Captures: 903" | Set-Content -LiteralPath (Join-Path $watch4Root "summary.txt") -Encoding UTF8
    "" | Set-Content -LiteralPath (Join-Path $watch4Root "a.jsonl") -Encoding UTF8
    "" | Set-Content -LiteralPath (Join-Path $watch4Root "b.jsonl") -Encoding UTF8
    $w4 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/watch-stage4.ps1"),
        "-Root", (Join-Path $tmpRoot "watch4"), "-Iterations", "1", "-IntervalSeconds", "1")
    Assert-True ($w4.Code -eq 0) "watch-stage4 wrapper exits 0 after 1 iteration"
    Assert-True ($w4.Text -match "S4-01a-cap100") "watch-stage4 reports the finished block"
    Assert-True ($w4.Text -match "blocks done 1/9") "watch-stage4 counts 1 of 9 done"

    # Watch stage 3 with one finished block on disk.
    $watch3Root = Join-Path $tmpRoot "watch3/S2-01a-anchor-and-kelly-prob"
    New-Item -ItemType Directory -Force -Path $watch3Root | Out-Null
    "Captures: 903" | Set-Content -LiteralPath (Join-Path $watch3Root "summary.txt") -Encoding UTF8
    $w3 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/watch-stage3.ps1"),
        "-Root", (Join-Path $tmpRoot "watch3"), "-Iterations", "1", "-IntervalSeconds", "1")
    Assert-True ($w3.Code -eq 0 -and $w3.Text -match "blocks done 1/7") "watch-stage3 counts 1 of 7 done"

    # Watch on a stage that never had a watcher stops.
    $w5 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage.ps1"), "-Stage", "5", "-Watch")
    Assert-True ($w5.Code -eq 1 -and $w5.Text -match "does not support -Watch") "stage 5 -Watch stops (no watcher ever existed)"

    # Stage 3 run attempt stops (watch-only descriptor).
    $r3 = Invoke-Launcher @(
        (Join-Path $repoRoot "scripts/run-stage.ps1"), "-Stage", "3", "-DryRun")
    Assert-True ($r3.Code -eq 1 -and $r3.Text -match "watch-only") "stage 3 run attempt stops as watch-only"
} finally {
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if ($script:Failures -gt 0) {
    Write-Host "FAILURES: $script:Failures" -ForegroundColor Red
    exit 1
}
Write-Host "All stage-launcher tests passed."
