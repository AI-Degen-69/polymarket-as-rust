# Tests for the ANSI helpers embedded in scripts/sweep-params.ps1.
# Run: pwsh -NoProfile -File scripts/sweep-style.tests.ps1
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$script:Failures = 0
$esc = [char]27

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if ($Condition) {
        Write-Host "PASS: $Message"
    } else {
        Write-Host "FAIL: $Message" -ForegroundColor Red
        $script:Failures++
    }
}

function Get-VisibleText {
    param([string]$Text)
    return ($Text -replace "$esc\[[0-9;]*m", "")
}

function Get-DisplayWidth {
    param([string]$Text)
    # '⚡' is one UTF-16 unit but two terminal cells.
    $visible = Get-VisibleText $Text
    return ($visible.Length + ([regex]::Matches($visible, "⚡").Count))
}

# Load only the helper block so the script body (which needs captures and a binary) does not run.
$scriptText = Get-Content -LiteralPath (Join-Path $PSScriptRoot "sweep-params.ps1") -Raw
$startMarker = "# Ensure UTF-8 console rendering"
$endMarker = "# Parameter Parsing & Validation"
$start = $scriptText.IndexOf($startMarker)
$end = $scriptText.IndexOf($endMarker)
if ($start -lt 0 -or $end -le $start) {
    throw "Could not locate the helper block in sweep-params.ps1"
}
$helperBlock = $scriptText.Substring($start, $end - $start)

$previousNoColor = $env:NO_COLOR
try {
    Remove-Item Env:NO_COLOR -ErrorAction SilentlyContinue
    Invoke-Expression $helperBlock
    # Test stdout is redirected, so force color on to exercise the escape sequences.
    $script:UseAnsi = $true

    # --- PnL cells -------------------------------------------------------
    foreach ($value in @(1.2345, -1.2345, 0.0)) {
        $pnl = Format-SignedPnlCell -Value $value -Width 9
        $markout = Format-SignedMarkoutCell -Value $value -Width 6
        Assert-True ((Get-VisibleText $pnl).Length -eq 9) "PnL cell width is 9 for $value"
        Assert-True ((Get-VisibleText $markout).Length -eq 6) "markout cell width is 6 for $value"
    }
    Assert-True ((Get-VisibleText (Format-SignedPnlCell -Value 1.2345)) -eq "  +1.2345") "positive PnL pads before coloring"
    Assert-True ((Get-VisibleText (Format-SignedPnlCell -Value -1.2345)) -eq "  -1.2345") "negative PnL pads before coloring"
    Assert-True ((Get-VisibleText (Format-SignedPnlCell -Value 0.0)) -eq "  +0.0000") "zero PnL pads before coloring"
    Assert-True ((Format-SignedPnlCell -Value 1.2345).Contains("$esc[32m")) "positive PnL is green"
    Assert-True ((Format-SignedPnlCell -Value -1.2345).Contains("$esc[31m")) "negative PnL is red"
    Assert-True ((Format-SignedPnlCell -Value 0.0).Contains("$esc[90m")) "zero PnL is muted"
    Assert-True ((Format-SignedPnlCell -Value 1.2345 -Bold $true).Contains("$esc[1;32m")) "bold positive PnL is bold green"

    # --- Rebate cells ----------------------------------------------------
    Assert-True ((Get-VisibleText (Format-RebateCell -Value 0.42 -Width 7)).Length -eq 7) "rebate width is 7"
    Assert-True ((Format-RebateCell -Value 0.42 -Width 7).Contains("$esc[36m")) "positive rebate is cyan"
    Assert-True ((Format-RebateCell -Value 0.0 -Width 7).Contains("$esc[90m")) "zero rebate is muted"
    Assert-True ((Format-RebateCell -Value -0.42 -Width 7).Contains("$esc[31m")) "negative rebate is red"

    # --- Signed percent cells (ROI) ----------------------------------------
    $pctPos = Format-SignedPctCell -Ratio 0.0155 -Width 8
    Assert-True ((Get-VisibleText $pctPos) -eq '  +1.55%') "positive pct shows +1.55%"
    Assert-True ((Get-VisibleText $pctPos).Length -eq 8) "pct cell width is 8"
    Assert-True ($pctPos.Contains("$esc[32m")) "positive pct is green"
    $pctNeg = Format-SignedPctCell -Ratio -0.0044 -Width 8
    Assert-True ((Get-VisibleText $pctNeg) -eq '  -0.44%') "negative pct shows -0.44%"
    Assert-True ($pctNeg.Contains("$esc[31m")) "negative pct is red"
    $pctZero = Format-SignedPctCell -Ratio 0.0 -Width 8
    Assert-True ($pctZero.Contains("$esc[90m")) "zero pct is muted"
    $pctNaN = Format-SignedPctCell -Ratio ([double]::NaN) -Width 8
    Assert-True ((Get-VisibleText $pctNaN) -eq '     n/a') "NaN pct renders n/a"
    Assert-True ($pctNaN.Contains("$esc[90m")) "NaN pct is muted"

    # --- Trading ROI ratio (single definition) -----------------------------
    $roiBasic = Get-TradingRoiRatio -Deployed 1000.0 -Returned 1020.0 -FeesPaid 5.0
    Assert-True ($roiBasic -eq 0.015) "ROI deducts fees: (1020-1000-5)/1000"
    $roiNeg = Get-TradingRoiRatio -Deployed 1000.0 -Returned 990.0 -FeesPaid 5.0
    Assert-True ($roiNeg -eq -0.015) "ROI goes negative when trading loses"
    $roiEmpty = Get-TradingRoiRatio -Deployed 0.0 -Returned 0.0 -FeesPaid 0.0
    Assert-True ([double]::IsNaN($roiEmpty)) "ROI is NaN when nothing deployed"
    $roiSample = Get-TradingRoiRatio -Deployed 523.10 -Returned 531.25 -FeesPaid 0.41
    Assert-True ([Math]::Abs($roiSample - 0.014797) -lt 1e-6) "ROI matches the leaderboard sample figure"

    # --- Fee cells & Dollar formatting ----------------------------------
    $zeroFee = Format-FeeCell -FeePaidPositive 0.0 -Width 9 -IncludeDollar $true
    Assert-True ((Get-VisibleText $zeroFee) -eq " -`$0.0000") "zero fee has single minus and dollar sign"
    Assert-True (-not (Get-VisibleText $zeroFee).Contains("--")) "zero fee has no double minus"
    $posFee = Format-FeeCell -FeePaidPositive 0.1234 -Width 9 -IncludeDollar $true
    Assert-True ((Get-VisibleText $posFee) -eq " -`$0.1234") 'positive fee paid renders as -$0.1234'
    Assert-True (-not (Get-VisibleText $posFee).Contains("--")) "positive fee has no double minus"

    $pnlPct = Format-SignedPnlWithPctCell -Value -3.8439 -Pct -0.0145 -Width 20 -IncludeDollar $true
    Assert-True ((Get-VisibleText $pnlPct).Contains("-`$3.8439")) 'negative PnL includes -$ sign'
    Assert-True (-not (Get-VisibleText $pnlPct).Contains("--")) "negative PnL has no double minus"

    # --- Parameter diff cells -------------------------------------------
    $changed = Format-ParamCell -Label "MaxPx" -CurrVal "0.7" -PrevVal "off" -IsLeftColumn $false
    Assert-True ($changed.Contains("$esc[1;33m")) "changed parameter is bold yellow"
    Assert-True ($changed.Contains("⚡ (was: off)")) "changed parameter shows the previous value"

    $unchanged = Format-ParamCell -Label "Gamma" -CurrVal "0.12" -PrevVal "0.12" -IsLeftColumn $false
    Assert-True (-not $unchanged.Contains("⚡")) "unchanged parameter has no diff badge"

    $firstConfig = Format-ParamCell -Label "Gamma" -CurrVal "0.12" -PrevVal "" -IsLeftColumn $false
    Assert-True (-not $firstConfig.Contains("⚡")) "first config has no diff badge"

    $leftChanged = Format-ParamCell -Label "Gamma" -CurrVal "0.15" -PrevVal "0.12" -IsLeftColumn $true
    $leftUnchanged = Format-ParamCell -Label "Gamma" -CurrVal "0.15" -PrevVal "0.15" -IsLeftColumn $true
    Assert-True ((Get-DisplayWidth $leftChanged) -eq 37) "left column keeps a fixed display width when changed"
    Assert-True ((Get-DisplayWidth $leftChanged) -eq (Get-DisplayWidth $leftUnchanged)) "diff badge does not shift the left column separator"
    Assert-True ((Get-DisplayWidth $leftUnchanged) -eq ((Get-VisibleText $leftUnchanged).Length)) "unchanged left cell has no double-width glyphs"

    # --- Entry-price sweep detection -------------------------------------
    Assert-True (-not (Test-EntryPriceSwept -Prices @("off") -DefaultEntryPrice 0.65)) "single 'off' entry price hides the MaxPx column"
    Assert-True (-not (Test-EntryPriceSwept -Prices @("0.65") -DefaultEntryPrice 0.65)) "configured 0.65 entry price hides the MaxPx column"
    Assert-True (Test-EntryPriceSwept -Prices @("0.60") -DefaultEntryPrice 0.65) "non-default 0.60 entry price shows the MaxPx column"
    Assert-True (Test-EntryPriceSwept -Prices @("off", "0.65") -DefaultEntryPrice 0.65) "two entry prices show the MaxPx column"
    Assert-True (-not (Test-EntryPriceSwept -Prices @("off") -DefaultEntryPrice ([double]::NaN))) "cap-off default (NaN) still hides an all-'off' column"
    $sweptThrew = $false
    try { $null = Test-EntryPriceSwept -Prices @("0.65") } catch { $sweptThrew = $true }
    Assert-True $sweptThrew "Test-EntryPriceSwept refuses a call without -DefaultEntryPrice (no hardcoded 0.65)"

    # --- Plain mode ------------------------------------------------------
    $script:UseAnsi = $false
    $plainPnl = Format-SignedPnlCell -Value 1.2345 -Width 9
    $plainCell = Format-ParamCell -Label "MaxPx" -CurrVal "0.7" -PrevVal "off" -IsLeftColumn $false
    Assert-True (-not $plainPnl.Contains($esc)) "NO_COLOR PnL contains no escape sequences"
    Assert-True (-not $plainCell.Contains($esc)) "NO_COLOR diff cell contains no escape sequences"
    Assert-True ($plainCell.Contains("⚡ (was: off)")) "diff badge stays readable without color"
    Assert-True ((Get-VisibleText $plainPnl) -eq "  +1.2345") "plain PnL keeps padding"

    # --- NO_COLOR presence semantics ------------------------------------
    # The gate is ($null -eq $env:NO_COLOR) -and (not redirected); test the NO_COLOR half.
    $env:NO_COLOR = ""
    Assert-True (-not ($null -eq $env:NO_COLOR)) "empty NO_COLOR counts as set (disables color)"
    Remove-Item Env:NO_COLOR
    Assert-True ($null -eq $env:NO_COLOR) "unset NO_COLOR allows color"

    # --- Window-level survival inputs (IS/OOS split, MaxDD) ---------------
    $survSmall = Get-SurvivalInputs -CapRuns @() -TotalWindows 3 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 100.0 -AllocatedCapital 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(10.0, -20.0, 10.0)
    # equity 100 -> 110 -> 90 -> 100: peak 110, trough 90 => (110-90)/110 = 18.18%
    Assert-True ([Math]::Abs($survSmall.MaxDD - 18.18181818) -lt 1e-6) "3-window series reports 18.18% MaxDD from peak equity"

    # No opening balance defined: equity starts at the $250 default, not at SumVolIn.
    # equity 250 -> 260 -> 240 -> 250: peak 260, trough 240 => 7.69%
    $survDefaultOpen = Get-SurvivalInputs -CapRuns @() -TotalWindows 3 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 1000.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(10.0, -20.0, 10.0)
    Assert-True ([Math]::Abs($survDefaultOpen.MaxDD - 7.69230769) -lt 1e-6) "undefined opening balance defaults to 250 for drawdown equity"

    # Owner example: 250 -> 500 -> 375 is exactly a 25% peak-to-trough drawdown.
    $survPeak500 = Get-SurvivalInputs -CapRuns @() -TotalWindows 2 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 1000.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(250.0, -125.0)
    Assert-True ([Math]::Abs($survPeak500.MaxDD - 25.0) -lt 1e-9) "500 peak falling 125 reads as exactly 25% drawdown"
    Assert-True ([double]::IsNaN($survSmall.IS) -and [double]::IsNaN($survSmall.OOS)) "under 4 windows skips the IS/OOS split"

    $survSplit = Get-SurvivalInputs -CapRuns @() -TotalWindows 10 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(-1.0, 2.0, 2.0, 2.0, 2.0, 2.0, 1.0, 1.0, 1.0, 1.0)
    Assert-True ($survSplit.ISWin -eq 7 -and $survSplit.OOSWin -eq 3) "10 windows split 7 IS / 3 OOS"
    Assert-True ([Math]::Abs(($survSplit.IS + $survSplit.OOS) - 13.0) -lt 1e-9) "random split assigns every window to exactly one side"
    Assert-True ($survSplit.OOS -le 6.0 -and $survSplit.OOS -ge -3.0) "OOS median stays inside the sample range"
    $survSplitAgain = Get-SurvivalInputs -CapRuns @() -TotalWindows 10 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(-1.0, 2.0, 2.0, 2.0, 2.0, 2.0, 1.0, 1.0, 1.0, 1.0)
    Assert-True ([Math]::Abs($survSplitAgain.OOS - $survSplit.OOS) -lt 1e-12 -and [Math]::Abs($survSplitAgain.Retain - $survSplit.Retain) -lt 1e-12) "same seed reproduces the same split"

    $survEven = Get-SurvivalInputs -CapRuns @() -TotalWindows 10 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
    Assert-True ([Math]::Abs($survEven.OOS - 6.0) -lt 1e-9 -and [Math]::Abs($survEven.IS - 14.0) -lt 1e-9) "equal window nets split 6 OOS / 14 IS"
    Assert-True ([Math]::Abs($survEven.Retain - 100.0) -lt 1e-9) "equal window nets read 100% retention"

    # --- CHRON_RET_PCT chronological per-window retention -----------------
    $survChron = Get-SurvivalInputs -CapRuns @() -TotalWindows 10 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 1.0, 1.0, 1.0)
    # By index the last 3 windows are OOS: OOS sum 3.0, IS sum 21.0.
    # Per window: (3/3) / (21/7) = 33.33%, not the raw 3/21 = 14.3%.
    Assert-True ([Math]::Abs($survChron.ChronIS - 21.0) -lt 1e-9) "chronological split keeps the last 30% of the window order as OOS"
    Assert-True ([Math]::Abs($survChron.ChronRetain - 33.33333333) -lt 1e-6) "CHRON_RET_PCT normalizes per window so the 166/387 count gap does not penalize OOS"

    # --- Split method label (OOS_NET_0_USD / CHRON_RET_PCT inputs) ---------
    Assert-True ($survChron.SplitMethod -eq "random-median") 'a complete window series is labelled random-median'
    $survFallback = Get-SurvivalInputs -CapRuns @(
        [pscustomobject]@{ Windows = 5; NetPlusRebNum = 10.0 },
        [pscustomobject]@{ Windows = 5; NetPlusRebNum = -2.0 }
    ) -TotalWindows 10 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @()
    # No window series: the split falls back to the capture order, so the label must say so.
    Assert-True ($survFallback.SplitMethod -eq "chronological") 'capture-level fallback is labelled chronological, not a random median'
    Assert-True ([Math]::Abs($survFallback.IS - 9.2) -lt 1e-9 -and [Math]::Abs($survFallback.OOS + 1.2) -lt 1e-9) 'the fallback splits prorated capture totals along the chronological order'
    $survNoSplit = Get-SurvivalInputs -CapRuns @() -TotalWindows 3 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(1.0, 1.0, 1.0)
    Assert-True ($survNoSplit.SplitMethod -eq "none") 'a series too short to split reports no method'

    # --- MAX_DD_PCT AllocatedCapital & Drag/Tail MergePos statistics -------
    $survG45 = Get-SurvivalInputs -CapRuns @() -TotalWindows 4 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 1000.0 -AllocatedCapital 50.0 -SumGross 55.0 -SumSettle -23.62 -SumUnreal 0.0 `
        -SumMergeNet 78.61 -SumMergePos 89.03 -SumMergeNegLoss 10.42 -WindowNets @(15.0, -9.71, 25.0, 26.30)
    # equity 50 -> 65 -> 55.29 -> 80.29 -> 106.59: peak 65, trough 55.29 => 14.94%
    Assert-True ([Math]::Abs($survG45.MaxDD - 14.93846154) -lt 1e-6) 'MaxDD is the peak-to-trough fraction of peak equity (14.94%), not the dip over one-window capital'

    $survUserDD = Get-SurvivalInputs -CapRuns @() -TotalWindows 2 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 1000.0 -AllocatedCapital 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(50.0, -50.0)
    Assert-True ([Math]::Abs($survUserDD.MaxDD - 33.33333333) -lt 1e-6) "peak 150 back to 100 reads as a 33.3% drawdown"

    # Cumulative losses that exceed allocated capital give a drawdown above 100%. It must not be capped.
    $survDeepDD = Get-SurvivalInputs -CapRuns @() -TotalWindows 3 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 100.0 -AllocatedCapital 50.0 -SumGross -90.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(-30.0, -30.0, -30.0)
    # equity 50 -> 20 -> -10 -> -40: peak 50, trough -40 => 180%, not 100%.
    Assert-True ([Math]::Abs($survDeepDD.MaxDD - 180.0) -lt 1e-6) 'drawdown past zero equity is not capped at 100% (180% expected)'
    $evalDeepDD = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal 10.0 -RetainVal 70.0 -MaxDDVal $survDeepDD.MaxDD -NbrVal 100.0 -TotalWindows 450
    Assert-True ($evalDeepDD.MAX_DD_PCT -eq "FAIL") 'MAX_DD_PCT fails an uncapped drawdown above the 25% limit'
    Assert-True ([Math]::Abs($survG45.Drag - (23.62 / 89.03 * 100.0)) -lt 1e-6) "Expiry drag divides settlement loss by positive merge gains"
    Assert-True ([Math]::Abs($survG45.TailDrag - (34.04 / 89.03 * 100.0)) -lt 1e-6) "Tail drag adds negative merge losses to settlement losses"
    $survPartialWindows = Get-SurvivalInputs -CapRuns @() -TotalWindows 6 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 1000.0 -SumGross 10.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @(5.0, 5.0, 5.0, 5.0)
    Assert-True ([double]::IsNaN($survPartialWindows.IS)) 'Partial window series (4 of 6 windows) is not scored as the full sample'

    $evalPass = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal 10.0 -RetainVal 70.0 -MaxDDVal 19.4 -NbrVal 100.0 -TotalWindows 450
    Assert-True ($evalPass.Verdict -eq "APPROVED") 'a config clearing every semantic gate is APPROVED'
    Assert-True ($evalPass.MIN_WIN_N -eq "PASS" -and $evalPass.IS_NET_0_USD -eq "PASS" -and $evalPass.OOS_NET_0_USD -eq "PASS" -and $evalPass.CHRON_RET_PCT -eq "PASS" -and $evalPass.MAX_DD_PCT -eq "PASS" -and $evalPass.NBR_PCT -eq "PASS") 'the result carries the six canonical unit-explicit gate IDs'
    # Drag/Tail left the gate set (refactor/sweep-semantic-gate-ids): a wild drag reading cannot block.
    $mkDragRow = {
        param([string]$px)
        [PSCustomObject]@{
            Gamma = "0.12"; VarSpr = "true"; MinT = "1"; XTick = '$0.08'; MaxP = "0.8"
            MaxPx = $px; LLTh = '$0.015'; LLWin = "1000"; LLCd = "1000"; LLDir = "true"
            HSkew = "1"; T1Cap = "true"; T1Trig = "off"; EntryDelay = "15s"; EntryCut = "120s"
            NetPnLNum = 10.0; ISNum = 10.0; OOSNum = 10.0; RetainNum = 70.0; MaxDDNum = 19.4
            DragNum = 99.0; TailDragNum = 400.0; WindowsNum = 450; NbrNum = [double]::NaN
            MIN_WIN_N = ""; IS_NET_0_USD = ""; OOS_NET_0_USD = ""; CHRON_RET_PCT = ""; MAX_DD_PCT = ""; NBR_PCT = ""; Verdict = ""
        }
    }
    $dragRows = @((& $mkDragRow '$0.50'), (& $mkDragRow '$0.55'))
    Update-SurvivalVerdicts -Sorted $dragRows
    Assert-True ($dragRows[0].Verdict -eq "APPROVED" -and $dragRows[1].Verdict -eq "APPROVED") 'Drag/Tail 99%/400% stays a statistic and never blocks the verdict'
    Assert-True (-not ($dragRows[0].PSObject.Properties.Name -contains "DRAG_PCT")) 'no drag gate ID exists on the row'
    $evalG4Gated = Evaluate-SurvivalGateRow -ISVal -1.0 -OOSVal 5.0 -RetainVal 90.0 -MaxDDVal 1.0 -NbrVal 100.0 -TotalWindows 450
    Assert-True ($evalG4Gated.MAX_DD_PCT -eq "GATED" -and $evalG4Gated.Verdict -eq "FAIL(IS_NET_0_USD)") 'MAX_DD_PCT cannot read PASS when IS_NET_0_USD fails, so no config passes on drawdown alone'
    $evalRetFail = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal 10.0 -RetainVal 11.66 -MaxDDVal 20.9 -NbrVal 100.0 -TotalWindows 450
    Assert-True ($evalRetFail.Verdict -eq "FAIL(CHRON_RET_PCT)") 'CHRON_RET_PCT under 50% reports its canonical ID'
    $evalNbrFail = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal 10.0 -RetainVal 70.0 -MaxDDVal 20.9 -NbrVal 33.0 -TotalWindows 450
    Assert-True ($evalNbrFail.Verdict -eq "FAIL(NBR_PCT)") 'NBR_PCT under 60% reports its canonical ID'
    $evalOosFail = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal -5.0 -RetainVal 70.0 -MaxDDVal 20.9 -NbrVal 100.0 -TotalWindows 450
    Assert-True ($evalOosFail.Verdict -eq "FAIL(OOS_NET_0_USD)") 'OOS_NET_0_USD under $0 reports its canonical ID'

    # --- Filter 4: minimum sample size (MIN_WIN_N, windows only) ---
    $evalUnder = Evaluate-SurvivalGateRow -ISVal 31.68 -OOSVal 1.61 -RetainVal 11.66 -MaxDDVal 24.49 -NbrVal 100.0 -TotalWindows 241
    Assert-True ($evalUnder.Verdict -eq "UNDERPOWERED(MIN_WIN_N)") '241 accepted windows reports UNDERPOWERED(MIN_WIN_N) instead of FAIL/APPROVED'
    Assert-True ($evalUnder.MIN_WIN_N -eq "FAIL" -and $evalUnder.CHRON_RET_PCT -eq "FAIL") 'UNDERPOWERED still shows the measured gate cells'
    $evalUnderPass = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal 10.0 -RetainVal 70.0 -MaxDDVal 19.4 -NbrVal 100.0 -TotalWindows 399
    Assert-True ($evalUnderPass.Verdict -eq "UNDERPOWERED(MIN_WIN_N)") '399 accepted windows is still below the 400-window bar'
    $evalAtBar = Evaluate-SurvivalGateRow -ISVal 10.0 -OOSVal 10.0 -RetainVal 70.0 -MaxDDVal 19.4 -NbrVal 100.0 -TotalWindows 400
    Assert-True ($evalAtBar.MIN_WIN_N -eq "PASS" -and $evalAtBar.Verdict -eq "APPROVED") '400 accepted windows meets the bar and can be APPROVED'
    Assert-True ((Get-VisibleText (Format-VerdictCell -Verdict "UNDERPOWERED(MIN_WIN_N)" -Width 23)).Length -eq 23) 'UNDERPOWERED(MIN_WIN_N) fits the widened verdict field'

    # --- NBR_PCT Manhattan-1 adjacency + OOS neighbor survival ------------
    $mkRow = {
        param([string]$px, [string]$t1, [double]$isv, [double]$oosv, [double]$netv)
        [PSCustomObject]@{
            Gamma = "0.12"; VarSpr = "true"; MinT = "1"; XTick = '$0.08'; MaxP = "0.8"
            MaxPx = $px; LLTh = '$0.015'; LLWin = "1000"; LLCd = "1000"; LLDir = "true"
            HSkew = "1"; T1Cap = "true"; T1Trig = $t1; EntryDelay = "15s"; EntryCut = "120s"
            NetPnLNum = $netv; ISNum = $isv; OOSNum = $oosv
            RetainNum = 100.0; MaxDDNum = 10.0; DragNum = 20.0; TailDragNum = 25.0
            NbrNum = [double]::NaN; MIN_WIN_N = ""; IS_NET_0_USD = ""; OOS_NET_0_USD = ""; CHRON_RET_PCT = ""; MAX_DD_PCT = ""; NBR_PCT = ""; Verdict = ""
        }
    }
    $gridRows = @(
        (& $mkRow '$0.50' "off" 10.0 10.0 20.0),
        (& $mkRow '$0.55' "off" 10.0 -2.0 8.0),
        (& $mkRow '$0.60' "off" 10.0 10.0 20.0)
    )
    Update-SurvivalVerdicts -Sorted $gridRows
    Assert-True ([Math]::Abs($gridRows[0].NbrNum - 0.0) -lt 1e-9) 'NBR_PCT Manhattan-1 skips non-adjacent $0.60 and rejects OOS-negative $0.55'
    Assert-True ([Math]::Abs($gridRows[1].NbrNum - 100.0) -lt 1e-9) "NBR_PCT interior cell sees both immediate neighbors"

    # A row's window count must reach the verdict, or a sweep would still print APPROVED.
    $gridRows[0] | Add-Member -NotePropertyName WindowsNum -NotePropertyValue 241
    $gridRows[0] | Add-Member -NotePropertyName FillsNum -NotePropertyValue 5000
    Update-SurvivalVerdicts -Sorted @($gridRows[0], $gridRows[1])
    Assert-True ($gridRows[0].Verdict -eq "UNDERPOWERED(MIN_WIN_N)") "Update-SurvivalVerdicts forwards the row's WindowsNum into the verdict"
    Assert-True ($gridRows[0].Verdict -eq "UNDERPOWERED(MIN_WIN_N)") "5000 fills on 241 windows cannot rescue the window bar"
    Assert-True ($gridRows[1].Verdict -ne "UNDERPOWERED(MIN_WIN_N)") "A row without a window count keeps the legacy verdict path"

    $gridRows[0].WindowsNum = 450
    Update-SurvivalVerdicts -Sorted @($gridRows[0], $gridRows[1])
    Assert-True ($gridRows[0].Verdict -ne "UNDERPOWERED(MIN_WIN_N)") "450 windows clears the bar even with 5000 fills on record"

    $capRuns = @(
        [PSCustomObject]@{ Windows = 2; NetPlusRebNum = 5.0 },
        [PSCustomObject]@{ Windows = 2; NetPlusRebNum = -10.0 }
    )
    $survFallback = Get-SurvivalInputs -CapRuns $capRuns -TotalWindows 4 -IsMultiCapture $true -CaptureCount 2 `
        -SumVolIn 100.0 -AllocatedCapital 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @()
    # equity 100 -> 105 -> 95: peak 105, trough 95 => 9.52%
    Assert-True ([Math]::Abs($survFallback.MaxDD - 9.52380952) -lt 1e-6) "no window nets falls back to capture-level MaxDD on peak equity"
    $survSingle = Get-SurvivalInputs -CapRuns @($capRuns[0]) -TotalWindows 2 -IsMultiCapture $false -CaptureCount 1 `
        -SumVolIn 100.0 -SumGross 0.0 -SumSettle 0.0 -SumUnreal 0.0 -WindowNets @()
    Assert-True ([double]::IsNaN($survSingle.MaxDD)) "single capture without window nets reports MaxDD n/a"

    # --- Read-CaptureJsonlMetrics: summary telemetry & legacy fallbacks ---
    $tmpMetricDir = Join-Path ([System.IO.Path]::GetTempPath()) ("sweep-metrics-test-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $tmpMetricDir | Out-Null
    try {
        $fakeCap = [PSCustomObject]@{ Name = "cap.jsonl"; Stem = "cap"; Windows = 1 }
        $fullPath = Join-Path $tmpMetricDir "full.jsonl"
        @(
            '{"event":"summary","payload":{"realized_pnl_micro":5000000,"unrealized_pnl_micro":0,"net_pnl_micro":5000000,"estimated_rebate_micro":100000,"total_pairs_merged_micro":20000000,"fills_count":2,"merges_count":1,"rpm_60s":2,"markout_1s_bps":0,"markout_5s_bps":0,"total_shares_bought_micro":40000000,"volume_in_micro":19500000,"total_merge_gain_micro":5000000,"positive_merge_gain_micro":5500000,"negative_merge_loss_micro":500000}}'
        ) | Set-Content -LiteralPath $fullPath -Encoding utf8
        $mFull = (Read-CaptureJsonlMetrics -OutJsonl $fullPath -Cap $fakeCap -CapIdx 0 -BaseSize 20 -MaxCombinedBidMicro 980000 -WinColW 12 -TblSep " | ").CapRun
        Assert-True ([Math]::Abs($mFull.QuantityNum - 40.0) -lt 1e-6) "summary telemetry supplies total_shares_bought_micro"
        Assert-True ([Math]::Abs($mFull.VolumeInNum - 19.5) -lt 1e-6) "summary telemetry supplies volume_in_micro"
        Assert-True ([Math]::Abs($mFull.MergePosNum - 5.5) -lt 1e-6 -and [Math]::Abs($mFull.MergeNegLossNum - 0.5) -lt 1e-6) "summary telemetry supplies merge gains and losses"

        $legacyPath = Join-Path $tmpMetricDir "legacy.jsonl"
        @(
            '{"event":"fill","payload":{"side":"BUY","filled_shares_micro":20000000,"price_micro":510000}}',
            '{"event":"fill","payload":{"side":"BUY","filled_shares_micro":10000000,"price_micro":450000}}',
            '{"event":"flatten","payload":{"side":"BUY","size_micro":10000000,"price_micro":10000}}',
            '{"event":"merge","payload":{"realized_gain_micro":1200000}}',
            '{"event":"merge","payload":{"realized_gain_micro":-300000}}',
            '{"event":"window_end","payload":{"slug":"w1","net_pnl_micro":900000}}',
            '{"event":"summary","payload":{"realized_pnl_micro":900000,"unrealized_pnl_micro":0,"net_pnl_micro":900000,"estimated_rebate_micro":0,"total_pairs_merged_micro":20000000,"fills_count":2,"flattens_executed":1,"merges_count":2,"rpm_60s":1,"markout_1s_bps":0,"markout_5s_bps":0,"settlement_pnl_micro":0}}'
        ) | Set-Content -LiteralPath $legacyPath -Encoding utf8
        $mLeg = (Read-CaptureJsonlMetrics -OutJsonl $legacyPath -Cap $fakeCap -CapIdx 0 -BaseSize 20 -MaxCombinedBidMicro 980000 -WinColW 12 -TblSep " | ").CapRun
        Assert-True ([Math]::Abs($mLeg.QuantityNum - 40.0) -lt 1e-6) "legacy scan sums BUY fill + BUY flatten shares (40sh)"
        Assert-True ([Math]::Abs($mLeg.VolumeInNum - 14.8) -lt 1e-6) 'legacy scan reconstructs exact BUY notional ($10.20 + $4.50 + $0.10 = $14.80)'
        Assert-True ([Math]::Abs($mLeg.MergePosNum - 1.2) -lt 1e-6 -and [Math]::Abs($mLeg.MergeNegLossNum - 0.3) -lt 1e-6) "legacy scan splits positive and negative merge events"

        $summaryOnlyPath = Join-Path $tmpMetricDir "summary_only.jsonl"
        @(
            '{"event":"summary","payload":{"realized_pnl_micro":2000000,"unrealized_pnl_micro":0,"net_pnl_micro":2000000,"estimated_rebate_micro":0,"total_pairs_merged_micro":10000000,"fills_count":5,"merges_count":2,"rpm_60s":1,"markout_1s_bps":0,"markout_5s_bps":0,"settlement_pnl_micro":0}}'
        ) | Set-Content -LiteralPath $summaryOnlyPath -Encoding utf8
        $mSummOnly = (Read-CaptureJsonlMetrics -OutJsonl $summaryOnlyPath -Cap $fakeCap -CapIdx 0 -BaseSize 20 -MaxCombinedBidMicro 980000 -WinColW 12 -TblSep " | ").CapRun
        Assert-True ([double]::IsNaN($mSummOnly.MergePosNum) -and [double]::IsNaN($mSummOnly.MergeNegLossNum)) "summary-only legacy JSONL with merges>0 does not mistake missing merge events for 0.0"
        Assert-True ($mSummOnly.VolumeInNum -gt 0.0) "summary-only legacy JSONL with fills>0 falls back to synthetic volume instead of 0.0"

        $incompleteWinPath = Join-Path $tmpMetricDir "incomplete_window.jsonl"
        @(
            '{"event":"window_end","payload":{"market_slug":"btc-updown-5m-1","complete":true,"net_pnl_micro":1000000,"estimated_rebate_micro":0}}',
            '{"event":"window_end","payload":{"market_slug":"btc-updown-5m-2","complete":false,"net_pnl_micro":5000000,"estimated_rebate_micro":0}}',
            '{"event":"summary","payload":{"realized_pnl_micro":1000000,"unrealized_pnl_micro":5000000,"net_pnl_micro":6000000,"estimated_rebate_micro":0,"total_pairs_merged_micro":0,"fills_count":1,"merges_count":0,"rpm_60s":1,"markout_1s_bps":0,"markout_5s_bps":0,"settlement_pnl_micro":0}}'
        ) | Set-Content -LiteralPath $incompleteWinPath -Encoding utf8
        $mInc = (Read-CaptureJsonlMetrics -OutJsonl $incompleteWinPath -Cap $fakeCap -CapIdx 0 -BaseSize 20 -MaxCombinedBidMicro 980000 -WinColW 12 -TblSep " | ").CapRun
        Assert-True ($mInc.WindowNets.Count -eq 1 -and [Math]::Abs($mInc.WindowNets[0] - 1.0) -lt 1e-6) "Read-CaptureJsonlMetrics excludes complete=false window_end events from WindowNets"

        # A window with a 0.01sh fill is not informative for win rate. Its net still joins
        # the equity series, so drawdown keeps the full window set.
        $dustWinPath = Join-Path $tmpMetricDir "dust_window.jsonl"
        @(
            '{"event":"fill","payload":{"market_slug":"btc-updown-5m-1","side":"BUY","filled_shares_micro":10000,"price_micro":650000}}',
            '{"event":"window_end","payload":{"market_slug":"btc-updown-5m-1","complete":true,"net_pnl_micro":-6500,"estimated_rebate_micro":3}}',
            '{"event":"fill","payload":{"market_slug":"btc-updown-5m-2","side":"BUY","filled_shares_micro":2500000,"price_micro":400000}}',
            '{"event":"window_end","payload":{"market_slug":"btc-updown-5m-2","complete":true,"net_pnl_micro":1000000,"estimated_rebate_micro":0}}',
            '{"event":"summary","payload":{"realized_pnl_micro":993500,"unrealized_pnl_micro":0,"net_pnl_micro":993500,"estimated_rebate_micro":3,"total_pairs_merged_micro":0,"fills_count":2,"merges_count":0,"rpm_60s":1,"markout_1s_bps":0,"markout_5s_bps":0,"settlement_pnl_micro":-6500}}'
        ) | Set-Content -LiteralPath $dustWinPath -Encoding utf8
        $mDust = (Read-CaptureJsonlMetrics -OutJsonl $dustWinPath -Cap $fakeCap -CapIdx 0 -BaseSize 20 -MaxCombinedBidMicro 980000 -WinColW 12 -TblSep " | ").CapRun
        Assert-True ($mDust.WindowNets.Count -eq 2) "dust window stays in the equity series for drawdown"
        Assert-True ($mDust.WinTotalNum -eq 1 -and $mDust.WinWonNum -eq 1) "win rate counts only the >=0.5sh window"
        Assert-True ([Math]::Abs($mDust.WinPctNum - 100.0) -lt 1e-9) "dust loss no longer drags win rate to 50%"
        Assert-True ([Math]::Abs($mDust.VolumeInNum - 1.0065) -lt 1e-6) "deployed still includes the dust notional"

        # A capture with no fills must not fall back to the legacy all-window
        # denominator. Zero qualifying windows means a dash, not 0%.
        $noTradePath = Join-Path $tmpMetricDir "no_trade.jsonl"
        @(
            '{"event":"window_end","payload":{"market_slug":"btc-updown-5m-1","complete":true,"net_pnl_micro":0,"estimated_rebate_micro":0}}',
            '{"event":"window_end","payload":{"market_slug":"btc-updown-5m-2","complete":true,"net_pnl_micro":0,"estimated_rebate_micro":0}}',
            '{"event":"summary","payload":{"realized_pnl_micro":0,"unrealized_pnl_micro":0,"net_pnl_micro":0,"estimated_rebate_micro":0,"total_pairs_merged_micro":0,"fills_count":0,"merges_count":0,"rpm_60s":0,"markout_1s_bps":0,"markout_5s_bps":0,"settlement_pnl_micro":0}}'
        ) | Set-Content -LiteralPath $noTradePath -Encoding utf8
        $mNoTrade = (Read-CaptureJsonlMetrics -OutJsonl $noTradePath -Cap $fakeCap -CapIdx 0 -BaseSize 20 -MaxCombinedBidMicro 980000 -WinColW 12 -TblSep " | ").CapRun
        Assert-True ($mNoTrade.WindowNets.Count -eq 2) "zero-trade windows stay in the equity series"
        Assert-True ($mNoTrade.WinTotalNum -eq 0) "zero-trade capture counts no qualifying windows"
        Assert-True ([double]::IsNaN($mNoTrade.WinPctNum)) "zero-trade capture reports a dash, not 0%"
    } finally {
        if (Test-Path -LiteralPath $tmpMetricDir) { Remove-Item -LiteralPath $tmpMetricDir -Recurse -Force -ErrorAction SilentlyContinue }
    }

    # --- Config banner timestamp & format ---------------------------------
    $sampleMap = @{
        "V Max" = "`$50"; "Base Size" = "20sh"; "Max Pair" = "`$0.98"; "Queue Decay" = "conservative"
        "Gamma" = "0.12"; "Variance" = "true"; "Min Ticks" = "1"; "Cross Loss" = "`$0.08"
        "Entry Prob" = "0.8"; "Entry Price" = "`$0.65"; "Threshold" = "`$0.015"; "Window Ms" = "1000"
        "Cooldown Ms" = "1000"; "Direction" = "true"; "Hedge Skew" = "1"; "Tier 1 Cap" = "true"
        "T1 Trigger" = "off"; "Entry Delay" = "15s"; "Entry Cut" = "120s"
    }
    $script:UseAnsi = $false
    $plainBanner = Format-ConfigBannerLines -Index 4 -Total 18 -Curr $sampleMap -Prev $null -StartTimeText "19:05"
    Assert-True ($plainBanner[1].StartsWith("⚙️  [CONFIG #4 / 18] - [19:05] ---")) "plain config banner includes #idx/total and HH:MM timestamp"
    Assert-True ($plainBanner[1].Length -ge 100) "plain config banner pads dashes to full rule width"

    $script:UseAnsi = $true
    $ansiBanner = Format-ConfigBannerLines -Index 4 -Total 18 -Curr $sampleMap -Prev $null -StartTimeText "19:05"
    Assert-True ((Get-VisibleText $ansiBanner[1]).StartsWith("⚙️  [CONFIG #4 / 18] - [19:05] ---")) "ANSI config banner keeps visible header format"

    # --- Resume state detection (Complete vs Partial vs Pending) ----------
    $tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("sweep-resume-test-" + [Guid]::NewGuid().ToString("N"))
    try {
        $capA = Join-Path $tmpRoot "cap_a"
        $capB = Join-Path $tmpRoot "cap_b"
        New-Item -ItemType Directory -Force -Path $capA, $capB | Out-Null
        $fakeCaptures = @(
            [PSCustomObject]@{ Stem = "cap_a"; Name = "cap_a.jsonl"; Windows = 5 },
            [PSCustomObject]@{ Stem = "cap_b"; Name = "cap_b.jsonl"; Windows = 5 }
        )

        # Pending
        $stPending = Get-ConfigDiskStatus -SweepDir $tmpRoot -Captures $fakeCaptures -IsMultiCapture $true -Stem "cfg_pending"
        Assert-True ($stPending.Status -eq "Pending") "missing files classify as Pending"

        # Complete
        '{"event":"summary","payload":{"realized_pnl_micro":0}}' | Set-Content -LiteralPath (Join-Path $capA "cfg_done.jsonl") -Encoding utf8
        '{"event":"summary","payload":{"realized_pnl_micro":0}}' | Set-Content -LiteralPath (Join-Path $capB "cfg_done.jsonl") -Encoding utf8
        $stDone = Get-ConfigDiskStatus -SweepDir $tmpRoot -Captures $fakeCaptures -IsMultiCapture $true -Stem "cfg_done"
        Assert-True ($stDone.Status -eq "Complete" -and $stDone.ValidSummaryCount -eq 2) "readable summary events classify as Complete"

        # A summary the metrics reader cannot parse is not resumable as Complete.
        '{"event":"summary","payload":{}}' | Set-Content -LiteralPath (Join-Path $capA "cfg_empty.jsonl") -Encoding utf8
        '{"event":"summary","payload":{}}' | Set-Content -LiteralPath (Join-Path $capB "cfg_empty.jsonl") -Encoding utf8
        $stEmpty = Get-ConfigDiskStatus -SweepDir $tmpRoot -Captures $fakeCaptures -IsMultiCapture $true -Stem "cfg_empty"
        Assert-True ($stEmpty.Status -eq "Partial") "summary without readable fields classifies as Partial"

        # Partial (missing second capture)
        '{"event":"summary","payload":{}}' | Set-Content -LiteralPath (Join-Path $capA "cfg_part1.jsonl") -Encoding utf8
        $stPart1 = Get-ConfigDiskStatus -SweepDir $tmpRoot -Captures $fakeCaptures -IsMultiCapture $true -Stem "cfg_part1"
        Assert-True ($stPart1.Status -eq "Partial") "single capture file classifies as Partial"

        # Partial (missing summary line in second capture)
        '{"event":"summary","payload":{}}' | Set-Content -LiteralPath (Join-Path $capA "cfg_part2.jsonl") -Encoding utf8
        '{"event":"tick","payload":{}}' | Set-Content -LiteralPath (Join-Path $capB "cfg_part2.jsonl") -Encoding utf8
        $stPart2 = Get-ConfigDiskStatus -SweepDir $tmpRoot -Captures $fakeCaptures -IsMultiCapture $true -Stem "cfg_part2"
        Assert-True ($stPart2.Status -eq "Partial") "jsonl without final summary classifies as Partial"
    } finally {
        if (Test-Path -LiteralPath $tmpRoot) { Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue }
    }

    # --- Explicit -OutputDir safety (create new, refuse existing) ---------
    $tmpOutParent = Join-Path ([System.IO.Path]::GetTempPath()) ("sweep-outdir-test-" + [Guid]::NewGuid().ToString("N"))
    try {
        $newOutDir = Join-Path $tmpOutParent "fresh_9runs"
        $resolvedOut = Resolve-NewSweepOutputDir -OutputDir $newOutDir -OrigPwd $tmpOutParent
        Assert-True (Test-Path -LiteralPath $resolvedOut -PathType Container) "Resolve-NewSweepOutputDir creates brand-new unique directory"

        $threwOnExisting = $false
        try {
            $null = Resolve-NewSweepOutputDir -OutputDir $resolvedOut -OrigPwd $tmpOutParent
        } catch {
            $threwOnExisting = $true
        }
        Assert-True $threwOnExisting "Resolve-NewSweepOutputDir refuses to overwrite or reuse an existing directory"
    } finally {
        if (Test-Path -LiteralPath $tmpOutParent) { Remove-Item -LiteralPath $tmpOutParent -Recurse -Force -ErrorAction SilentlyContinue }
    }

    # --- Kelly bankroll helpers ------------------------------------------
    $bkOff = Resolve-BankrollSpec -Raw "off"
    Assert-True ($bkOff.Label -eq "off" -and $bkOff.Usd -eq 0) "Resolve-BankrollSpec parses off"
    Assert-True ((Format-BankrollDisplay -Spec $bkOff) -eq "off") "Format-BankrollDisplay formats off"

    $bkSmall = Resolve-BankrollSpec -Raw "small"
    Assert-True ($bkSmall.Label -eq "small" -and $bkSmall.Usd -eq 100) 'Resolve-BankrollSpec parses small=$100'
    Assert-True ((Format-BankrollDisplay -Spec $bkSmall) -eq 'small ($100)') 'Format-BankrollDisplay formats small ($100)'

    $bkMed = Resolve-BankrollSpec -Raw "medium"
    Assert-True ($bkMed.Label -eq "medium" -and $bkMed.Usd -eq 500) 'Resolve-BankrollSpec parses medium=$500'

    $bkLarge = Resolve-BankrollSpec -Raw "large"
    Assert-True ($bkLarge.Label -eq "large" -and $bkLarge.Usd -eq 1000) 'Resolve-BankrollSpec parses large=$1000'

    $bkCustom = Resolve-BankrollSpec -Raw "750"
    Assert-True ($bkCustom.Label -eq "750" -and $bkCustom.Usd -eq 750) "Resolve-BankrollSpec parses custom 750"
    Assert-True ((Format-BankrollDisplay -Spec $bkCustom) -eq '$750') 'Format-BankrollDisplay formats $750'

    $bkBadThrew = $false
    try { $null = Resolve-BankrollSpec -Raw "0" } catch { $bkBadThrew = $true }
    Assert-True $bkBadThrew "Resolve-BankrollSpec rejects 0"
    # --- Disjoint subsampling (Select-SampledCaptures) ------------------
    $fakePool = [System.Collections.Generic.List[object]]::new()
    for ($di = 0; $di -lt 3; $di++) {
        $dStr = "2026-12-0$($di + 1)"
        for ($wi = 1; $wi -le 10; $wi++) {
            $ts = 1796000000 + ($di * 100000) + ($wi * 300)
            $fakePool.Add([PSCustomObject]@{
                Name = "${dStr}_btc-updown-5m-${ts}_1w.jsonl"
                FullName = "C:\fake\${dStr}_btc-updown-5m-${ts}_1w.jsonl"
                LastWriteTimeUtc = [DateTime]::UnixEpoch.AddSeconds($ts)
            })
        }
    }
    $p1 = @(Select-SampledCaptures -Files $fakePool.ToArray() -SampleWindows 12 -Seed 42 -Mode "stratified" -Split "primary")
    $p2 = @(Select-SampledCaptures -Files $fakePool.ToArray() -SampleWindows 12 -Seed 42 -Mode "stratified" -Split "primary")
    Assert-True ($p1.Count -eq 12) "stratified primary split selects 12 of 30 captures"
    Assert-True ((@($p1 | ForEach-Object { $_.Name }) -join ",") -eq (@($p2 | ForEach-Object { $_.Name }) -join ",")) "same seed produces identical primary sample"
    $pNames = @($p1 | ForEach-Object { $_.Name })
    $pSorted = @($pNames | Sort-Object)
    Assert-True (($pNames -join ",") -eq ($pSorted -join ",")) "sampled primary captures are re-sorted chronologically"

    $holdbackThrew = $false
    try {
        $null = Select-SampledCaptures -Files $fakePool.ToArray() -SampleWindows 12 -Seed 42 -Mode "stratified" -Split "holdback"
    } catch {
        $holdbackThrew = $_.Exception.Message.Contains("-InputList")
    }
    Assert-True $holdbackThrew "Select-SampledCaptures rejects holdback and points to -InputList"

    # Early-return shape consistency (no nested array wrapping)
    $earlyZero = Select-SampledCaptures -Files $fakePool.ToArray() -SampleWindows 0 -Seed 42 -Mode "stratified" -Split "primary"
    Assert-True ($earlyZero.Count -eq 30 -and ($earlyZero[0].Name -like "*.jsonl")) "Select-SampledCaptures early return yields flat capture array"

    # --- Resolve-InputListCaptures (-InputList) --------------------------
    $tmpListRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("input-list-test-" + [Guid]::NewGuid().ToString("N"))
    $tmpPristine = Join-Path $tmpListRoot "pristine"
    New-Item -ItemType Directory -Path $tmpPristine -Force | Out-Null
    try {
        $fB = Join-Path $tmpPristine "2026-11-29_btc-updown-5m-1795900200_1w.jsonl"
        $fA = Join-Path $tmpPristine "2026-11-28_btc-updown-5m-1795839900_1w.jsonl"
        "" | Set-Content -LiteralPath $fB -Encoding UTF8
        "" | Set-Content -LiteralPath $fA -Encoding UTF8

        $listSlug = Join-Path $tmpListRoot "slugs.txt"
        @(
            "# comment line",
            "",
            "2026-11-29 btc-updown-5m-1795900200 forward-campaign",
            "2026-11-28 btc-updown-5m-1795839900 forward-campaign"
        ) | Set-Content -LiteralPath $listSlug -Encoding UTF8
        $resolvedSlugs = @(Resolve-InputListCaptures -ListPath $listSlug -PristineDir $tmpPristine -OrigPwd $tmpListRoot -RepoRoot $tmpListRoot)
        Assert-True ($resolvedSlugs.Count -eq 2 -and [System.IO.Path]::GetFileName($resolvedSlugs[0]) -eq "2026-11-28_btc-updown-5m-1795839900_1w.jsonl") "Resolve-InputListCaptures parses date+slug+origin lines and sorts chronologically"

        $listPaths = Join-Path $tmpListRoot "paths.txt"
        @($fB, $fA) | Set-Content -LiteralPath $listPaths -Encoding UTF8
        $resolvedPaths = @(Resolve-InputListCaptures -ListPath $listPaths -PristineDir $tmpPristine -OrigPwd $tmpListRoot -RepoRoot $tmpListRoot)
        Assert-True ($resolvedPaths.Count -eq 2 -and [System.IO.Path]::GetFileName($resolvedPaths[0]) -eq "2026-11-28_btc-updown-5m-1795839900_1w.jsonl") "Resolve-InputListCaptures parses direct file paths"

        $listMissing = Join-Path $tmpListRoot "missing.txt"
        @("2026-11-28 btc-updown-5m-9999999999 origin") | Set-Content -LiteralPath $listMissing -Encoding UTF8
        $missingThrew = $false
        try { $null = Resolve-InputListCaptures -ListPath $listMissing -PristineDir $tmpPristine -OrigPwd $tmpListRoot -RepoRoot $tmpListRoot } catch { $missingThrew = $true }
        Assert-True $missingThrew "Resolve-InputListCaptures fails closed on missing capture"

        $listDup = Join-Path $tmpListRoot "dup.txt"
        @("2026-11-28 btc-updown-5m-1795839900 a", "2026-11-28 btc-updown-5m-1795839900 b") | Set-Content -LiteralPath $listDup -Encoding UTF8
        $dupThrew = $false
        try { $null = Resolve-InputListCaptures -ListPath $listDup -PristineDir $tmpPristine -OrigPwd $tmpListRoot -RepoRoot $tmpListRoot } catch { $dupThrew = $true }
        Assert-True $dupThrew "Resolve-InputListCaptures fails closed on duplicate capture stem"

        # Relative list and relative capture paths must prefer $OrigPwd over $RepoRoot even when pwd == $RepoRoot
        $callerDir = Join-Path $tmpListRoot "caller"
        $repoDir = Join-Path $tmpListRoot "repo"
        $null = New-Item -ItemType Directory -Force -Path $callerDir, $repoDir
        $callerCap = Join-Path $callerDir "2026-12-01_btc-updown-5m-111_1w.jsonl"
        $repoCap = Join-Path $repoDir "2026-12-01_btc-updown-5m-111_1w.jsonl"
        Set-Content -LiteralPath $callerCap -Value "{}" -Encoding UTF8
        Set-Content -LiteralPath $repoCap -Value "{}" -Encoding UTF8
        $relCapName = "2026-12-01_btc-updown-5m-111_1w.jsonl"
        Set-Content -LiteralPath (Join-Path $callerDir "rel.txt") -Value $relCapName -Encoding UTF8
        Set-Content -LiteralPath (Join-Path $repoDir "rel.txt") -Value $relCapName -Encoding UTF8
        Push-Location $repoDir
        try {
            $relResolved = @(Resolve-InputListCaptures -ListPath "rel.txt" -PristineDir (Join-Path $tmpListRoot "missing_pristine") -OrigPwd $callerDir -RepoRoot $repoDir)
            Assert-True ($relResolved.Count -eq 1 -and $relResolved[0] -eq $callerCap) "Resolve-InputListCaptures resolves relative paths from OrigPwd before RepoRoot and works without PristineDir"
        } finally {
            Pop-Location
        }
    } finally {
        if (Test-Path -LiteralPath $tmpListRoot) { Remove-Item -LiteralPath $tmpListRoot -Recurse -Force -ErrorAction SilentlyContinue }
    }

    # Raw-value disambiguation in Update-SurvivalVerdicts
    $rawRows = @(
        [PSCustomObject]@{ ToxicSpr = '$0.02'; ToxicSprRaw = "20000"; NetPnLNum = 10.0; ISNum = 6.0; OOSNum = 4.0; RetainNum = 70.0; MaxDDNum = 5.0; DragNum = 10.0; TailDragNum = 5.0; WindowsNum = 100; MIN_WIN_N="";IS_NET_0_USD="";OOS_NET_0_USD="";CHRON_RET_PCT="";MAX_DD_PCT="";NBR_PCT="";Verdict="";NbrNum=[double]::NaN },
        [PSCustomObject]@{ ToxicSpr = '$0.02'; ToxicSprRaw = "24000"; NetPnLNum = 12.0; ISNum = 7.0; OOSNum = 5.0; RetainNum = 75.0; MaxDDNum = 4.0; DragNum = 9.0;  TailDragNum = 4.0; WindowsNum = 100; MIN_WIN_N="";IS_NET_0_USD="";OOS_NET_0_USD="";CHRON_RET_PCT="";MAX_DD_PCT="";NBR_PCT="";Verdict="";NbrNum=[double]::NaN }
    )
    Update-SurvivalVerdicts -Sorted $rawRows -DeferOrderGates $false
    Assert-True ($rawRows[0].NbrNum -eq 100.0 -and $rawRows[1].NbrNum -eq 100.0) "Update-SurvivalVerdicts uses *Raw properties when display strings collide"

    # -SampleWindows requires -AllCaptures, and -SampleSplit holdback is rejected
    Assert-True ($scriptText -match '\$SampleWindows -gt 0 -and -not \$AllCaptures') "sweep-params rejects -SampleWindows without -AllCaptures"
    Assert-True ($scriptText -match '\$SampleSplit -eq "holdback"' -and $scriptText -match '-InputList') "sweep-params rejects -SampleSplit holdback and supports -InputList"
    Assert-True ($scriptText -match '\$effectiveDeferOrderGates = \$DeferOrderGates\.IsPresent -or \$samplingApplied') "order-gate deferral is gated on actual sampling"
    $pDates = @($pNames | ForEach-Object { $_.Substring(0, 10) } | Select-Object -Unique)
    Assert-True ($pDates.Count -eq 3) "stratified sampling covers all 3 UTC dates proportionally"

    # --- Deferred order gates (Evaluate-SurvivalGateRow -DeferOrderGates) -
    $defEval = Evaluate-SurvivalGateRow -ISVal ([double]::NaN) -OOSVal ([double]::NaN) -RetainVal ([double]::NaN) -MaxDDVal ([double]::NaN) -NbrVal 80.0 -TotalWindows 300 -DeferOrderGates $true -DeferredVerdict "SCREENING"
    Assert-True ($defEval.IS_NET_0_USD -eq "DEFERRED" -and $defEval.OOS_NET_0_USD -eq "DEFERRED" -and $defEval.CHRON_RET_PCT -eq "DEFERRED" -and $defEval.MAX_DD_PCT -eq "DEFERRED") "deferred mode marks the four order gates as DEFERRED"
    Assert-True ($defEval.NBR_PCT -eq "PASS" -and $defEval.MIN_WIN_N -eq "FAIL" -and $defEval.Verdict -eq "SCREENING") "deferred mode preserves the measured MIN_WIN_N/NBR_PCT cells and sets Verdict=SCREENING"

    # --- Build-SweepCliArgs (fresh-slate behavior emission) ---------------
    $baseSpec = [PSCustomObject]@{
        GammaStr = "0.12"; VarStr = "true"; MinTicks = 1; LLThresh = "0.015"; LLWin = 1000; LLCd = 1000; LLDir = "true"
        HedgeSkewStr = "1"; CapT1 = "true"; T1Trig = "off"; EntryDelay = 15; EntryCutoff = "120"
        CrossLoss = "80000"; EntryProb = "0.8"; EntryPrice = "0.65"; FeeFloor = "false"; HystStr = "0.25"
        ToxicSpr = "off"; ToxicUsd = "off"; ToxicWin = "5000"; AdmitCxl = "false"; ToxicTol = "0"
        Leg1Cap = "off"; Leg2Edge = "off"; Leg2Mode = "on-crosses-book"; Leg2Tau = "off"
    }
    $argsOff = @(Build-SweepCliArgs -Spec $baseSpec -CapturePath "in.jsonl" -OutJsonl "out.jsonl" -VMax 50 -BaseSize 20 -QueueDecay "conservative" -MaxCombinedBidMicro 980000)
    Assert-True (-not ($argsOff -contains "--exp-entry-toxic-spread-micro") -and -not ($argsOff -contains "--exp-leg2-profit-cross-min-edge-micro")) "off behaviors emit no --exp-* flags"
    Assert-True (-not ($argsOff -contains "--latency-ms")) "default latency adds no --latency-ms flag"

    $latencyArgs = @(Build-SweepCliArgs -Spec $baseSpec -CapturePath "in.jsonl" -OutJsonl "out.jsonl" -VMax 50 -BaseSize 20 -QueueDecay "conservative" -MaxCombinedBidMicro 980000 -LatencyMs 100)
    Assert-True (($latencyArgs -contains "--latency-ms") -and ($latencyArgs -contains "100")) "-LatencyMs 100 emits --latency-ms 100"

    $activeSpec = $baseSpec.PSObject.Copy()
    $activeSpec.ToxicSpr = "30000"
    $activeSpec.AdmitCxl = "true"
    $argsOn = @(Build-SweepCliArgs -Spec $activeSpec -CapturePath "in.jsonl" -OutJsonl "out.jsonl" -VMax 50 -BaseSize 20 -QueueDecay "conservative" -MaxCombinedBidMicro 980000)
    $argLine = $argsOn -join " "
    Assert-True ($argLine.Contains("--exp-entry-toxic-spread-micro 30000") -and $argLine.Contains("--exp-entry-toxic-mode admit-cancel")) "active admit-cancel emits toxic spread and mode flags"

    # --- Sweep coverage ledger (Update-SweepLedger) ---------------------
    $tmpLedgerDir = Join-Path ([System.IO.Path]::GetTempPath()) ("sweep-ledger-test-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmpLedgerDir -Force | Out-Null
    try {
        $ledgerFile = Join-Path $tmpLedgerDir "sweep-ledger.json"
        $catAxes = @("gamma", "max_entry_prices", "admit_cancel_orders")
        $defMap = @{ "gamma" = "0.12"; "max_entry_prices" = "0.65"; "admit_cancel_orders" = "false" }

        $rec1 = [PSCustomObject]@{
            run_id = "run_01"
            completed_utc = "2026-12-07T01:00:00Z"
            swept_axes = @{ "max_entry_prices" = @("0.60", "0.65") }
            fixed_axes = @{ "gamma" = @("0.12"); "admit_cancel_orders" = @("false") }
        }
        $l1 = Update-SweepLedger -LedgerPath $ledgerFile -RunRecord $rec1 -CatalogAxes $catAxes -AxisDefaults $defMap
        Assert-True ($l1.coverage.tested_count -eq 1 -and $l1.coverage.untested_count -eq 2) "run 1 marks only varied axis as tested (1/3)"
        Assert-True ((@($l1.coverage.tested_axes) -contains "max_entry_prices") -and (@($l1.coverage.untested_axes) -contains "admit_cancel_orders")) "default fixed admit_cancel_orders stays untested"

        $rec2 = [PSCustomObject]@{
            run_id = "run_02"
            completed_utc = "2026-12-07T02:00:00Z"
            swept_axes = @{ "admit_cancel_orders" = @("true") }
            fixed_axes = @{ "gamma" = @("0.12"); "max_entry_prices" = @("0.65") }
        }
        $l2 = Update-SweepLedger -LedgerPath $ledgerFile -RunRecord $rec2 -CatalogAxes $catAxes -AxisDefaults $defMap
        Assert-True ($l2.coverage.tested_count -eq 2 -and (@($l2.coverage.tested_axes) -contains "admit_cancel_orders")) "non-default single value marks admit_cancel_orders tested (2/3)"

        # Idempotent upsert on same run_id
        $l3 = Update-SweepLedger -LedgerPath $ledgerFile -RunRecord $rec2 -CatalogAxes $catAxes -AxisDefaults $defMap
        $diskLedger = Get-Content -LiteralPath $ledgerFile -Raw | ConvertFrom-Json
        Assert-True (@($diskLedger.runs).Count -eq 2 -and $l3.coverage.tested_count -eq 2) "re-logging same run_id updates in place without duplicating"
    } finally {
        if (Test-Path -LiteralPath $tmpLedgerDir) { Remove-Item -LiteralPath $tmpLedgerDir -Recurse -Force -ErrorAction SilentlyContinue }
    }
    # --- Kelly x #190 integration (Build-SweepCliArgs & Update-SurvivalVerdicts) ---
    $kellySpecOn = [PSCustomObject]@{
        GammaStr = "0.12"; VarStr = "true"; MinTicks = 1; LLThresh = "0.015"; LLWin = 1000; LLCd = 1000; LLDir = "true";
        HedgeSkewStr = "1"; CapT1 = "true"; T1Trig = "off"; EntryDelay = 15; EntryCutoff = "120";
        CrossLoss = "80000"; EntryProb = "0.80"; EntryPrice = "0.65";
        Bankroll = "small"; KellyFracStr = "0.25"
    }
    $kellyArgsOn = Build-SweepCliArgs -Spec $kellySpecOn -CapturePath "cap.jsonl" -OutJsonl "out.jsonl" -VMax 50 -BaseSize 20 -QueueDecay "conservative" -MaxCombinedBidMicro 980000 -KellyHardCap 300 -KellySliceAlpha 0.20 -KellyStatePath "kstate.json"
    Assert-True (($kellyArgsOn -contains "--bankroll") -and ($kellyArgsOn -contains "small") -and ($kellyArgsOn -contains "--kelly-state") -and ($kellyArgsOn -contains "kstate.json")) "Build-SweepCliArgs emits Kelly flags when Bankroll != off"

    $kellySpecOff = [PSCustomObject]@{
        GammaStr = "0.12"; VarStr = "true"; MinTicks = 1; LLThresh = "0.015"; LLWin = 1000; LLCd = 1000; LLDir = "true";
        HedgeSkewStr = "1"; CapT1 = "true"; T1Trig = "off"; EntryDelay = 15; EntryCutoff = "120";
        CrossLoss = "80000"; EntryProb = "0.80"; EntryPrice = "0.65";
        Bankroll = "off"; KellyFracStr = "off"
    }
    $kellyArgsOff = Build-SweepCliArgs -Spec $kellySpecOff -CapturePath "cap.jsonl" -OutJsonl "out.jsonl" -VMax 50 -BaseSize 20 -QueueDecay "conservative" -MaxCombinedBidMicro 980000
    Assert-True (-not ($kellyArgsOff -contains "--bankroll")) "Build-SweepCliArgs omits Kelly flags when Bankroll=off"

    $kellyRows = @(
        [PSCustomObject]@{ Bankroll = 'small ($100)'; BankrollRaw = "100"; KellyFrac = "0.25"; KellyFracRaw = "0.25"; NetPnLNum = 10.0; ISNum = 6.0; OOSNum = 4.0; RetainNum = 70.0; MaxDDNum = 5.0; DragNum = 10.0; TailDragNum = 5.0; WindowsNum = 100; MIN_WIN_N="";IS_NET_0_USD="";OOS_NET_0_USD="";CHRON_RET_PCT="";MAX_DD_PCT="";NBR_PCT="";Verdict="";NbrNum=[double]::NaN },
        [PSCustomObject]@{ Bankroll = 'medium ($500)'; BankrollRaw = "500"; KellyFrac = "0.25"; KellyFracRaw = "0.25"; NetPnLNum = 20.0; ISNum = 12.0; OOSNum = 8.0; RetainNum = 75.0; MaxDDNum = 4.0; DragNum = 9.0;  TailDragNum = 4.0; WindowsNum = 100; MIN_WIN_N="";IS_NET_0_USD="";OOS_NET_0_USD="";CHRON_RET_PCT="";MAX_DD_PCT="";NBR_PCT="";Verdict="";NbrNum=[double]::NaN }
    )
    Update-SurvivalVerdicts -Sorted $kellyRows -DeferOrderGates $true -DeferredVerdict "SCREENING"
    Assert-True ($kellyRows[0].NbrNum -eq 100.0 -and $kellyRows[0].Verdict -eq "SCREENING") "Update-SurvivalVerdicts recognizes Kelly Bankroll/KellyFrac neighbors with deferred gates"
    Assert-True ($scriptText -match 'kelly_hard_cap.*-ne' -and $scriptText -match 'kelly_slice_alpha') "-ResumeDir validates Kelly hard cap and slice alpha against manifest"
    Assert-True ($scriptText -match 'latency_ms\s*=\s*\[int\]\$latencyMsVal') "sweep manifest records the wire latency"
    Assert-True ($scriptText -match 'priorManifest\.latency_ms -ne') "-ResumeDir validates wire latency against manifest"
    # --- Canonical gate IDs in the printed summary and console legend ----
    Assert-True ($scriptText.Contains('MIN_WIN_N>=') -and $scriptText.Contains('IS_NET_0_USD>') -and $scriptText.Contains('OOS_NET_0_USD>')) "summary legend prints the canonical unit-explicit gate IDs"
    Assert-True ($scriptText.Contains('CHRON_RET_PCT>=50%') -and $scriptText.Contains('MAX_DD_PCT<=25%') -and $scriptText.Contains('NBR_PCT>=60%')) "every gate threshold is printed against its canonical ID"
    Assert-True ($scriptText.Contains('Drag/Tail = statistic only')) "summary legend states Drag/Tail never blocks"
    Assert-True (-not $scriptText.Contains('G5 Drag<=')) "no Drag/Tail gate cap remains in the printed legend"
    Assert-True ($scriptText.Contains('UNDERPOWERED(MIN_WIN_N)')) "underpowered verdict names MIN_WIN_N"
    # --- Syntax check of sweep-params.ps1 --------------------------------
    $parseErrs = $null
    $parseTokens = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot "sweep-params.ps1"), [ref]$parseTokens, [ref]$parseErrs)
    Assert-True ($parseErrs.Count -eq 0) "sweep-params.ps1 parses with zero syntax errors"
}
finally {
    if ($null -eq $previousNoColor) {
        Remove-Item Env:NO_COLOR -ErrorAction SilentlyContinue
    } else {
        $env:NO_COLOR = $previousNoColor
    }
}

if ($script:Failures -gt 0) {
    Write-Host "$($script:Failures) test(s) failed." -ForegroundColor Red
    exit 1
}
Write-Host "All sweep-style tests passed."
