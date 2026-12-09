[CmdletBinding()]
param(
    [int]$WaitForPid = 29808
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$sweepsRoot = $PSScriptRoot
$wave2Log = Join-Path $sweepsRoot "stage1-queue-wave2.log"
$wave1StatusPath = Join-Path $sweepsRoot "stage1-queue-wave1-status.json"
$inv = [System.Globalization.CultureInfo]::InvariantCulture

function Write-WaiterLog {
    param([string]$Message)
    $stamp = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", $inv)
    $line = "[$stamp] $Message"
    Add-Content -LiteralPath $wave2Log -Value $line -Encoding utf8
    Write-Host $line
}

$proc = Get-Process -Id $WaitForPid -ErrorAction SilentlyContinue
if ($null -ne $proc) {
    Write-WaiterLog "Wave 2 armed and waiting for Wave 1 PID $WaitForPid to finish (keeping workers capped at 8)."
    Wait-Process -Id $WaitForPid -ErrorAction SilentlyContinue
    Write-WaiterLog "Wave 1 PID $WaitForPid exited. Repairing cosmetic status entries and starting Wave 2..."
} else {
    Write-WaiterLog "Wave 1 PID $WaitForPid not active. Repairing cosmetic status entries and starting Wave 2 immediately..."
}

if (Test-Path -LiteralPath $wave1StatusPath -PathType Leaf) {
    try {
        $doc = Get-Content -LiteralPath $wave1StatusPath -Raw | ConvertFrom-Json
        $changed = $false
        foreach ($entry in @($doc.sweeps)) {
            if ($entry.status -eq "failed" -and ([string]$entry.error) -like "*variable '*3'*" -and -not [string]::IsNullOrWhiteSpace([string]$entry.sweep_dir)) {
                $sumOk = Test-Path -LiteralPath (Join-Path $entry.sweep_dir "summary.txt") -PathType Leaf
                $recOk = Test-Path -LiteralPath (Join-Path $entry.sweep_dir "sweep-run-record.json") -PathType Leaf
                if ($sumOk -and $recOk) {
                    $entry.status = "completed"
                    $entry.error = $null
                    $changed = $true
                }
            }
        }
        if ($changed) {
            $tmp = "$wave1StatusPath.tmp"
            ($doc | ConvertTo-Json -Depth 10) | Set-Content -LiteralPath $tmp -Encoding utf8
            Move-Item -LiteralPath $tmp -Destination $wave1StatusPath -Force
            Write-WaiterLog "Repaired cosmetic status entries in $wave1StatusPath"
        }
    } catch {
        Write-WaiterLog "Warning: could not repair Wave 1 status file: $($_.Exception.Message)"
    }
}

& pwsh -NoProfile -File (Join-Path $sweepsRoot "run-stage1-queue.ps1") `
    -QueuePath (Join-Path $sweepsRoot "stage1-queue-wave2.json") `
    -StatusPath (Join-Path $sweepsRoot "stage1-queue-wave2-status.json") `
    -LogPath $wave2Log `
    -LedgerMd (Join-Path $sweepsRoot "stage1-directional-ledger.md") `
    -LedgerJsonl (Join-Path $sweepsRoot "stage1-directional-ledger.jsonl") `
    -BaselineJson (Join-Path $sweepsRoot "stage1-baseline.json")
