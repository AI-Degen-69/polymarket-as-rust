# Stage 5 results — read of `2026-12-14`

- **Status:** `CLOSED — FROZEN TO STAGE 6` — `15` of `15` blocks ran (`71`–`85`). `48` of `48` configuration rows scored (`43,344` window replays). **Operator approved freeze of `65-b` + `46-b` into [`../../stage-6/PLAN.md`](../../stage-6/PLAN.md) on `2026-12-15`.**
- **Plan:** [`PLAN.md`](../PLAN.md), locked `2026-12-14`.
- **Dashboard:** [`stage-5-dashboard.html`](../dashboard/stage-5-dashboard.html) (backed by [`record.json`](../dashboard/record.json)).
- **Pool:** [`../../stage-3/inputs/pristine-903w.txt`](../../stage-3/inputs/pristine-903w.txt), `903` rows across `11` UTC dates (`2026-11-28`..`2026-12-08`), `SHA-256` `8E75D610CC93...`, `0` virgin windows touched.
- **Virgin Stage 6 inventory (read-only audit `2026-12-14`):** `181 / 300` virgin pristine windows across `6` UTC dates (`1,084` total in `data/pristine/manifest.json`; `119` more needed before Stage 6 can run).
- **Binary:** `target/release/poly-as.exe`, `SHA-256` `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A`.

## 1. Input integrity and determinism

| Check | Result |
| :--- | :--- |
| Blocks completed | `15 / 15` (`71`–`75` Ireland `20 ms`, `76`–`80` London `5 ms`, `81`–`85` Stress `60 ms`) |
| Configurations scored | `48 / 48` (`13` unique Track B Kelly + `1` determinism duplicate `66-c == 65-b` + `2` Benchmarks × `3` arms) |
| Windows per configuration | `903 / 903` in all `48` rows (`0` incomplete, `0` missing) |
| Log sum vs. `summary.txt` Net `0%` | `48 / 48` PASS (max absolute difference `$0.0048`, threshold `<= $0.0050`) |
| 3-arm exact determinism (`65-b` vs. `66-c`) | `5 ms`: `+$285.88` vs `+$285.88` (`$0.0000`); `20 ms`: `+$278.53` vs `+$278.53` (`$0.0000`); `60 ms`: `+$191.83` vs `+$191.83` (`$0.0000`) |
| `DAY_CI95_LO_USD_W` estimator | `10,000`-draw UTC-day cluster bootstrap (`seed = 20261129`, matching `scripts/exp_window_verdict.py`) |

## 2. Full 4-point delay envelope (`5 / 20 / 40 / 60 ms`)

All `13` unique Track B Kelly configurations plus `2` Benchmark controls (anchored against verified Stage 4 `40 ms` runs). Sorted by positive `DAY_CI95_LO` count across the 4 delays, then mean `DAY_CI95_LO`.

| Candidate | Family | `5 ms` Net (`DD`, `DayCI95_Lo`) | `20 ms` Net (`DD`, `DayCI95_Lo`) | `40 ms` Anchor (`DD`, `DayCI95_Lo`) | `60 ms` Net (`DD`, `DayCI95_Lo`) | Min Net | Avg Net | `APPROVED` | `CI > 0` | Avg `DayCI95_Lo` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: |
| **`65-b` (`=66-c`)** | `Cap $300` | **`+$285.88`** (`9%`, **`+$0.0257`**) | **`+$278.53`** (`8%`, `-$0.0129`) | `+$363.67` (`16%`, **`+$0.0397`**) | `+$191.83` (`6%`, `-$0.0109`) | `+$191.83` | `+$279.98` | **`4/4`** | **`2/4`** | **`+$0.0104`** |
| `66-b` | `Cap $300` | `+$245.17` (`10%`, **`+$0.0126`**) | `+$166.50` (`8%`, `-$0.0486`) | `+$303.75` (`17%`, **`+$0.0245`**) | `+$107.03` (`8%`, `-$0.0414`) | `+$107.03` | `+$205.61` | `4/4` | `2/4` | `-$0.0132` |
| **`46-b` (`63-b`)** | `Cap $100` | `+$157.88` (`5%`, `-$0.0648`) | `+$190.01` (`6%`, `-$0.0267`) | `+$257.83` (`6%`, **`+$0.0651`**) | `+$95.40` (`5%`, `-$0.0320`) | `+$95.40` | `+$175.28` | **`4/4`** | `1/4` | `-$0.0146` |
| `66-d` | `Cap $300` | `+$258.91` (`11%`, `-$0.0223`) | `+$251.42` (`8%`, `-$0.0717`) | `+$387.74` (`16%`, `-$0.0707`) | **`+$365.27`** (`7%`, **`+$0.0388`**) | `+$251.42` | `+$315.83` | `4/4` | `1/4` | `-$0.0315` |
| `66-a` | `Cap $300` | `+$236.77` (`8%`, **`+$0.0554`**) | `+$117.57` (`8%`, `-$0.0666`) | `+$243.33` (`16%`, `-$0.0077`) | `+$47.94` (`10%`, `-$0.1167`) | `+$47.94` | `+$161.40` | `4/4` | `1/4` | `-$0.0339` |
| `63-d` | `Cap $100` | `+$152.78` (`7%`, `-$0.1048`) | `+$207.94` (`8%`, `-$0.0727`) | `+$215.23` (`9%`, `-$0.0482`) | `+$116.65` (`6%`, `-$0.0563`) | `+$116.65` | `+$173.15` | `4/4` | `0/4` | `-$0.0705` |
| `63-c` | `Cap $100` | `+$172.65` (`6%`, `-$0.0694`) | `+$221.14` (`8%`, `-$0.0700`) | `+$220.11` (`8%`, `-$0.0174`) | `+$79.73` (`8%`, `-$0.1259`) | `+$79.73` | `+$173.41` | `4/4` | `0/4` | `-$0.0707` |
| `65-c` | `Cap $300` | `+$189.06` (`9%`, `-$0.0696`) | `+$126.13` (`8%`, `-$0.1244`) | `+$238.46` (`7%`, `-$0.0064`) | `+$73.24` (`8%`, `-$0.1041`) | `+$73.24` | `+$156.72` | `4/4` | `0/4` | `-$0.0761` |
| `63-e` | `Cap $100` | `+$134.72` (`6%`, `-$0.1317`) | `+$184.21` (`8%`, `-$0.0959`) | `+$180.13` (`8%`, `-$0.0450`) | `+$82.49` (`5%`, `-$0.0563`) | `+$82.49` | `+$145.39` | `4/4` | `0/4` | `-$0.0822` |
| `63-a` (`=62-b`) | `Cap $100` | `+$95.63` (`6%`, `-$0.1490`) | `+$136.96` (`8%`, `-$0.1256`) | `+$201.60` (`7%`, `-$0.0407`) | `+$88.63` (`5%`, `-$0.0762`) | `+$88.63` | `+$130.70` | `4/4` | `0/4` | `-$0.0979` |
| `64-c` | `Cap $100` | `+$21.43` (`11%`, `-$0.1375`) | `+$53.44` (`8%`, `-$0.1319`) | `+$88.13` (`7%`, `-$0.0933`) | `+$53.72` (`7%`, `-$0.1058`) | `+$21.43` | `+$54.18` | `1/4` | `0/4` | `-$0.1171` |
| `65-a` | `Cap $300` | `+$169.46` (`7%`, `-$0.1145`) | `+$184.03` (`7%`, `-$0.1407`) | `+$200.55` (`7%`, `-$0.0789`) | `+$41.35` (`8%`, `-$0.1944`) | `+$41.35` | `+$148.85` | `3/4` | `0/4` | `-$0.1321` |
| `64-d` | `Cap $100` | `+$51.28` (`9%`, `-$0.1469`) | `+$51.49` (`10%`, `-$0.1797`) | `+$85.96` (`8%`, `-$0.1008`) | `+$51.60` (`10%`, `-$0.1306`) | `+$51.28` | `+$60.08` | `2/4` | `0/4` | `-$0.1395` |
| `44-c` (`DEFAULTS`) | `Bench` | `+$79.41` (`12%`, `-$0.0231`) | `+$83.99` (`13%`, `-$0.0346`) | `+$76.37` (`38%`, `-$0.0250`) | `+$89.44` (`13%`, `-$0.0001`) | `+$76.37` | `+$82.30` | `2/4` | `0/4` | `-$0.0207` |
| `44-a` (`Flat EP=0.7`) | `Bench` | `+$79.30` (`12%`, `-$0.0267`) | `+$95.55` (`15%`, `-$0.0409`) | `+$95.54` (`66%`, `-$0.0345`) | `+$61.38` (`15%`, `-$0.0576`) | `+$61.38` | `+$82.94` | `3/4` | `0/4` | `-$0.0399` |

## 3. Pre-registered gate readout (`0/13` strict pass at `20 ms`)

- **Strict pre-registered gate result:** `0 / 13` unique Kelly candidates clear all 9 blocking gates simultaneously because **`0 / 13` reach `DAY_CI95_LO_USD_W > $0/w` at `20 ms`**.
- **Envelope survival (`Net > $0` AND `MaxDD <= 25%` across `5 / 20 / 40 / 60 ms`):** `13 / 13` unique Kelly candidates pass (`100%`), whereas both flat Benchmarks fail `MaxDD <= 25%` at `40 ms` (`38%`, `66%`) and `DEFAULTS.json` fails `CHRON_RET_PCT = 19%` at `60 ms`.
- **Why `65-b` barely missed `20 ms DAY_CI95_LO > $0` (`-$0.0129/w`):** With only `11` UTC dates in `pristine-903w.txt`, cluster bootstrap lower bounds have large discrete step sensitivity. At `20 ms`, `65-b` earned `+$278.53` (`8/11` winning UTC days, `MaxDD 8%`), but two `-$36` loss days (`2026-11-30: -$36.0`, `2026-12-08: -$37.4`) pulled the 2.5th percentile `-$0.0129/w` (`-$11.65` total over `903w`) across zero. At `5 ms` (`+$0.0257/w`) and `40 ms` (`+$0.0397/w`), `65-b` clears `DAY_CI95_LO > $0`, making it the **only candidate with a positive 4-delay average `DAY_CI95_LO` (`+$0.0104/w`)**.

## 4. Key quantitative findings

1. **Toxic-flow guard (`$0.02`) is proven essential under latency stress:** `65-a` (`Cap $300`, `Tox off`) collapses from `+$200.55` at `40 ms` to `+$41.35` (`NEEDS-OOS`, `5/11` green days, `CI -$0.1944`) at `60 ms`. The identical config with `Tox = $0.02` (`65-b`) holds `+$191.83` (`APPROVED`, `6%` MaxDD, `8/11` green days, `CI -$0.0109`) at `60 ms`.
2. **Stage 5 cleanly eliminated fragile scalers:** `64-c` (`kf 0.30`) failed `NEEDS-OOS` at `5 ms`/`20 ms` and `FAIL(CHRON_RET_PCT -39%)` at `60 ms`. `64-d` (`kf 0.35`) failed `NEEDS-OOS` at `5 ms`/`20 ms`. `65-a` (`Tox off`) failed `NEEDS-OOS` at `60 ms`.
3. **Beware `66-d`'s single-day concentration:** Although `66-d` (`alpha 0.25`) posts the highest raw Avg Net (`+$315.83`) and jumps to `+$365.27` (`+$0.0388 CI`) at `60 ms`, over `60%` of its `20 ms` profit (`+$155.3` of `+$251.42`, `6/11` green days) and `5 ms` profit (`+$157.2` of `+$258.91`) comes from a single UTC date (`2026-12-07`), pulling its `20 ms` and `40 ms` `DAY_CI95_LO` down to `-$0.0717/w` and `-$0.0707/w`. `65-b` (`alpha 0.20`) is far more balanced.
4. **Non-monotonic `40 ms` peak (hypothesis, not proven):** Almost every candidate earns highest raw Net at `40 ms`, while `Cap $300` `MaxDD` drops in half away from `40 ms` (`16%–17%` → `6%–11%`). Two plausible mechanisms: (a) parameter selection at `40 ms` in Stages 1–4 induces regression to the mean at other delays, and (b) queue-timing / adverse-selection changes alter fill timing on `2026-11-30` and `2026-12-08`. Stage 6 virgin OOS is required to separate real edge from `903w` selection effect.
5. **Clear benchmark alpha:** `65-b` beats the best flat Benchmark at every delay (`3.6×` at `5 ms`, `2.9×` at `20 ms`, `3.8×` at `40 ms`, `2.1×` at `60 ms`) with lower drawdown everywhere.

## 5. Operator freeze decision (`2026-12-15` — CLOSED)

Following the microstructure and statistical-power audit (confirming monotonic 1s/5s markout decay from `5 ms → 20 ms → 60 ms`, `40 ms` Winner's Curse across `11/13` selected Kelly configs vs. `0/2` unselected Benchmarks, and `96.9%` positive `20 ms` bootstrap draws on `65-b` pulled `0.6%` across zero by a single missed `+$30.54` merge window on the 24-window partial day `2026-12-08`), the operator explicitly waived the Stage 5 `20 ms` 11-day boundary miss and locked [`../../stage-6/PLAN.md`](../../stage-6/PLAN.md):

- **Frozen Primary `Cap $300` candidate:** `65-b (=66-c)` (`Cap $300 · EP 0.8 · Tox $0.02 · kf 0.25 · alpha 0.2`) — `4/4 APPROVED`, `MinNet +$191.83`, `AvgNet +$279.98`, `MaxDD 6%–16%`, `DAY_CI95_LO > 0` at `5 ms` & `40 ms`, only positive 4-delay average CI (`+$0.0104/w`), `Markout 5s`: `+14.3 / +4.1 / -18.1 bps` (`5 / 20 / 60 ms`).
- **Frozen Conservative `Cap $100` co-finalist:** `46-b (63-b)` (`Cap $100 · EP 0.7 · Tox $0.02 · kf 0.25 · alpha 0.2`) — `4/4 APPROVED`, lowest drawdown in the tournament (`5%–6%` across all 4 delays), `9/11` green days at `20 ms` & `60 ms`, `MinNet +$95.40`, `AvgNet +$175.28`, `Markout 5s`: `+23.1 / +8.7 / -11.0 bps` (`5 / 20 / 60 ms`).
- **Benchmark control:** `44-c` (`DEFAULTS.json`).
- **Stage 6 readiness (`2026-12-14T22:55Z`):** `181 / 300` virgin pristine windows ready across `6 / 12` UTC dates (`>= 119` windows across `>= 6` additional UTC dates needed before Stage 6 virgin OOS runs with zero gate waivers).
