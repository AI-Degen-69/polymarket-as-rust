<#
.SYNOPSIS
    Print Stage 4 block progress in a second terminal.
.DESCRIPTION
    Implementation lives in scripts/run-stage.ps1 -Stage 4 -Watch. Block
    names and config counts derive from scripts/stages/stage4.json. This
    wrapper only forwards the original parameters so existing commands
    keep working.
.EXAMPLE
    pwsh -NoProfile -File scripts/watch-stage4.ps1
#>
[CmdletBinding()]
param(
    [string]$Root = "logs/sweeps/stage-4",
    [int]$IntervalSeconds = 15,
    [int]$Iterations = 0,
    [int]$Windows = 903
)

$forward = @{ Stage = 4; Watch = $true }
foreach ($key in $PSBoundParameters.Keys) { $forward[$key] = $PSBoundParameters[$key] }
& (Join-Path $PSScriptRoot "run-stage.ps1") @forward
# exit inside the & call only returns here with $LASTEXITCODE set.
if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }
