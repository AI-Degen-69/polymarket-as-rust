<#
.SYNOPSIS
    Run the Stage 5 delay-envelope & benchmark blocks (20ms Ireland, 5ms London, 60ms Stress) with live 5-second window progress and ETA.
.DESCRIPTION
    Runs the 15 locked blocks of tournament/stage-5/PLAN.md (71-ie20-bench .. 85-s60-toxscale,
    48 configuration runs = 43,344 window replays) one block at a time on the pinned 903-window
    Stage 3 pool (0 virgin Stage 6 windows touched).
    Runs each block via sweep-params.ps1 in a child process while updating live window-by-window
    progress every HeartbeatSeconds (default 5s) directly in the same terminal: block %, total
    Stage 5 %, live windows/sec throughput, block ETA, total ETA, and estimated local finish time.
    Saves full per-block logs under logs/sweeps/stage-5/run-logs/ and prints each block's
    CONFIG LEADERBOARD and STRATEGY VERIFICATION immediately upon block completion.

    Implementation lives in scripts/run-stage.ps1. Stage data (blocks, pool)
    lives in scripts/stages/stage5.json. This wrapper only forwards the
    original Stage 5 parameters so existing commands keep working.
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -Phase 5A
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage5.ps1 -Resume
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "5A", "5B", "5C")]
    [string]$Phase = "all",
    [string]$BinPath = "target/release/poly-as.exe",
    [int]$Workers = 12,
    [int]$HeartbeatSeconds = 5,
    [string[]]$Block = @(),
    [string]$PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$PoolSha256 = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F",
    [string]$Root = "logs/sweeps/stage-5",
    [switch]$Resume,
    [switch]$DryRun
)

$forward = @{ Stage = 5 }
foreach ($key in $PSBoundParameters.Keys) { $forward[$key] = $PSBoundParameters[$key] }
& (Join-Path $PSScriptRoot "run-stage.ps1") @forward
# exit inside the & call only returns here with $LASTEXITCODE set.
if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }
