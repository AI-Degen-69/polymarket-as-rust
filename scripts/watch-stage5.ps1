param(
    [string]$Root = "logs/sweeps/stage-5",
    [int]$IntervalSeconds = 20,
    [int]$Iterations = 0,
    [int]$Windows = 903
)
$ErrorActionPreference = "Stop"
# Configs per block, from tournament/stage-5/PLAN.md section 4.
$expected = [ordered]@{
    "S5-B1-lat40"  = 5
    "S5-B1-lat100" = 5
    "S5-B1-lat250" = 5
    "S5-B2-lat40"  = 4
    "S5-B2-lat100" = 4
    "S5-B2-lat250" = 4
}

function Get-JsonlCount([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return 0 }
    $resolved = (Resolve-Path -LiteralPath $Path).ProviderPath
    return @([System.IO.Directory]::GetFiles($resolved, "*.jsonl", [System.IO.SearchOption]::AllDirectories) |
        Where-Object { -not $_.EndsWith(".inprogress.jsonl", [System.StringComparison]::OrdinalIgnoreCase) }).Count
}

$tick = 0
while ($true) {
    $tick++
    $stamp = (Get-Date).ToString("HH:mm:ss")
    $rows = @()
    foreach ($k in $expected.Keys) {
        $dir = Join-Path $Root $k
        if (-not (Test-Path -LiteralPath $dir)) { continue }
        $info = Get-Item -LiteralPath $dir
        $files = Get-JsonlCount $dir
        $expect = $expected[$k] * $Windows
        $done = Test-Path -LiteralPath (Join-Path $dir "summary.txt")
        $last = Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $rows += [pscustomobject]@{ Name = $k; Done = $done; Files = $files; Expect = $expect
            Elapsed = (Get-Date) - $info.CreationTime; Age = if ($last) { [int]((Get-Date) - $last.LastWriteTime).TotalSeconds } else { -1 } }
    }
    if ($rows.Count -eq 0) { Write-Host "[$stamp] no Stage 5 output yet under $Root" }
    foreach ($r in $rows) {
        $pct = if ($r.Expect -gt 0) { 100.0 * $r.Files / $r.Expect } else { 0 }
        $state = if ($r.Done) { "DONE" } elseif ($r.Age -ge 0 -and $r.Age -lt 180) { "run " } else { "idle" }
        Write-Host ("[{0}] {1} {2}  files {3}/{4} ({5:n1}%)  elapsed {6:n0}m  last write {7}s ago" -f `
            $stamp, $state, $r.Name, $r.Files, $r.Expect, $pct, $r.Elapsed.TotalMinutes, $r.Age)
    }
    $doneCount = @($rows | Where-Object { $_.Done }).Count
    Write-Host ("[{0}] blocks done {1}/{2}" -f $stamp, $doneCount, $expected.Count)
    if ($doneCount -eq $expected.Count) { break }
    if ($Iterations -gt 0 -and $tick -ge $Iterations) { break }
    Start-Sleep -Seconds $IntervalSeconds
}
