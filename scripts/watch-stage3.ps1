<#
.SYNOPSIS
    Print Stage 3 block progress in a second terminal.
.DESCRIPTION
    Implementation lives in scripts/run-stage.ps1 -Stage 3 -Watch. Block
    names and config counts live in scripts/stages/stage3.json. This wrapper
    only forwards the original parameters so existing commands keep working.
.EXAMPLE
    pwsh -NoProfile -File scripts/watch-stage3.ps1
#>
[CmdletBinding()]
param(
    [string]$Root = "logs/sweeps/stage-3",
    [int]$IntervalSeconds = 15,
    [int]$Iterations = 0,
    [int]$Windows = 903
)

$forward = @{ Stage = 3; Watch = $true }
foreach ($key in $PSBoundParameters.Keys) { $forward[$key] = $PSBoundParameters[$key] }
& (Join-Path $PSScriptRoot "run-stage.ps1") @forward
# exit inside the & call only returns here with $LASTEXITCODE set.
if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }
