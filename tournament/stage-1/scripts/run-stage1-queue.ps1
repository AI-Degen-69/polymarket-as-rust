[CmdletBinding()]
param(
    [string]$QueuePath = (Join-Path $PSScriptRoot "stage1-queue-wave1.json"),
    [string]$StatusPath = (Join-Path $PSScriptRoot "stage1-queue-wave1-status.json"),
    [string]$LogPath = (Join-Path $PSScriptRoot "stage1-queue.log"),
    [string]$LedgerMd = (Join-Path $PSScriptRoot "stage1-directional-ledger.md"),
    [string]$LedgerJsonl = (Join-Path $PSScriptRoot "stage1-directional-ledger.jsonl"),
    [string]$BaselineJson = (Join-Path $PSScriptRoot "stage1-baseline.json"),
    [string]$BinPath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$sweepsRoot = $PSScriptRoot
$repoRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $sweepsRoot))
if ([string]::IsNullOrWhiteSpace($BinPath)) {
    $BinPath = Join-Path $repoRoot "target\sweep-build\release\poly-as.exe"
}
if (-not (Test-Path -LiteralPath $BinPath -PathType Leaf)) {
    throw "Isolated release binary not found: $BinPath"
}
if (-not (Test-Path -LiteralPath $QueuePath -PathType Leaf)) {
    throw "Queue file not found: $QueuePath"
}

$sweepScript = Join-Path $repoRoot "scripts\sweep-params.ps1"
$analyzerScript = Join-Path $sweepsRoot "analyze_stage1_sweep.py"
$inv = [System.Globalization.CultureInfo]::InvariantCulture

function Write-QueueLog {
    param([string]$Message)
    $stamp = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
    $line = "[$stamp] $Message"
    Add-Content -LiteralPath $LogPath -Value $line -Encoding utf8
    Write-Host $line
}

function Save-QueueStatus {
    param($StatusObj)
    $tmp = "$StatusPath.tmp"
    ($StatusObj | ConvertTo-Json -Depth 10) | Set-Content -LiteralPath $tmp -Encoding utf8
    Move-Item -LiteralPath $tmp -Destination $StatusPath -Force
}

$queue = Get-Content -LiteralPath $QueuePath -Raw | ConvertFrom-Json
$statusById = [ordered]@{}
if (Test-Path -LiteralPath $StatusPath -PathType Leaf) {
    $rawStatus = Get-Content -LiteralPath $StatusPath -Raw
    if (-not [string]::IsNullOrWhiteSpace($rawStatus)) {
        $prevStatus = $rawStatus | ConvertFrom-Json
        if ($null -ne $prevStatus -and $null -ne $prevStatus.PSObject.Properties["sweeps"]) {
            foreach ($entry in @($prevStatus.sweeps)) {
                if ($null -ne $entry -and -not [string]::IsNullOrWhiteSpace([string]$entry.id)) {
                    $statusById[[string]$entry.id] = $entry
                }
            }
        }
    }
}

foreach ($item in @($queue.sweeps)) {
    $id = [string]$item.id
    if (-not $statusById.Contains($id)) {
        $statusById[$id] = [PSCustomObject]@{
            id               = $id
            description      = [string]$item.description
            expected_configs = [int]$item.expected_configs
            status           = "queued"
            sweep_dir        = $null
            started_utc      = $null
            completed_utc    = $null
            elapsed_sec      = $null
            top_result       = $null
            error            = $null
        }
    }
}

$statusDoc = [PSCustomObject]@{
    campaign     = [string]$queue.campaign
    updated_utc  = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
    bin_path     = $BinPath
    sweeps       = @($statusById.Values)
}
Save-QueueStatus -StatusObj $statusDoc

Write-QueueLog "Stage 1 queue started: $($queue.sweeps.Count) sweep(s) staged | Bin=$BinPath"

foreach ($item in @($queue.sweeps)) {
    $id = [string]$item.id
    $st = $statusById[$id]

    if ($st.status -eq "completed" -and -not [string]::IsNullOrWhiteSpace([string]$st.sweep_dir)) {
        $sumCheck = Join-Path $st.sweep_dir "summary.txt"
        $recCheck = Join-Path $st.sweep_dir "sweep-run-record.json"
        if ((Test-Path -LiteralPath $sumCheck) -and (Test-Path -LiteralPath $recCheck)) {
            & python $analyzerScript --sweep-id $id --sweep-dir $st.sweep_dir --workers ([int]$queue.sample.workers) --ledger-md $LedgerMd --ledger-jsonl $LedgerJsonl --baseline-json $BaselineJson --notes ([string]$item.description) 2>&1 | ForEach-Object { Add-Content -LiteralPath $LogPath -Value $_ -Encoding utf8 }
            Write-QueueLog "SKIP completed sweep $id ($($st.sweep_dir))"
            continue
        }
    }

    $utcTag = [DateTime]::UtcNow.ToString("dd-MM_HH-mm-ssZ", $inv)
    $outDir = Join-Path $sweepsRoot ("stage1_{0}_{1}" -f $id, $utcTag)
    $st.status = "running"
    $st.sweep_dir = $outDir
    $st.started_utc = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
    $st.error = $null
    $statusDoc.updated_utc = $st.started_utc
    $statusDoc.sweeps = @($statusById.Values)
    Save-QueueStatus -StatusObj $statusDoc

    Write-QueueLog "START $id ($($item.expected_configs) configs) -> $outDir"

    $argList = [System.Collections.Generic.List[string]]::new()
    foreach ($baseArg in @(
        "-NoProfile", "-File", $sweepScript,
        "-AllCaptures",
        "-SampleWindows", ([string]$queue.sample.windows),
        "-SampleSeed", ([string]$queue.sample.seed),
        "-SampleMode", ([string]$queue.sample.mode),
        "-SampleSplit", ([string]$queue.sample.split),
        "-QueueDecay", ([string]$queue.sample.queue_decay),
        "-Workers", ([string]$queue.sample.workers),
        "-SkipBuild",
        "-BinPath", $BinPath,
        "-OutputDir", $outDir
    )) {
        $argList.Add($baseArg)
    }

    if ($null -ne $item.params) {
        foreach ($prop in $item.params.PSObject.Properties) {
            $pName = "-" + $prop.Name
            $pVal = $prop.Value
            if ($pVal -is [System.Array]) {
                $argList.Add($pName)
                $argList.Add((@($pVal | ForEach-Object { [string]$_ }) -join ","))
            } elseif ($pVal -is [double] -or $pVal -is [float] -or $pVal -is [decimal]) {
                $argList.Add($pName)
                $argList.Add(([double]$pVal).ToString("R", $inv))
            } else {
                $argList.Add($pName)
                $argList.Add([string]$pVal)
            }
        }
    }

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        & pwsh @argList 2>&1 | ForEach-Object {
            Add-Content -LiteralPath $LogPath -Value $_ -Encoding utf8
        }
        $exitCode = $LASTEXITCODE
        $sw.Stop()
        if ($exitCode -ne 0) {
            throw "sweep-params.ps1 exited with code $exitCode"
        }
        $sumPath = Join-Path $outDir "summary.txt"
        $recPath = Join-Path $outDir "sweep-run-record.json"
        if (-not (Test-Path -LiteralPath $sumPath) -or -not (Test-Path -LiteralPath $recPath)) {
            throw "Missing expected output files in $outDir"
        }

        & python $analyzerScript --sweep-id $id --sweep-dir $outDir --workers ([int]$queue.sample.workers) --ledger-md $LedgerMd --ledger-jsonl $LedgerJsonl --baseline-json $BaselineJson --notes ([string]$item.description) 2>&1 | ForEach-Object {
            Add-Content -LiteralPath $LogPath -Value $_ -Encoding utf8
        }
        if ($LASTEXITCODE -ne 0) {
            throw "analyze_stage1_sweep.py exited with code $LASTEXITCODE"
        }

        $recObj = Get-Content -LiteralPath $recPath -Raw | ConvertFrom-Json
        $st.status = "completed"
        $st.completed_utc = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
        $st.elapsed_sec = [Math]::Round($sw.Elapsed.TotalSeconds, 2)
        $st.top_result = $recObj.top_result
        $st.error = $null
        $statusDoc.updated_utc = $st.completed_utc
        $statusDoc.sweeps = @($statusById.Values)
        Save-QueueStatus -StatusObj $statusDoc

        Write-QueueLog ('DONE {0} in {1:F1}s | Top={2} Net0=${3}' -f $id, $st.elapsed_sec, $recObj.top_result.config_id, $recObj.top_result.net0_usd)
    } catch {
        $sw.Stop()
        $errMsg = $_.Exception.Message
        $st.status = "failed"
        $st.completed_utc = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
        $st.elapsed_sec = [Math]::Round($sw.Elapsed.TotalSeconds, 2)
        $st.error = $errMsg
        $statusDoc.updated_utc = $st.completed_utc
        $statusDoc.sweeps = @($statusById.Values)
        Save-QueueStatus -StatusObj $statusDoc
        Write-QueueLog "FAIL $id : $errMsg"
    }
}

Write-QueueLog "Stage 1 queue finished."
