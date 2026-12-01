# Trade-through print test: was the level we filled at a level the tape visited?

Measured report. Contains no verdict, no gate result, and no threshold change.

**Status: Observed.** Every figure below is a count from a replay-free scan of recorded capture files. No strategy decision depends on this report.

## Question

The paper simulator can fill a resting order on a print that lands at or through its price. The open worry was that such a fill is too easy: the model gives us shares the market may never have offered us.

This test asks one narrow thing. For each trade-through fill, did the tape ever print at our exact price in the same window, and did that happen before the fill?

It does not measure the size of any bias. It measures whether the level existed in the recorded tape.

## Dataset

| Item | Value |
|---|---|
| Campaign | `fwd-20261128-cand_b_v1` |
| Captures scanned | `22` |
| Capture files in `raw/` | `26` |
| Paired windows | `315` — campaign sample. Read only when a fills file carries no run labels. |
| Window length | `300,000` ms |
| Inputs | `<campaign>/analysis/fills.json`, `<campaign>/raw/<capture>.jsonl` |
| Data read | `22.75` GiB |
| Wall time | `49`–`55` s across two full runs |

The campaign directory sits outside this repository, in the forward-testing worktree. Captures are read only and are not committed.

Every fill carries its run label (`candidate_run1` or `baseline_run1`), written by [../scripts/build_paired_dataset.py](../scripts/build_paired_dataset.py).

Older fills files carry no label. For those the script splits each capture block by block order: candidate fills first, baseline fills last, using `base_fills_count` from `windows_paired.json`. That is the same rule [forward_window_verdict.py](../scripts/forward_window_verdict.py) already uses for baseline notional. On the file measured here, the two blocks add up exactly to the row count: `950 + 828 = 1,778`.

**Snapshot.** The campaign is live. Its `analysis/fills.json` held `24` captures and `1,944` fills at `2026-12-01 08:12` UTC, after this run. Every figure below describes the `22`-capture snapshot listed here. Run the script without `--captures` to measure the current file.

## Method

For every fill:

0. Read its run label, or derive it from block order when labels are absent.
1. Find the print that shares the fill's sim clock (`fill_ts_ms`).
2. Classify it: at-price if a matching-side print sits at our price, trade-through if it sits strictly worse than our price.
3. For trade-through fills only, look up every print at our exact price, on the opposite side, in the same window. Compare their timestamps with the fill time.

The sim clock is reproduced exactly as the replay builds it. Anchor on the first envelope of the capture: `anchor_ts_ms + (mono_ns - anchor_mono_ns) / 1_000_000`. Joining on `ts_unix_ms` instead fails: the exchange clock and the record clock differ by roughly 27 ms.

Truth standard for a "print at our price": same outcome, opposite aggressor side, exact micro-USDC price.

## Results

### Fill classification (Observed)

| Class | Fills | Share |
|---|---:|---:|
| At-price | `542` | `30.48%` |
| Trade-through | `1,236` | `69.52%` |
| **Total** | **`1,778`** | **`100%`** |

### Print history around the trade-through fills (Observed)

| Measure | Fills | Share of `1,236` |
|---|---:|---:|
| Earlier print at our price in the same window | `726` | `58.74%` |
| Later print at our price in the same window | `643` | `52.02%` |
| No earlier print at our price | `510` | `41.26%` |
| Never printed at our price in the window | `250` | `20.23%` |

Print counts, not fill counts: `2,145` earlier prints, `1,914` later prints. Mean `1.74` earlier and `1.55` later per trade-through fill.

### By run (Observed)

| Measure | `baseline_run1` | `candidate_run1` |
|---|---:|---:|
| Fills | `950` | `828` |
| At-price | `290` | `252` |
| Trade-through | `660` | `576` |
| Earlier print at our price | `386` (`58.48%`) | `340` (`59.03%`) |
| No earlier print at our price | `274` (`41.52%`) | `236` (`40.97%`) |
| Never printed at our price in the window | `135` (`20.45%`) | `115` (`19.97%`) |
| Later print at our price | `345` (`52.27%`) | `298` (`51.74%`) |

Each column sums to its arm's fill count, and the two arms sum to every total above. The arms behave the same. The widest gap is `0.55` points on the earlier-print rate, over `660` and `576` fills.

### Join health (Observed)

| Measure | Count |
|---|---:|
| Fills joined to a print on the sim clock | `1,778` |
| Fills joined only via exchange timestamp fallback | `0` |
| Fills with no matching print | `0` |
| Fills with two prices in one millisecond | `3` |

Every fill joined. The `3` ambiguous cases are same-millisecond prints with two distinct prices. They are counted once and their classification may be wrong.

### Per capture

| Capture | Fills | Trade-through |
|---|---:|---:|
| `01-12_01-04-08Z_1h53s_12w` | `140` | `106` |
| `01-12_02-22-32Z_1h2m28s_12w` | `59` | `41` |
| `28-11_04-22-10Z_1h17m51s_15w` | `70` | `38` |
| `28-11_05-51-20Z_1h18m40s_15w` | `28` | `19` |
| `28-11_07-23-00Z_1h17m1s_15w` | `30` | `16` |
| `28-11_08-51-59Z_1h18m2s_15w` | `37` | `17` |
| `28-11_13-37-48Z_1h17m13s_15w` | `20` | `14` |
| `28-11_15-25-43Z_1h19m18s_15w` | `73` | `45` |
| `28-11_17-02-09Z_1h17m52s_15w` | `46` | `16` |
| `28-11_20-28-36Z_1h16m25s_15w` | `24` | `8` |
| `29-11_12-21-34Z_1h18m27s_15w` | `53` | `30` |
| `29-11_14-20-42Z_1h19m19s_13w` | `92` | `67` |
| `29-11_16-53-25Z_1h16m36s_14w` | `66` | `57` |
| `29-11_18-39-05Z_1h15m56s_14w` | `59` | `33` |
| `29-11_22-44-20Z_1h15m41s_14w` | `222` | `173` |
| `30-11_00-07-28Z_1h17m33s_15w` | `105` | `78` |
| `30-11_01-31-42Z_1h18m19s_15w` | `162` | `133` |
| `30-11_02-57-13Z_1h17m48s_15w` | `124` | `92` |
| `30-11_17-11-52Z_1h18m9s_14w` | `135` | `91` |
| `30-11_19-26-48Z_1h18m13s_15w` | `123` | `78` |
| `30-11_22-18-33Z_1h16m28s_15w` | `47` | `37` |
| `30-11_23-51-27Z_1h3m34s_12w` | `63` | `47` |

Four files in `raw/` were not scanned. Two carry `.inprogress` or `.incomplete`. Two complete files, `01-12_03-32-58Z_1h2m3s_12w` and `01-12_04-38-38Z_1h1m23s_12w`, carry no fills in `fills.json` and were excluded during analysis. None of the four contributes a fill.

## Interpretation

**Interpretation, not measurement.** The per-arm split does not change the reading. Both arms fail the same way and pass the same way, so the merged totals above are a fair summary.

The trade-through branch fills us at our own price while the tape printed a worse one. A bid filled at `$0.45` on a print at `$0.44` pays more than the market traded. That branch is price-conservative, for a buyer and for a seller.

The `20.23%` with no print at our price anywhere is the clearest single number. Those fills rest entirely on a print that never visited our level. For a passive order that was already resting, a print through our price means our shares must have been hit first. So the fill follows from the mechanics, not from the tape coinciding with us.

The `58.74%` with an earlier print shows the level was real and traded. That supports the fill. It does not show we were double counted.

**What this test cannot show:**

- The size or sign of any bias. It counts prints, not shares.
- Whether the same print was used twice. One print can confirm a level and fill us. Only an inventory or depth reconstruction can rule that out.
- Anything about later depth. A resting order's queue only falls, and a trade-through zeroes it, so leftover depth cannot produce a second fill.

## Reproduction

```text
python scripts/measure_trade_through_gift.py --campaign-dir <campaign> --json <out.json>
```

Example campaign directory, forward-testing worktree:

```text
C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/forward-campaign-fwd-20261128-cand-b-v1/logs/forward-testing/fwd-20261128-cand_b_v1
```

Subset for a quick check:

```text
python scripts/measure_trade_through_gift.py --campaign-dir <campaign> --captures 30-11_01-31-42Z_1h18m19s_15w
```

Expect `fills=162`, `through=133` for that capture.

The script is read-only. It opens captures for reading, writes nothing unless `--json` is given, and touches no threshold. Its file name is historical: it was written to test a suspected fill gift, and the measurement does not support one.
