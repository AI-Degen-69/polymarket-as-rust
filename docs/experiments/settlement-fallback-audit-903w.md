# Settlement Fallback & Official CLOB Ground-Truth Audit (903 Consumed Windows)

## Scope & Governance
- **Input pool:** `tournament/stage-3/inputs/pristine-903w.txt` (`903` windows across `11` UTC dates: `2026-11-28`..`2026-12-08`)
- **Virgin & Holdout isolation:** `0` virgin Stage 6 windows touched; `0` sealed Holdout files accessed.
- **Replay binary & mode:** `target/i152-audit/release/poly-as.exe` (`lifecycle --source replay --queue-decay conservative`, DEFAULTS.json parameters (0 ENGINE_* overrides))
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

## Strategy Sensitivity Check (`65-b` Entry Flags on the `3` Mismatches)

Replayed the `3` mismatched windows with `--max-entry-prob 0.8 --exp-entry-toxic-spread-micro 20000 --latency-ms 20` (flat size):

| Slug | Fills | Residual UP (`sh`) | Residual DN (`sh`) | Sim Net (`$`) | Sim Settle (`$`) | Official Flip Delta (`$`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `btc-updown-5m-1795979700` | 3 | 3.75 | 0.00 | `$-0.8194` | `$-2.1750` | `$+3.7500` |
| `btc-updown-5m-1796529900` | 1 | 0.00 | 0.01 | `$+0.0064` | `$+0.0064` | `$-0.0100` |
| `btc-updown-5m-1796614200` | 1 | 0.00 | 0.01 | `$+0.0077` | `$+0.0077` | `$-0.0100` |

Net sensitivity across all `3` mismatches = **`+$3.7300` in favor of the strategy** (conservative replay bias: simulated PnL was slightly harsher than official Polymarket settlement, not inflated).

## Decision (Closing Issue #152)

Flagging `resolution_source` in `WindowEndEvent` is sufficient and permanent: `clob_consensus` (`97.67%`) matched `882 / 882` (`100.00%`), `book_tiebreak` fired `0 / 903`, and `spot_vs_strike` (`2.33%`) disagreed on only `3 / 903` (`0.33%`) with zero inflationary bias. No mandatory explicit-outcome override is needed before Stage 6, while `WindowEndEvent.resolution_source` now flags any future Stage 6 fallback for immediate CLOB API verification.
