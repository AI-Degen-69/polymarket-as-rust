# Raw Research Files — Manifest and Caveats

Snapshot time: `2026-12-21T21:48:55Z` (`1797889735`).

All files here support `../REPORT.md` and were generated or collected by the scripts in the parent directory.

| File | Source | Notes |
| --- | --- | --- |
| `windows_48.json` | Gamma `/events?slug=btc-updown-5m-<epoch>` | 48 resolved windows near the snapshot. |
| `trades/<label>.jsonl.gz` | Polymarket data API `/v2/trades?taker_only=false` | One compact JSON row per line, filtered to resolved windows in `windows_48.json`. |
| `trades/<label>_taker_only.jsonl.gz` | Same endpoint with `taker_only=true` | Empty gzip for all pure-maker accounts; non-empty for `mopeytern`. |
| `wallet_api_snapshots.json` | `/v2/user-stats` + `/v2/leaderboard` for day/week/month/all | Raw responses. Values drift over time; re-query only to check drift. |
| `wallet_4h_summary.json` | Derived by `collect_live_snapshot.py` | Aggregates, price histograms, size/time quantiles, per-window net positions. |
| `leaderboard_snapshots.json` | `/v2/leaderboard?limit=50` for day/week overall and crypto | Raw top-50 boards at snapshot time. |
| `stage7_control_288w_summary.json` | Derived from `ctrl_46b_spr2c.jsonl` by `extract_control_288w.py` | Summary event payload plus fill/merge buckets. |
| `pr_history.json` / `pr_history.md` | `gh pr list --state all --limit 500` | All PRs returned at snapshot (`343`). |
| `../collect_live_snapshot.py` | — | Re-runs the API snapshot for the fixed snapshot epoch. |
| `../extract_control_288w.py` | — | Re-runs control replay extraction from a local JSONL path argument. |

## Important caveats

- `trades/` contains fills only. Polymarket splits/mints/merges are not exposed there. Negative net positions prove trade-only PnL is invalid for those accounts.
- `wallet_4h_summary.json` includes `trade_only_pnl_to_resolution_usd` and `trade_only_pnl_valid` per wallet. Only treat that number as exact when `trade_only_pnl_valid == true` and no splits/merges occurred.
- The 9 wallets are an exploratory non-random sample. Do not treat cross-account statistics as market-wide population estimates.
- Leaderboard day/week/month PnL can include unrealized marks/combos. Extreme negative day/week values for `oZbjLKy` and `ed2KAFE` are unexplained by 5m trades and need review.
- The API might return slightly different data later. The report numbers are pinned to this snapshot.
