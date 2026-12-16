# Settlement Fallback & Official CLOB Ground-Truth Audit (903 Consumed Windows)

## Scope & Governance
- **Input pool:** `tournament/stage-3/inputs/pristine-903w.txt` (`903` windows across `11` UTC dates: `2026-11-28`..`2026-12-08`)
- **Virgin & Holdout isolation:** `0` virgin Stage 6 windows touched; `0` sealed Holdout files accessed.
- **Replay binary & mode:** `target/i152-audit/release/poly-as.exe` (`lifecycle --source replay --queue-decay conservative`, `DEFAULTS.json` parameters)
- **Official ground truth:** Polymarket CLOB API (`GET /markets/{condition_id}`, `tokens[].winner`, `api_verified=903/903`)

## Resolution Source Breakdown

| `resolution_source` | Windows | Share | CLOB Verified | Matches | Mismatches | Mismatch Rate | Mismatches w/ Residual | Flip PnL Impact (`$`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `explicit` | 0 | 0.00% | 0 | 0 | 0 | 0.00% | 0 | `$+0.0000` |
| `clob_consensus` | 882 | 97.67% | 882 | 882 | 0 | 0.00% | 0 | `$+0.0000` |
| `spot_vs_strike` | 21 | 2.33% | 21 | 18 | 3 | 14.29% | 0 | `$+0.0000` |
| `book_tiebreak` | 0 | 0.00% | 0 | 0 | 0 | 0.00% | 0 | `$+0.0000` |

## Overall Ground-Truth Verdict
- **Official CLOB matches:** `900 / 903`
- **Official CLOB mismatches:** `3 / 903`
- **Cumulative flip PnL impact (`official - simulated`):** `$+0.0000` (`0` micro-USDC)

## Mismatched Windows

| Date | Slug | `resolution_source` | Sim | Official | Residual UP (`sh`) | Residual DN (`sh`) | Sim Settle (`$`) | Flip Delta (`$`) |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| `2026-11-29` | `btc-updown-5m-1795979700` | `spot_vs_strike` | `Down` | `Up` | 0.00 | 0.00 | `$+0.0000` | `$+0.0000` |
| `2026-12-06` | `btc-updown-5m-1796529900` | `spot_vs_strike` | `Down` | `Up` | 0.00 | 0.00 | `$+0.0000` | `$+0.0000` |
| `2026-12-07` | `btc-updown-5m-1796614200` | `spot_vs_strike` | `Down` | `Up` | 0.00 | 0.00 | `$+0.0000` | `$+0.0000` |
