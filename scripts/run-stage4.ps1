<#
.SYNOPSIS
    Run the Stage 4 mechanism-ablation blocks one at a time.
.DESCRIPTION
    Runs the nine blocks of tournament/stage-4/PLAN.md section 5 in order.
    Each block replays the pinned 903-window Stage 3 pool on 903 windows.
    Pre-flight checks stop the run when a condition of PLAN.md section 10 fails.
    A failed block stops the run. A finished block is never rerun.

    Implementation lives in scripts/run-stage.ps1. Stage data (blocks, pool)
    lives in scripts/stages/stage4.json. This wrapper only forwards the
    original Stage 4 parameters so existing commands keep working.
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

$forward = @{ Stage = 4 }
foreach ($key in $PSBoundParameters.Keys) { $forward[$key] = $PSBoundParameters[$key] }
& (Join-Path $PSScriptRoot "run-stage.ps1") @forward
# exit inside the & call only returns here with $LASTEXITCODE set.
if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }
