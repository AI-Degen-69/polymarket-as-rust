# SII Polymarket Dataset - BTC 5m Market Coverage

**Date:** 2026-12-24  
**Dataset:** `SII-WANGZJ/Polymarket_data`, tag `v2026-12-23`, file `2026-12-23/markets.parquet`  
**File size / SHA-256:** `860,091,387` bytes / `7806e2530744c0c6cb8f0adb5c5da39019aaae1ff4e88fb17dde54a13151549c` (matches the Hugging Face LFS object ID)  
**Mode:** read-only coverage audit in an isolated worktree (`chore/dataset-btc5m-coverage`). Only `markets.parquet` was downloaded. No trade tables were downloaded. No `outcome_prices` values were queried. The main checkout and `data/pristine/` were not modified.

## Scope and Method

- Downloaded `markets.parquet` only, from the pinned `v2026-12-23` tag.
- Filtered to slugs matching `btc-updown-5m-%`. Window start was parsed from the trailing Unix timestamp in the slug, then compared with `created_at`, `end_date`, and the dataset trade cutoff (`2026-12-23 00:00:00 UTC`).
- Checked market count, grid continuity, monthly coverage, field uniqueness, volume distribution, and whether the 24 current `data/pristine/` window slugs are present.
- Did not read `outcome_prices` or any result field. Checked `closed` only as an aggregate metadata count.

## Observed

- **BTC 5m rows:** `102,159` markets, `102,159` distinct slugs, IDs, and `event_id`s (`one event per market`). `event_slug` equals the market slug.
- **Window-start range:** `2025-12-18 04:25 UTC` through `2026-12-24 03:10 UTC` (`created_at` range `2025-12-17 20:43:49 UTC` through `2026-12-23 03:10:09 UTC`).
- **Fields:** `neg_risk = 0` and `archived = 0` for all rows. Slugs contain no duplicates and all start on a 5-minute boundary.
- **Grid gaps:** `4,675` expected 5-minute slots are absent across the full range. `4,608` of them are a 16-day gap from `2026-01-27` through `2026-02-11`. The rest are a partial first day (`10`), `2026-11-01` (`25`), and `32` scattered missing slots.
- **Recent coverage:** `2026-12-01` through `2026-12-22` has all `288` windows per day (`6,336` markets). `2026-12-09` through `2026-12-22` has `4,032` windows.
- **Trade-cutoff coverage:** `101,832` windows end before the `2026-12-23 00:00 UTC` trade cutoff. The last fully covered window starts `2026-12-22 23:55 UTC`. The remaining `327` windows start after the cutoff (all `288` on `2026-12-23` and `39` on `2026-12-24`); their metadata exists, but their trades are not in this release.
- **Current pristine windows:** all `24` slugs from `data/pristine/manifest.json` (`2026-12-23 20:30` through `22:30 UTC`, with one missing 5-minute slot at `21:30`) exist in `markets.parquet`. The snapshot was exported at `2026-12-23 05:48:47 UTC`, before those windows opened, so they show `closed = 0`, `active = 1`, `volume = 0` in metadata only. Their trades and outcomes are not in this release.
- **Volume:** medians in months with populated data range from about `$38k` to `$100k` per market (`$46k` median for `2026-12-01..22`). The `volume` field is `0` for every Dec 2025 and Jan 2026 market, and for `5,938` of `8,928` Mar 2026 markets. In Dec 2026, `97` of `6,336` markets show `volume = 0`. Treat this field as an export snapshot, not a clean activity filter for early periods.

## Data-Quality Caveats

- **`created_at` is not the window start.** Median `created_at` is `1,432.9` minutes (`~23 h 53 m`) before the window start, consistent with markets being created about one day ahead. Joining by `created_at` date shifts windows by one day. Use the slug timestamp (or `end_date - 5 min` when verified) for the window start.
- **`end_date` is wrong for some rows.** `611` rows (`0.6%`) have `end_date` more than `5 min` after the window start. For example, all `288` windows starting `2026-03-07` share `end_date = 2026-04-16 00:43:30 UTC`. Validate or ignore `end_date` for those rows.
- **Metadata is a snapshot.** `closed`, `active`, and `volume` reflect export time. The newest folder is required for later status.
- **Holdout boundary:** `outcome_prices` is present in this file. Do not query it for virgin or holdout windows.

## Interpretation

- The dataset fully covers BTC 5m market metadata for the current development dates (`2026-12-09..22`) and includes all `24` current pristine slugs.
- It cannot yet verify trades or outcomes for the `2026-12-23` pristine windows because this release's trade cutoff is `2026-12-23 00:00 UTC` and the metadata snapshot precedes those windows.
- Trade-table completeness is unverified until `trades.parquet` is queried on aligned development windows.

## Next Step

Run the sample-verification step on development windows (`2026-12-09..17` or another pre-registered development slice) by reading only the needed columns from `trades.parquet` or `quant.parquet`, and compare prices, timestamps, and fees with the local captures. Wait for the next release before using the `2026-12-23` pristine windows against this dataset.

## Reproduce

```powershell
uv run --with duckdb --with tzdata python docs/research/2026-12-24-sii-dataset-btc5m-coverage/check_coverage.py `
  --markets data/research/sii-polymarket-2026-12-23/markets.parquet `
  --manifest C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\data\pristine\manifest.json
```
