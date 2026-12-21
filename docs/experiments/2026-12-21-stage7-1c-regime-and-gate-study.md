# Stage 7 Attempt 3 Abort, `1¢` Microstructure Shift, and Entry-Gate Mechanism Study (`2026-12-21`)

- **Date:** `2026-12-21`
- **Status:** Exploratory mechanism diagnostic (seen data; **not** out-of-sample confirmation)
- **Branch:** `docs/stage7-attempt3-and-1c-gate-research`
- **Candidate under review:** `46-b` (Cap `$100`, Kelly `c = 0.25`, `max_entry_prob = 0.70`, `QueueDecay = conservative`, `20 ms`, `--exp-entry-toxic-spread-micro 20000`, `admit`)
- **Binary pinned (local replays):** `target/release/poly-as.exe` SHA-256 `DCD56C6E35EB244AE30386C78F8E898A57C54BBFD7B4D38ECCCE5F86FB604A33`
- **Binary pinned (AWS Stage 7 Attempt 3 live & S1 replay):** `x86_64-unknown-linux-gnu` SHA-256 `ea3bb4d861f3a054d16de913cca9146f53b376da2863e7b70cb62ae5601c4b26` (commit `8414ca4`, `git_dirty: false`)
- **Data governance:** Uses seen Stage 6 data (`tournament/stage-6/inputs/pristine-virgin-oos.txt`, `321w`, `2026-12-09..2026-12-17`) and Stage 7 Attempt 3 Session 1 (`288w`, `2026-12-20..2026-12-21`). The `39` pristine windows from `2026-12-18` in `data/pristine/` were **not** touched or replayed.

---

## 1. Stage 7 Attempt 3 Abort Summary

Stage 7 Attempt 3 (`46-b` live-paper on AWS `eu-west-1` `c7i.large`, launched `2026-12-20T02:30:00Z`, scheduled end `2026-12-24T02:30:00Z`) was gracefully stopped and invalidated on `2026-12-21` after `425` complete windows (`1d 11h+` elapsed). It must **never** be pooled into `S7_POOLED_CONFIRM`.

### 1.1 Mechanical Gate Failure (`S7_LIVE_SESSION`: `breaker_trips == 0`, zero waiver)

`stage7-live` recorded **two Binance feed breaker trips**, both while quoting was `Idle` (zero direct PnL impact, but each increments `breaker_trips` in `crates/cli/src/lifecycle_cmd.rs:2563-2565`):

1. **Window `W28` (`2026-12-20T04:47:16Z`, `btc-updown-5m-1797741900`):** `BinanceFeedStale` (`>2s`), cleared in `<1s`.
2. **Window `W277` (`2026-12-21T01:30:00Z`, `btc-updown-5m-1797816600`):** `BinanceFeedDisconnected` (Binance 24h WebSocket lifecycle drop), cleared in `~1.1s` (`T-299s` → `T-297s`).

The matched Session 1 offline replay (`288w`) also logged `2` disconnects (`PolymarketFeedDisconnected` + `BinanceFeedDisconnected`, `17` breaker ticks) present in the raw stream.

### 1.2 Live vs. Matched Replay vs. Stage 6 Virgin OOS (`46-b`, `20 ms`)

All `6` manifest configuration hashes (`strategy_config_sha256`, `simulator_config_sha256`, `queue_model_version`, `latency_model`, `candidate_settings`, `kelly_start_state_sha256`) matched byte-for-byte between Stage 6 and Stage 7 Session 1 replay.

| Cohort | Windows | Net PnL | Net/w | Win% | PosMerge | NegMerge | Settle | Stranded (w / PnL) | Flattens | MaxDD | Gate Act/w | Suppr/w | MO1s / MO5s (bps) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: | ---: | :---: |
| Stage 6 Virgin OOS (`Dec 09–17`) | `321` | `+$79.36` | `+$0.2472` | `67.2%` | `+$133.45` | `$9.11` | `-$44.98` | `7` / `-$46.46` | `1/1` | `1.69%` | `203.0` | `68.1` | `-5.8` / `+160.1` |
| S7 Live (full to shutdown, `Dec 20–21`) | `425` | `-$11.66` | `-$0.0274` | `44.2%` | `+$168.01` | `$38.59` | `-$140.84` | `18` / `-$148.16` | `10/10` | `6.52%` | `1.82` | `0.58` | `-123.4` / `-42.2` |
| S7 Live (matched Session 1 slugs) | `288` | `+$25.92` | `+$0.0900` | `39.8%` | `+$138.44` | `$26.74` | `-$85.55` | `10` / `-$84.98` | — | — | — | — | `-100.0` / `-35.5` |
| S7 S1 Offline Replay (matched slugs) | `288` | `-$64.94` | `-$0.2255` | `38.1%` | `+$149.13` | `$71.94` | `-$141.89` | `14` / `-$140.40` | `10/10` | `10.89%` | `1.84` | `0.57` | `-148.8` / `-95.5` |

Key verified facts:
- **The simulator is not optimistic vs. live paper:** on the exact `288` Session 1 windows, Replay was `$90.86` harsher than Live (`-$64.94` vs. `+$25.92`, per-window correlation `0.631`), while live fill volume matched `91%` of replay (`220` vs. `242` fills). Divergence arose from `100 ms` tick / WebSocket arrival phase offset between the separate live and capture processes (`166` both flat, `63` both active `-$14.54`, `25` live-only `-$18.13`, `34` replay-only `-$58.20`).
- **Kelly exited warmup at `W315`** in live paper (`f_eff 0.50 → 0.2538`, `V_max $100 → ~$63`; peak `$1,048.16` at `W148`, trough `$979.79` at `W372`, MaxDD `$68.37` / `6.52%`).

---

## 2. Root Cause: Structural Market Microstructure Shift (`1¢` Deep Books)

Orderbook snapshots across Stage 6 (`data/pristine/` `BookSnapshot` samples) and Stage 7 (`capture.log`, `n = 9,622` integer-cent two-sided 10s snapshots out of `10,403` total two-sided snapshots; `781` were sub-cent `0.1¢` tick snapshots) show Polymarket `BTC 5m` books tightened to `1¢` and deepened `~4×`:

| Period | `1¢` Spread Share | `>=2¢` Spread Share | Median Best-Bid Size | `46-b` Day Net/w |
| :--- | :---: | :---: | :---: | ---: |
| `2026-12-10` (3 sampled S6 windows) | `68.8%–81.7%` | `15.8%–31.2%` | `501–745 sh` | `+$0.002` |
| `2026-12-13` (3 sampled S6 windows) | `58.9%–69.2%` | `30.8%–41.1%` | `152–537 sh` | `+$0.490` |
| `2026-12-15` (3 sampled S6 windows) | `88.2%–94.9%` | `5.1%–11.8%` | `265–1,454 sh` | `+$0.234` |
| `2026-12-17` (3 sampled S6 windows) | `90.2%–94.0%` | `3.5%–9.8%` | `1,150–3,289 sh` | `-$0.259` (`-$14.50` / `56w`) |
| `2026-12-20..21` (`capture.log`, `n=9,622` int-cent) | **`99.86%`** (`9,609`) | **`0.14%`** (`13`) | — | `-$0.226` (S1 Replay) |

Direct consequences on `46-b`:
- **Toxic entry gate collapsed `110×`:** `entry_gate_activations` (`spread >= $0.02 && trailing_5s_share_flow > 0`) dropped from `203.0/w` (`68.1/w` suppressions) in Stage 6 to `1.84/w` (`0.57/w` suppressions) in S7 S1 Replay and `1.82/w` in S7 Live. In `99.86%` `1¢` books, `46-b` behaves identically to `tox_off`.
- **Queue depth ahead surged `3.9×–4.4×`:** mean `volume_ahead_at_submit_micro` rose from `339.1 sh` (Stage 6) to `1,318.1 sh` (S7 S1 Replay) / `1,497.8 sh` (S7 Live). Empty-queue fills fell from `44.9%` (`109/243`) to `2.5%` (`6/242`) / `1.4%` (`5/352`).
- **Adverse selection worsened:** partial fills rose `64.2% → 83.5%` / `79.8%`, mean fill size fell `10.56 sh → 6.96 sh` / `6.71 sh`, and markout flipped from `+160.1 bps` (5s, Stage 6) to `-95.5 bps` (S7 S1 Replay) / `-42.2 bps` (S7 Live).

---

## 3. Local Archive Inventory & AWS Cost Cleanup

Before detaching and deleting the `800 GiB gp3` EBS volume (`vol-0d00ccd093c616c25`, `~$2.40/day`), all raw Stage 7 Attempt 3 files were hashed on AWS, compressed with `gzip -1`, downloaded to gitignored `data/raw/stage7-attempt3/`, and verified bit-for-bit (`SHA-256` + `gzip -t` + uncompressed Session 1 `SHA-256`):

| File (`data/raw/stage7-attempt3/`) | Compressed Bytes | Compressed `SHA-256` | Original Raw `SHA-256` |
| :--- | ---: | :--- | :--- |
| `20-12_02-28-24Z_24h1m37s_288w.jsonl.gz` | `4,278,356,334` | `15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668` | `7e71e0e9e0fdc89fb1e1b97ca594337dcba19fe2fcfd097efe9c4f6a665bf930` |
| `21-12_02-55-33Z_288w.inprogress.jsonl.gz` | `2,227,097,267` | `665a917d5db5a48221d493ef9a0961cff632223ebcacd9baed123e1fc2cd2391` | `34d9425a059f4fbb89351effb290532ff7f0689a06bd89bac264e8c7b4d9dec5` |
| `20-12_02-28-24Z_24h1m37s_288w.metadata.json` | `149,363` | `08697e309fefa99d0e664bdc0043ff8030c0c5760661990fcd263131be710957` | `08697e309fefa99d0e664bdc0043ff8030c0c5760661990fcd263131be710957` |

AWS verified state (`eu-west-1`, profile `poly-bot`):
- `/etc/fstab` backed up (`/etc/fstab.bak-pre-detach`), `LABEL=raw-stage7` entry commented out, `/data/raw-stage7` cleanly unmounted.
- EC2 `i-0e9222708730d87fc` (`c7i.large`): **`stopped`** (`$0/hr` compute).
- EBS `vol-0d00ccd093c616c25` (`800 GiB gp3`): **detached and deleted**; only the `16 GiB` root volume `vol-0b8234d8fc23b7068` remains.
- Temporary operator `/32` SSH rules revoked from `sg-09896bf1ab0394e31`; only the original `79.181.159.149/32` remains.

The temporary uncompressed Session 1 `.jsonl` was deleted after replays completed, keeping the archive compact at `~6.1 GB` (`352.55 GB` free on `C:`).

---

## 4. Controlled `1¢` Entry-Gate Mechanism Study

### 4.1 Design and Verification

All arms hold `46-b` parameters fixed (`--latency-ms 20 --queue-decay conservative --bankroll large --kelly-fraction 0.25 --kelly-hard-cap 100 --max-entry-prob 0.7 --exp-entry-toxic-flow-window-ms 5000`) and vary only the entry toxicity gate:

1. `ctrl_46b_spr2c`: `--exp-entry-toxic-spread-micro 20000`, `admit` (baseline control).
2. `tox_off`: no entry toxicity gate (ablation control).
3. `spr_1c`: `--exp-entry-toxic-spread-micro 10000` (`$0.01`), `admit`.
4. `usd_50`: `--exp-entry-toxic-usd-flow-micro 50000000` (`$50`), `admit`.
5. `usd_100`: `--exp-entry-toxic-usd-flow-micro 100000000` (`$100`), `admit`.
6. `usd_150`: `--exp-entry-toxic-usd-flow-micro 150000000` (`$150`), `admit`.
7. `hybrid_spr2c_usd100`: `--exp-entry-toxic-spread-micro 20000 --exp-entry-toxic-usd-flow-micro 100000000`, `admit` (logical OR).
8. `usd_50_ac` & `usd_100_ac`: `admit-cancel` follow-up on the top two qualifying arms (`dec15-17` and `s7-s1-288w`).

**Integrity checks (all arms × cohorts):**
- `windows_complete == expected` (`321/321`, `136/136`, `288/288`), `reconciliation_diff_micro == 0`, `flatten_failures == 0` across every single run.
- **Exact control parity:** `ctrl_46b_spr2c` reproduced Stage 6 `record.json` (`+$79.36` on `321w`, `$0.00` diff) and AWS Session 1 replay (`-$64.94` on `288w`, `$0.00` diff).
- Local logs reside outside git under `logs/experiments/2026-12-21_1c-gate-study/{s6-321w,dec15-17,s7-s1-288w}/`.

### 4.2 Stage 6 Full (`321w`, `Dec 09–17`) and Regime Split (`Dec 09–14` vs. `Dec 15–17`)

| Arm | S6 All `321w` Net | S6 Net/w | S6 Win% | S6 MaxDD | `Dec 09–14` (`185w`) Net | `Dec 15–17` (`136w`, carried & fresh*) Net | `Dec 15` (`57w`) | `Dec 16` (`23w`) | `Dec 17` (`56w`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ctrl_46b_spr2c` | `+$79.36` | `+$0.2472` | `67.2%` | `1.69%` | `+$61.72` | `+$17.64` | `+$13.32` | `+$18.83` | `-$14.50` |
| `tox_off` | `+$92.82` | `+$0.2892` | `62.3%` | `1.67%` | `+$75.18` | `+$17.64` | `+$13.32` | `+$18.83` | `-$14.50` |
| `spr_1c` (`$0.01`) | `-$36.23` | `-$0.1129` | `51.9%` | `8.28%` | `+$39.89` | `-$76.12` | `-$23.60` | `-$21.28` | `-$31.25` |
| `usd_50` | `+$47.36` | `+$0.1475` | `54.5%` | `1.68%` | `+$42.46` | `+$4.90` | `+$21.03` | `+$0.15` | `-$16.28` |
| `usd_100` | `+$82.87` | `+$0.2582` | `62.1%` | `1.63%` | `+$72.87` | `+$10.00` | `+$26.13` | `+$0.15` | `-$16.28` |
| `usd_150` | `+$56.26` | `+$0.1753` | `60.3%` | `2.60%` | `+$72.87` | `-$16.61` | `+$1.06` | `-$1.39` | `-$16.28` |
| `hybrid_spr2c_usd100` | `+$67.72` | `+$0.2110` | `63.3%` | `1.65%` | `+$57.72` | `+$10.00` | `+$26.13` | `+$0.15` | `-$16.28` |
| `usd_50_ac` (`admit-cancel`) | — | — | — | — | — | `-$22.52` | `-$6.40` | `+$0.16` | `-$16.28` |
| `usd_100_ac` (`admit-cancel`) | — | — | — | — | — | `-$21.03` | `-$4.90` | `+$0.15` | `-$16.28` |

*\*Because all `7` `admit` arms remained inside the `100`-active-window Kelly warmup (`f_eff = 0.50`, `V_max = $100`) throughout `321w` (`54–64` active windows), carried `Dec 15–17` and fresh-`$1000` `Dec 15–17` matched to the cent on every arm.*

### 4.3 Stage 7 Session 1 (`288w`, `Dec 20–21`, `99.86%` `1¢` Deep Book)

| Arm | Net PnL | Delta vs Ctrl | Net/w | Active | Win% | PosMerge | NegMerge | Settle | Stranded (w / PnL) | MaxDD | Fills | Act/w | Suppr/w | Cxl/w | MO1s / MO5s (bps) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `ctrl_46b_spr2c` | `-$64.94` | — | `-$0.2255` | `97` | `38.1%` | `+$149.13` | `$71.94` | `-$141.89` | `14` / `-$140.40` | `10.89%` | `242` | `1.8` | `0.6` | `0.0` | `-148.8` / `-95.5` |
| `tox_off` | `-$64.94` | `$0.00` | `-$0.2255` | `97` | `38.1%` | `+$149.13` | `$71.94` | `-$141.89` | `14` / `-$140.40` | `10.89%` | `242` | `0.0` | `0.0` | `0.0` | `-148.8` / `-95.5` |
| `spr_1c` (`$0.01`) | `-$23.69` | `+$41.25` | `-$0.0823` | `82` | `41.5%` | `+$151.76` | `$49.61` | `-$125.59` | `13` / `-$123.20` | `6.83%` | `217` | `2240.2` | `637.7` | `0.0` | `-152.1` / `-134.6` |
| `usd_50` | `-$25.00` | `+$39.94` | `-$0.0868` | `88` | `37.5%` | `+$142.81` | `$52.34` | `-$115.22` | `14` / `-$108.30` | `6.86%` | `224` | `1761.0` | `395.7` | `0.0` | `-135.7` / `-171.4` |
| **`usd_100`** | **`+$1.74`** | **`+$66.68`** | **`+$0.0060`** | `91` | `39.6%` | `+$166.28` | `$52.13` | `-$112.17` | `14` / `-$108.31` | `6.76%` | `233` | `1327.7` | `253.2` | `0.0` | `-118.5` / `-142.9` |
| `usd_150` | `-$53.11` | `+$11.83` | `-$0.1844` | `95` | `37.9%` | `+$165.64` | `$71.93` | `-$146.57` | `15` / `-$142.85` | `9.41%` | `244` | `1026.7` | `168.8` | `0.0` | `-145.9` / `-102.5` |
| `hybrid_spr2c_usd100` | `+$1.73` | `+$66.67` | `+$0.0060` | `92` | `39.1%` | `+$166.28` | `$52.13` | `-$112.19` | `14` / `-$108.31` | `6.76%` | `234` | `1328.6` | `253.0` | `0.0` | `-118.4` / `-144.0` |
| `usd_50_ac` | `-$33.91` | `+$31.03` | `-$0.1178` | `70` | `40.0%` | `+$100.06` | `$29.87` | `-$104.03` | `10` / `-$98.03` | `5.77%` | `174` | `1761.0` | `521.4` | `6.7` | `-101.7` / `-82.8` |
| `usd_100_ac` | `-$43.31` | `+$21.63` | `-$0.1504` | `82` | `37.8%` | `+$106.81` | `$46.19` | `-$103.76` | `11` / `-$99.68` | `7.35%` | `200` | `1327.7` | `323.9` | `4.4` | `-104.5` / `-84.0` |

### 4.4 Concentration & Mechanism Attribution (`usd_100` vs. `ctrl_46b_spr2c` on `S7 S1 288w`)

- **Window-level delta count:** `10` improved, `6` worsened, `272` unchanged out of `288` windows (`+$66.68` total).
- **Component delta:** `PosMerge +$17.16`, `NegMerge -$19.80` (less loss), `Settle +$29.71`, `Fees $0.00`.
- **High concentration:** **`ExTop1 = +$46.90`**, **`ExTop3 = +$8.36`**, **`ExTop5 = -$7.85`**. Four windows account for **`+$72.29`** (`108%` of the total swing):
  - `btc-updown-5m-1797753900`: `+$19.78` (`ctrl -$19.78` stranded `46.0sh` → `cand $0.00`)
  - `btc-updown-5m-1797741000`: `+$19.65` (`ctrl -$19.65` `taker_flatten` → `cand $0.00`)
  - `btc-updown-5m-1797788700`: `+$18.88` (`ctrl -$18.88` stranded `52.0sh` → `cand $0.00`)
  - `btc-updown-5m-1797756600`: `+$13.98` (`ctrl +$0.01` → `cand +$13.99`)
- **Top negative deltas:** `btc-updown-5m-1797789900` (`-$4.12`), `btc-updown-5m-1797787500` (`-$3.28`), `btc-updown-5m-1797818400` (`-$2.45`).

---

## 5. Conclusions, Limits, and Engineering Caveats

1. **`spr_1c` (`$0.01`) is `NO_GO`:** firing on any positive 5s share flow in `1¢` books (`>2,200` activations/w) starves healthy merges and collapses `Dec 15–17` (`-$76.12`) and `S6 321w` (`-$36.23`).
2. **`admit-cancel` is `NO_GO` in deep `1¢` queues:** canceling resting bids forfeits FIFO queue priority, slashing `PosMerge` and degrading `usd_100` by `-$31.03` on `Dec 15–17` and `-$45.05` on `S7 S1`.
3. **`usd_100` stops the bleed to breakeven, but does not restore a clear `1¢` trading edge:**
   - It is the only arm positive across `S6 321w` (`+$82.87`), `Dec 15–17` (`+$10.00`), and `S7 S1 288w` (`+$1.74`), cutting S7 S1 MaxDD from `10.89%` to `6.76%`.
   - However, `+$1.74` over `288w` is `+$0.0060/w` (breakeven, `41×` below Stage 6's `+$0.2472/w`), `ExTop5` of the delta turns negative (`-$7.85`), `14` stranded windows (`-$108.31`) remain, and `Dec 17` (`56w`) worsened slightly (`-$16.28` vs. `-$14.50`).
   - Core takeaway: **no entry-gate tweak alone overcomes `4×` deeper `1¢` queues where empty-queue maker fills drop to `1.4%–2.5%` and adverse markout exceeds `-118 bps`.**
4. **Engineering & governance caveats before any future USD-flow candidate:**
   - `--exp-entry-toxic-usd-flow-micro` is currently **replay-only** (`crates/cli/src/lifecycle_cmd.rs:748`). Running it in live-paper requires an explicit code change and test suite verification.
   - Prior `2026-12-05` USD-flow study closed `NO_GO` on `Dev-21` (`mep045`). Any reopening requires a fresh pre-registration, `Dev-21` / `903w` regression check, and fresh virgin OOS (`2026-12-18` `39w` remains untouched, plus new captures).
   - Before any future 4-day Stage 7 live-paper campaign, Binance 24h WebSocket planned reconnect (matching PR #334's Polymarket rollover pattern) must also be implemented so `breaker_trips == 0` is achievable over `96h`.
