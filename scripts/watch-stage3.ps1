param(
    [string]$Root = "logs/sweeps/stage-3",
    [int]$IntervalSeconds = 15,
    [int]$Iterations = 0,
    [int]$Windows = 903
)
$ErrorActionPreference = "Stop"
# Configs per block, from PLAN.md section 4.
$expected = [ordered]@{
    "S2-01a-anchor-and-kelly-prob"      = 4
    "S2-01b-kelly-ep07-toxic-plateau"   = 5
    "S2-02a-kelly-ep07-cap100"          = 4
    "S2-02b-kelly-scale-grid"           = 6
    "S2-04a-small-safe-canary"          = 2
    "S2-04d-leg1-const-notional"        = 4
    "S2-05d-maxpair-970k"               = 1
}

function Get-JsonlCount([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return 0 }
    return @([System.IO.Directory]::GetFiles($Path, "*.jsonl", [System.IO.SearchOption]::AllDirectories) |
        Where-Object { -not $_.EndsWith(".inprogress.jsonl", [System.StringComparison]::OrdinalIgnoreCase) }).Count
}

function Get-BlockState([string]$Root, [string]$Name, [int]$Configs) {
    $dir = Join-Path $Root $Name
    if (-not (Test-Path -LiteralPath $dir)) { return $null }
    $info = Get-Item -LiteralPath $dir
    $done = Test-Path -LiteralPath (Join-Path $dir "summary.txt")
    $files = Get-JsonlCount $dir
    $expect = $Configs * $Windows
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
    foreach ($k in $expected.Keys) {
        $s = Get-BlockState $Root $k $expected[$k]
        if ($s) { $rows += $s }
    }
    if ($rows.Count -eq 0) {
        Write-Host "[$stamp] no Stage 3 output yet under $Root"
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
