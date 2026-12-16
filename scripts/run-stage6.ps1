<#
.SYNOPSIS
    Run the Stage 6 pre-registered clean virgin OOS evaluation (65-b & 46-b + 44-c Benchmark) with live 5-second progress and automatic dashboard build.
.DESCRIPTION
    Executes the locked 4 canonical blocks (6 configuration runs) of tournament/stage-6/PLAN.md:
      - Phase 6A (Ireland 20 ms, primary gated arm): 86-oos-ie20-cand (86-a 65-b, 86-b 46-b) + 87-oos-ie20-bench (87-a 44-c)
      - Phase 6B (London 5 ms, co-location arm):    88-oos-lon5-cand (88-a 65-b, 88-b 46-b) + 89-oos-lon5-bench (89-a 44-c)

    Fail-closed guards enforce:
      - Virgin pool floor >= 300 complete windows across >= 7 distinct UTC dates
      - 0 overlap with tournament/stage-3/inputs/pristine-903w.txt (Stages 1-5)
      - 0 sealed Holdout stems/markers and 0 .inprogress artifacts
      - Pinned release poly-as.exe SHA-256 (unless -AllowBinaryChange is explicitly passed)
      - Zero conflicting running poly-as.exe processes
      - Automatic Stage 6 dashboard rebuild and 7-gate verdict readout on completion (unless -SkipDashboard)

    One-shot pool freeze on 20.12 (after collecting >= 300w across >= 7 UTC dates):
      pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool
    Then commit tournament/stage-6/inputs/pristine-virgin-oos.txt and run:
      pwsh -NoProfile -File scripts/run-stage6.ps1

    Implementation lives in scripts/run-stage.ps1 (pool kind "virgin").
    Stage data (runs, pool paths, pinned hash) lives in
    scripts/stages/stage6.json; thresholds stay in
    tournament/stage-6/gates.json. This wrapper only forwards the original
    Stage 6 parameters so existing commands keep working.
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1 -DryRun
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1 -FreezePool
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1
.EXAMPLE
    pwsh -NoProfile -File scripts/run-stage6.ps1 -Phase 6A -Resume
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "6A", "6B")]
    [string]$Phase = "all",
    [string[]]$Block = @(),
    [string]$BinPath = "",
    [string]$PinnedBinSha256 = "72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A",
    [switch]$AllowBinaryChange,
    [int]$Workers = 12,
    [int]$HeartbeatSeconds = 5,
    [string]$PoolList = "tournament/stage-6/inputs/pristine-virgin-oos.txt",
    [string]$PoolSha256 = "",
    [string]$Stage3PoolList = "tournament/stage-3/inputs/pristine-903w.txt",
    [string]$DataDir = "",
    [string]$Root = "logs/sweeps/stage-6",
    [int]$MinVirginWindows = 0,
    [int]$MinUtcDates = 0,
    [switch]$FreezePool,
    [switch]$SkipGateVerify,
    [switch]$SkipDashboard,
    [switch]$Resume,
    [switch]$DryRun
)

$forward = @{ Stage = 6 }
foreach ($key in $PSBoundParameters.Keys) { $forward[$key] = $PSBoundParameters[$key] }
& (Join-Path $PSScriptRoot "run-stage.ps1") @forward
# exit inside the & call only returns here with $LASTEXITCODE set.
if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }
