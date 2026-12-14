# Oracle Cloud Frankfurt (`eu-frankfurt-1`) Feasibility for `poly-as`

- **Date:** `2026-12-14`
- **Branch:** `research/oracle-frankfurt-latency` (branched from `origin/main` at `c87dac8`)
- **Scope:** Read-only market data probes, primary-source policy/geoblock audit, Linux/ARM compatibility audit, and strategy latency impact. Zero live orders, zero capital touched, zero credentials committed.
- **Probe script:** [`scripts/latency_probe.py`](../scripts/latency_probe.py) (stdlib-only Python 3; tests in [`scripts/test_latency_probe.py`](../scripts/test_latency_probe.py)).
- **Raw baseline data:** [`docs/research/oracle-frankfurt-latency/`](research/oracle-frankfurt-latency/) (`rest_samples.csv`, `ws_rtt_samples.csv`, `clock_samples.csv`, `baseline-phase1-summary.json`, operator IP redacted).

> **Epistemic labels:** **[Verified Fact]** directly measured or read from primary docs/code; **[Estimate]** analytical projection or physical propagation estimate; **[Pending Cloud 24h]** awaits an operator-provisioned OCI/VPS host.

---

## 0. Verdict & Decision Rule

### Decision Rule (Locked Before Measurement)

| Verdict | Criteria |
| :--- | :--- |
| **GO** | Cloud Polymarket CLOB p95 RTT `<= 80 ms` (`<= 40 ms` one-way), faster than baseline, `chrony` offset `< 1 ms`, **non-geoblocked for live CLOB API orders**, and reliable under Always Free hardware/reclamation rules. |
| **CONDITIONAL** | Latency and API access pass, but Always Free hardware limits or 7-day idle reclamation require a concrete mitigation (e.g., Pay-As-You-Go upgrade inside Always Free limits with `$1` budget alert, or paid EU VPS). |
| **NO-GO** | Polymarket CLOB API geoblocks the region for new orders, OR p95 RTT `> 120 ms` / `> baseline + 25 ms`, OR the free shape cannot sustain the workload. |

### Verdict: **NO-GO** for Oracle Cloud Always Free `eu-frankfurt-1` (Live Trading)

**[Verified Fact]** Two independent hard blockers disqualify Oracle Cloud Always Free `eu-frankfurt-1` for live `poly-as` operation before spending 24 hours on a Frankfurt VM:

1. **Hard Blocker #1 — Polymarket API Geoblock (`DE` is Close-Only on Frontend and API):**
   Polymarket's official [Geographic Restrictions](https://docs.polymarket.com/api-reference/geoblock) list **Germany (`DE`)** under **"Regulatory-Restricted Jurisdictions (Close-Only on Frontend and API)"**: *"Users can close existing positions but cannot open new ones, on both the frontend and the API."* An `eu-frankfurt-1` VM can read public market data, **but `POST /order` for new quotes is rejected**.
   Worse, in OCI your **Home Region is permanent at sign-up** and Always Free compute instances can only be created in the Home Region ([OCI Free Tier](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm)). Selecting `eu-frankfurt-1` at sign-up permanently burns the operator's one-per-person Always Free tenancy on a Polymarket-geoblocked country.
2. **Hard Blocker #2 — Always Free 7-Day Idle Reclamation + 2026 Quota Halving:**
   Oracle reclaims idle Always Free compute instances when p95 CPU `< 20%`, network `< 20%`, and (on A1) memory `< 20%` over 7 days ([Always Free Resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), updated `2026-06-12`). Measured `poly-as` replay uses **`10.28 MB` mean peak RSS**, **`0.411%` of 1 core real-time**, and **`~1.74 Mbps`** stream bandwidth—sitting deep below `20%` on every metric on both `VM.Standard.A1.Flex` (`2 OCPU / 12 GB` max in 2026) and `VM.Standard.E2.1.Micro` (`1/8 OCPU / 1 GB / 50 Mbps`). Running a 24/7 live bot on an un-upgraded Free Tier tenancy risks silent mid-epoch VM stoppage.

**Recommended alternative (if pursuing cloud hosting):** Pivot from `eu-frankfurt-1` (`DE`) to **OCI `eu-zurich-1` (Switzerland, `CH`)** (unrestricted on **both** Polymarket and Binance, ~14–18 ms estimated from London `eu-west-2`, paired with PAYG-at-`$0` to eliminate idle reclamation) OR a low-cost paid VPS in **Ireland (`eu-west-1`)**—Polymarket's officially named closest non-georestricted region. Do **not** use `eu-amsterdam-1` (`NL`): Polymarket allows NL API traffic, but Binance enforces IP-level geo-blocks on Dutch IPs.

---

## 1. Phase 1 Baseline Measurements (Current Windows Host — Israel, `IL`)

**[Verified Fact]** Measured via `scripts/latency_probe.py --label baseline-win-phase1 --duration-secs 300 --rest-interval-secs 3 --ws-ping-interval-secs 5 --clock-interval-secs 150 --compat-check`.

- **UTC Window:** `2026-12-14T05:29:21.239Z` to `2026-12-14T05:34:26.021Z` (`304.78 s`)
- **Host:** Windows 11 AMD64, 16 logical CPUs, Python `3.12.10`
- **Polymarket Geoblock Check:** `blocked: false`, `country: IL`, `region: TA`
- **Local Clock Sync (`w32tm` vs `time.google.com`, Stratum 2):**
  - Start offset: **`-77.92 ms`** (root delay `58.52 ms`, root dispersion `144.76 ms`)
  - End offset: **`-77.75 ms`** (root delay `63.37 ms`, root dispersion `7,836.28 ms`)
  - Sign verified against `GET https://api.binance.com/api/v3/time` (`serverTime - local_mid = -37.5 ms` at `348 ms` RTT): negative `w32tm` offset means local Windows clock is **`+77.8 ms` FAST** (ahead of UTC).
  - **One-way correction formula:** `corrected_one_way_ms = raw(local_recv - exchange_ts) + w32tm_offset_ms = raw - 77.8 ms`.

### Baseline Measurement Table (`baseline-win-phase1`, 5-minute window)

| Endpoint & Metric | Type | `n` | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Jitter sd (ms) | Drops |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Polymarket CLOB REST** — cold total (TCP+TLS+GET) | RTT | 99 | 254.09 | 307.36 | 451.37 | 488.38 | 38.91 | 0 |
| Polymarket CLOB REST — cold TCP connect | RTT | 99 | 74.50 | 94.26 | 142.41 | 201.73 | 17.40 | 0 |
| Polymarket CLOB REST — cold TLS handshake | RTT | 99 | 75.81 | 84.38 | 127.98 | 185.57 | 14.35 | 0 |
| **Polymarket CLOB REST — warm keep-alive `GET /time`** | **RTT** | **99** | **97.63** | **122.26** | **141.59** | **153.90** | **9.46** | **0** |
| **Polymarket CLOB WS — text `PING/PONG`** | **RTT** | **59** | **66.10** | **88.75** | **120.44** | **122.09** | **11.89** | **1** |
| Polymarket CLOB WS — message inter-arrival (`btc-updown-5m`) | Stream | 229,252 | 0.05 | 4.53 | 10.01 | 3,841.71 | 18.46 | 1 |
| Polymarket CLOB WS — raw `local - ev_ts` | One-Way (uncorr.) | 229,253 | 110.86 | 138.50 | 185.15 | 761.25 | 13.71 | 1 |
| Polymarket CLOB WS — **clock-corrected one-way** (`-77.8 ms`) | **One-Way (corr.)** | **229,253** | **~33.0** | **~60.7** | **~107.3** | — | 13.71 | 1 |
| **Binance WS — RFC 6455 `PING/PONG`** | **RTT** | **59** | **347.42** | **388.00** | **394.29** | **399.83** | **30.34** | **0** |
| Binance WS — message inter-arrival (`bookTicker`+`aggTrade`) | Stream | 49,762 | 0.03 | 31.58 | 100.88 | 934.21 | 23.13 | 0 |
| Binance WS — raw `local - E` (`aggTrade`) | One-Way (uncorr.) | 3,341 | 223.48 | 235.45 | 271.20 | 352.01 | 9.48 | 0 |
| Binance WS — **clock-corrected one-way** (`-77.8 ms`) | **One-Way (corr.)** | **3,341** | **~145.6** | **~157.6** | **~193.4** | — | 9.48 | 0 |

**[Verified Fact] Consistency checks:**
- Polymarket CLOB WS clock-corrected one-way median (`33.0 ms`) matches symmetric `RTT/2` (`66.10 / 2 = 33.05 ms`) within `0.05 ms`, validating the clock-offset sign and measurement pipeline.
- Warm CLOB REST `GET /time` (`97.63 ms` p50, `122.26 ms` p95, `n=99`) aligns with PR #262's `2026-12-13` sample (`124.89 ms` p50, `n=100`, `docs/path1-measurement-results.md`).
- **Windows clock-sync weakness:** Default `w32time` (`Poll Interval: 13 = 8,192 s`) drifted `77.8 ms` ahead of UTC with root dispersion spiking to `7.8 s`—confirming why `chrony` on Linux (`< 1 ms` offset) is mandatory for accurate cross-venue one-way profiling.

### Phase 2 Cloud Comparison Table (`[Pending Cloud 24h]`)

No OCI VM exists on this machine (`oci` CLI, `~/.oci`, and `~/.ssh` keys absent). Because `eu-frankfurt-1` (`DE`) is Polymarket API-geoblocked, run the synchronized 24-hour comparison only if pivoting to an **unrestricted EU host** (e.g., OCI `eu-zurich-1` or AWS/VPS `eu-west-1`):

| Endpoint & Metric | Baseline IL (`5m` verified) | Baseline IL (`24h` synced) | Target Cloud (`eu-zurich-1` / `eu-west-1`, `24h`) | Delta |
| :--- | ---: | ---: | ---: | ---: |
| CLOB REST warm `GET /time` p50 / p95 (ms) | `97.6` / `122.3` | *Pending* | *Pending* (`[Estimate]` `~15–25` / `~22–35`) | *Pending* |
| CLOB WS `PING/PONG` p50 / p95 (ms) | `66.1` / `88.8` | *Pending* | *Pending* (`[Estimate]` `~12–20` / `~18–30`) | *Pending* |
| Binance WS `PING/PONG` p50 / p95 (ms) | `347.4` / `388.0` | *Pending* | *Pending* (`[Estimate]` `~220–245` / `~240–270`) | *Pending* |
| Local clock offset (`w32tm` vs `chrony`) | `+77.8 ms` | *Pending* | *Pending* (target `< 1.0 ms`) | *Pending* |

---

## 2. Where Polymarket & Binance Actually Host (and Distance Penalty)

**[Verified Fact]** Verified via live DNS, HTTP response headers, and [Polymarket Official Docs](https://docs.polymarket.com/api-reference/geoblock#server-infrastructure-and-co-location):

| Endpoint | Observed Edge / IPs (`2026-12-14`) | Confirmed Origin Region | Geographic Penalty vs. `eu-west-2` (London) |
| :--- | :--- | :--- | :--- |
| `clob.polymarket.com` (REST) | Cloudflare (`104.18.34.205`, `172.64.153.51`), `cf-ray: ...-FRA` | **AWS `eu-west-2` (London, UK)** (`euw2-az1` per NEX docs) | **Not US-hosted.** Israel pays `~98–122 ms` RTT (`~49–61 ms` one-way); Western EU (`eu-west-1` Dublin / `eu-zurich-1` Zurich) pays `[Estimate]` `~12–25 ms` RTT (`~6–13 ms` one-way). |
| `ws-subscriptions-clob.polymarket.com` (WS) | AWS CloudFront (`13.224.245.*`) | **AWS `eu-west-2` (London, UK)** | CloudFront trims ~`31 ms` RTT vs. Cloudflare REST from Israel (`66.1 ms` vs. `97.6 ms` p50). |
| `stream.binance.com:9443` (WS) | AWS `ap-northeast-1` Tokyo (`13.196.*`, `18.180.*`, `35.73.*`, `52.192.*`, `54.150.*`, `54.238.*`, `175.41.*`) | **AWS `ap-northeast-1` (Tokyo, JP)** | Israel pays **`347.4 ms` p50 RTT** (`~146 ms` one-way corrected). Western Europe pays `[Estimate]` `~220–245 ms` RTT (~`100–125 ms` faster RTT than Israel). |

### OCI European Region Matrix (Polymarket API × Binance Data Stream)

**[Verified Fact]** Cross-checked against OCI's commercial `OC1` European regions ([OCI Regions](https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm)), [Polymarket Geoblock](https://docs.polymarket.com/api-reference/geoblock), and Binance regional access:

| OCI Region (`OC1`) | Country | Polymarket CLOB API | Binance Public WS | Verdict for Live `poly-as` |
| :--- | :--- | :--- | :--- | :--- |
| `eu-frankfurt-1` (3 ADs) | Germany (`DE`) | **BLOCKED (Close-Only)** | Open (market data) | **NO-GO** (Polymarket API rejects new orders) |
| `uk-london-1` / `uk-cardiff-1` | United Kingdom (`GB`) | **BLOCKED (Close-Only)** unless KYC/KYB co-lo | Restricted | **NO-GO** without Polymarket KYC/KYB co-lo |
| `eu-paris-1` / `eu-marseille-1` | France (`FR`) | **BLOCKED (Close-Only)** | Open | **NO-GO** |
| `eu-milan-1` / `eu-turin-1` | Italy (`IT`) | **BLOCKED (Close-Only)** | Open | **NO-GO** |
| `eu-amsterdam-1` (1 AD) | Netherlands (`NL`) | **API Allowed** (frontend-only block) | **BLOCKED (NL IP block)** | **NO-GO** (breaks Binance reference feed) |
| **`eu-zurich-1` (1 AD)** | **Switzerland (`CH`)** | **UNRESTRICTED** | **Open** | **Best OCI EU candidate** (`[Estimate]` `~14–18 ms` to London) |
| `eu-madrid-1` / `eu-stockholm-1` | Spain (`ES`) / Sweden (`SE`) | **UNRESTRICTED** | Open | Viable fallback (`[Estimate]` `~22–30 ms` to London) |
| *AWS `eu-west-1` (non-OCI)* | *Ireland (`IE`)* | **API Allowed** (Polymarket's named closest region) | Open (market data) | **Best non-OCI paid candidate** (`[Estimate]` `~10–12 ms` to London) |

---

## 3. Linux, ARM (`aarch64`), and Free-Shape Compatibility Audit

### Source Code & Dependency Audit (`[Verified Fact]`)

- **TLS / OpenSSL:** Zero OpenSSL (`openssl-sys` / `libssl`) dependency! `cargo tree` confirms `reqwest 0.12` and `tokio-tungstenite 0.26` use pure `rustls 0.23.46` + `ring 0.17.14` + `rustls-webpki 0.103.17`. No Linux distro OpenSSL ABI conflicts.
- **ARM64 (`aarch64-unknown-linux-gnu`) build status:**
  - `ring 0.17.14` compiles C + AArch64 assembly during `build.rs`, so native builds on an ARM64 Linux VM require `build-essential` (`gcc` + `libc6-dev`), and cross-compilation from x86_64 Linux requires `gcc-aarch64-linux-gnu`.
  - **Local cross-compile check status:** `[Unverified on this Windows host]` `rustup target add aarch64-unknown-linux-gnu x86_64-unknown-linux-gnu` succeeded, but `cargo check` failed on host build scripts because Visual Studio 2022 on this machine lacks the MSVC `link.exe` C++ Build Tools component (and Git's `/usr/bin/link.exe` shadowed `link.exe`). Static source audit found **zero** unguarded Windows-only crate calls that would break Linux compilation; run `cargo check --workspace --target aarch64-unknown-linux-gnu` on Linux (or after installing MSVC Build Tools / Linux GCC) to confirm link-level green.
- **Windows-specific code audit:**
  - `crates/core-types/Cargo.toml`: `windows-sys` is properly gated behind `[target.'cfg(windows)'.dependencies]`.
  - `crates/core-types/src/clock.rs`: `QueryPerformanceFrequency` and `timeBeginPeriod(1)` have clean `#[cfg(not(windows))]` fallbacks.
  - `crates/core-types/src/lib.rs`: `enable_stdout_vt_processing()` has a clean `#[cfg(not(windows))]` stub returning `true`.
  - **Linux paper-cut (`crates/cli/src/preflight.rs:140-153`):** `query_time_service()` unconditionally spawns `sc.exe query w32time` and prints `"Windows Time Service: state unavailable"` on Linux (non-fatal—the HTTP exchange clock offset check still runs—but the fix hint prints an elevated PowerShell `w32time` command instead of `chronyc`).
  - **Core-pinning constraint (`crates/risk-lifecycle/src/runtime.rs:544-561`):** `pin_thread_to_core` fails closed if `--pin-pricing-core` / `--pin-risk-core` exceeds available logical cores. Leave pinning unset on 1-OCPU A1 or `E2.1.Micro` shapes; full 4-actor core pinning (`Ingestion`, `Pricing`, `Risk`, `Execution`) requires `>= 3–4` cores, exceeding the 2026 Always Free A1 ceiling (`2 OCPUs`).
  - **Operational scripts:** `scripts/sweep-params.ps1` and `run-stage4.ps1` are PowerShell scripts defaulting to `poly-as.exe`; a `systemd` unit is not yet tracked in the repo.

### Measured Replay CPU, RAM, and Disk Footprint (`[Verified Fact]`)

Measured directly on `target/release/poly-as.exe lifecycle --source replay` across 10 pristine Stage-3 300-second windows (`2026-11-28`, non-virgin, zero Holdout):

| Metric | Measured (`10` × `300s` windows) | `VM.Standard.E2.1.Micro` (`1/8 OCPU / 1 GB`) | `VM.Standard.A1.Flex` (`2 OCPU / 12 GB`) |
| :--- | :--- | :--- | :--- |
| **Peak RSS RAM** | **`10.28 MB` mean** (`10.20–10.43 MB`) | Fits runtime easily (`~1%` RAM); **native `cargo build` will OOM** without swap/cross-compile | Massive headroom (`< 0.1%` RAM); native builds succeed |
| **CPU time per 300 s window** | **`1.233 s` mean** (`0.703–1.859 s`) | `~3%–8%` of 1/8 OCPU slice real-time (`[Estimate]` replay slows ~4–8× vs. desktop) | `< 1%` of 1 A1 core real-time (`0.411%` on host x86 core) |
| **Wall time per 300 s window** | `1.363 s` mean (`0.886–2.051 s`) | Live 1× speed trivial; 903-window offline sweeps impractical | Live 1× speed trivial; offline sweeps viable |
| **Raw JSONL write rate** | `65.34 MB / 300 s` = `0.22 MB/s` (`18.7 GB/day`) | `50 GB` boot volume (`~40 GB` free) fills in **~2 days** if raw capture is left unrotated | Attach `150 GB` Always Free block volume + rotate daily |

*Baseline host disposable disk check (`--compat-check`):* `983.67 MB/s` 16 MB sequential fsync write, `3,167.6` 4 KB fsync IOPS. On OCI, a default 50 GB Balanced boot volume (10 VPU) provides `3,000 IOPS` and `24 MB/s`—over 100× the `0.22 MB/s` live capture write rate.

---

## 4. Oracle Always Free Envelope & Reclamation Risk

Full primary-source audit and citations live in the Library note `04-execution-and-infrastructure/oracle-always-free-tier-constraints.md`. Key verified facts (`docs.oracle.com`, updated June 2026):

- **2026 Ampere A1 quota cut:** Permanent Always Free `VM.Standard.A1.Flex` is now **2 OCPUs + 12 GB RAM** (`1,500 OCPU-hours` and `9,000 GB-hours/month`), halved from the historical 4 OCPU / 24 GB figure. Exceeding `2 OCPU / 12 GB` when the 30-day `$300` trial expires disables and deletes **all** A1 instances after 30 days.
- **AMD Micro:** Up to **2** `VM.Standard.E2.1.Micro` instances (`1/8 OCPU` burstable, `1 GB RAM`, `50 Mbps` internet bandwidth, 1 AD only).
- **Storage & Egress:** `200 GB` total combined boot + block volumes (min `47–50 GB` boot volume), `10 TB/month` outbound egress, `2` VCNs, **no SLA**, **1 account per person**.
- **AUP:** Oracle's Cloud Services Agreement explicitly bans *"cyber currency or crypto currency mining"*, not outbound financial API clients. Never deploy synthetic CPU/network burners to evade idle reclamation—that risks account termination.
- **Idle reclamation (critical risk):** Oracle reclaims Always Free compute when 7-day **p95 CPU < 20%**, **network < 20%**, and **(A1) memory < 20%**. Because `poly-as` uses `0.41%` CPU, `10.3 MB` RAM, and `~1.74 Mbps` bandwidth, it sits permanently below all three thresholds unless the account is upgraded to **Pay-As-You-Go** (which exempts idle reclamation while billing `$0` inside Always Free limits).

---

## 5. Strategy Impact: Converting Latency into 5m BTC Maker Edge

### Analytical Microstructure Model (`crates/math-engine` & `crates/paper-sim`)

From `DEFAULTS.json`, `station3_kappa.rs`, `station4_6_pricer.rs`, and `fifo_book.rs`:

- **Station 4 full spread:** $s^* = \gamma V_{\text{rem}} + \frac{2}{\gamma}\ln(1 + \frac{\gamma}{\kappa})$ with $\gamma = 0.12$, $\kappa \in [15, 200]$ (fallback `50`), `max_combined_bid = $0.98` (minimum pair margin `$0.02`, half-spread `$0.01`). At $\kappa = 50$, $s^* = \$0.040$ (`$0.020` half-spread without variance term; `$0.055` at $V_{\text{rem}} = 0.125$).
- **Cancel/replace adverse-selection vulnerability window (`fifo_book.rs:105`):** A resting order in `PendingCancel` **remains fillable** until the cancel reaches the matching engine. Total reaction exposure is $\Delta t_{\text{vuln}} = \tau_{\text{ws}} + \tau_{\text{compute}} + \tau_{\text{cancel}} \approx \text{RTT}_{\text{CLOB}}$ (since compute + EIP-712 signing is `< 0.2 ms`).
- **Jacobi binary diffusion scale at $p = 0.50$** ($\sigma_p \approx \sqrt{0.25 / 300} = 0.0289\text{ USD}/\sqrt{\text{s}}$):

| Latency Regime (One-Way / RTT) | Cancel Vulnerability Window $\Delta t_{\text{vuln}}$ | Expected Adverse Move $\mathbb{E}[|\Delta p|]$ | $1\sigma$ Adverse Move | Half-Spread Pressure vs. `$0.01` Tick |
| :--- | ---: | ---: | ---: | :--- |
| EU-close (`10 ms` 1w / `20 ms` RTT) `[Estimate]` | `20 ms` | `$0.0033` (`0.33c`) | `$0.0041` (`0.41c`) | Well inside 1 tick; minimal stale-quote sniping |
| Replay baseline (`40 ms` 1w / `80 ms` RTT) | `80 ms` | `$0.0065` (`0.65c`) | `$0.0082` (`0.82c`) | Inside 1 tick; profitable for Track A & Track B |
| **Home baseline IL (`~49–61 ms` 1w / `98–122 ms` RTT)** | **`100–122 ms`** | **`$0.0073–$0.0081`** | **`$0.0091–$0.0101`** | **Borderline 1 full tick at $1\sigma$** |
| Stage 4 stress (`100 ms` 1w / `200 ms` RTT) | `200 ms` | `$0.0103` (`1.03c`) | `$0.0129` (`1.29c`) | **Exceeds 1 tick in expectation**—erases thin pair margin |
| Outage (`250 ms` 1w / `500 ms` RTT) | `500 ms` | `$0.0163` (`1.63c`) | `$0.0204` (`2.04c`) | Exceeds entire `$0.02` minimum pair margin |

### Verified Empirical Replay Evidence (Track B vs. Track A Divergence)

**[Verified Fact]** The repository's own `903`-window and `769`-window replays confirm that **latency sensitivity depends critically on sizing track**:

| Strategy Track & Config | `40 ms` 1w Net | `60 ms` 1w Net | `100 ms` 1w Net | `250 ms` 1w Net | Empirical Finding |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Track B — Kelly `$1000` (`V2`, `S4-L02a #2/4`, `903w`)** | `+$257.83` (`DayCI95_Lo +$58.77`) | — | **`+$8.09` (`3%` retained)** | — | **Collapses:** paired diff `-$249.73` ($t = -3.35$), traded windows jumped `411 -> 451` (+40 stale fills), settlement drag worsened `-$193.94 -> -$240.43`. `0/19` Stage 4 latency rows eligible. |
| **Track B — Kelly `$1000` (`S4-L01b #2/5`, `903w`)** | `+$572.09` | — | **`+$46.86` (`8%` retained)** | — | **Collapses** (`DayCI95` includes zero). |
| **Track 1 — Flat `$50` (`arm0_control`, `769w`)** | `+$86.38` | — | `+$64.77` (`75.0%` retained) | **`-$20.67` (`-23.9%`)** | Degrades cleanly at `100 ms` (`DayCI95` crosses zero); turns negative at `250 ms` (`MO1s = -24.6 bps`). |
| **Track A — Flat `$25` (`S2-04a #1/2`, `PX $0.75`, `903w`)** | `+$172.71` (`Lo +$91.24`) | **`+$176.65` (`102.3%`, `Lo +$83.72`)** | **`+$161.76` (`93.7%`, `Lo +$95.74`)** | — | **Latency-resilient up to `100 ms` 1w:** small `10sh` flat clips suffer low dollar adverse selection per late cancel. |
| **Track A — Flat `$25` (`S2-04a #2/2`, `PX off`, `903w`)** | `+$164.09` (`Lo +$84.89`) | **`+$162.63` (`99.1%`, `Lo +$66.19`)** | **`+$162.17` (`98.8%`, `Lo +$83.20`)** | — | **Latency-resilient up to `100 ms` 1w.** |

**Strategic conclusion:**
- **Track A (`S2-04a` flat `$25` canary)** does **not** strictly need sub-40 ms EU hosting—home latency (`~49–61 ms` one-way REST, `~33 ms` one-way WS) already sits inside its proven `60–100 ms` `DayCI95_Lo > 0` envelope!
- **Track B (Kelly `$500–$1000`)** **strictly requires sub-40 ms one-way (`<= 80 ms` RTT)** to Polymarket `eu-west-2`—which home Israel (`98–122 ms` REST RTT) cannot reliably guarantee, making a **non-geoblocked EU host (`eu-west-1` Ireland or `eu-zurich-1` Switzerland)** mandatory before scaling to Track B.
- **Binance WS lead-lag (`DEFAULTS.json`):** The `1.5%` / `1000 ms` move threshold is a flash-crash circuit breaker, not a sub-50 ms sniper, so Tokyo's `~146 ms` one-way delay from Israel (or `~110–120 ms` from EU) is secondary compared to CLOB cancel/replace RTT.

---

## 6. Disposable OCI Setup, 24h Synchronized Probe, & Teardown Runbook

> **WARNING:** Do **NOT** select `eu-frankfurt-1` (Germany) as your OCI Home Region—Germany is API-geoblocked by Polymarket and Home Regions are permanent. Select **`eu-zurich-1` (Switzerland)** if you create an OCI tenancy for Polymarket + Binance.

### Step A — Provision Disposable OCI VM (`eu-zurich-1`, Always Free, Zero Spend)

1. Create OCI Free Tier tenancy with **Home Region = `Switzerland North (Zurich)` (`eu-zurich-1`)**.
2. Generate a dedicated disposable SSH key on Windows (never commit it):
   ```powershell
   ssh-keygen -t ed25519 -f "$HOME\.ssh\oci_zurich_probe" -C "poly-as-probe"
   ```
3. In OCI Console → **Compute → Instances → Create Instance**:
   - **Image:** Ubuntu 24.04 Minimal (`Always Free Eligible`).
   - **Shape:** Try `VM.Standard.A1.Flex` (`1 OCPU`, `6 GB RAM`, Always Free eligible). If `"Out of host capacity"`, fall back to `VM.Standard.E2.1.Micro` (`1/8 OCPU`, `1 GB RAM`). Record which shape succeeded.
   - **Networking:** Public subnet with ephemeral public IPv4. Edit VCN Security List **Ingress Rules** to allow **ONLY TCP `22` from `<YOUR_PUBLIC_IP>/32`** (delete `0.0.0.0/0` SSH). Keep all **Egress Rules** open (outbound-only).
   - **SSH Key:** Upload `$HOME\.ssh\oci_zurich_probe.pub`.
   - **Boot Volume:** Default `47–50 GB` (Always Free).

### Step B — Configure `chrony` & Run Synchronized 24h Probe

1. Copy `scripts/latency_probe.py` to the VM and configure low-stratum EU `chrony`:
   ```powershell
   scp -i "$HOME\.ssh\oci_zurich_probe" scripts/latency_probe.py ubuntu@<VM_IP>:~/latency_probe.py
   ssh -i "$HOME\.ssh\oci_zurich_probe" ubuntu@<VM_IP>
   ```
   On the Linux VM:
   ```bash
   sudo apt-get update && sudo apt-get install -y chrony
   sudo tee /etc/chrony/conf.d/eu-lowstratum.conf >/dev/null <<'EOF'
   server time.cloudflare.com iburst minpoll 4 maxpoll 6
   server ptbtime1.ptb.de iburst minpoll 4 maxpoll 6
   server ntp1.metas.ch iburst minpoll 4 maxpoll 6
   EOF
   sudo systemctl restart chrony
   sleep 10
   chronyc tracking && chronyc sources -v
   ```
2. Start **both** hosts in the same UTC window (24 hours = `86400 s`):
   - **Windows baseline:**
     ```powershell
     python scripts/latency_probe.py --label baseline-win-24h --duration-secs 86400 --rest-interval-secs 10 --ws-ping-interval-secs 10 --clock-interval-secs 3600 --out-dir logs/oracle-frankfurt-latency/baseline-24h --compat-check
     ```
   - **OCI Linux VM (`tmux` / `nohup`):**
     ```bash
     nohup python3 ~/latency_probe.py --label oci-eu-zurich-1-24h --duration-secs 86400 --rest-interval-secs 10 --ws-ping-interval-secs 10 --clock-interval-secs 3600 --out-dir ~/probe-24h --compat-check > ~/probe.out 2>&1 &
     ```
3. *(Optional ARM64 cross-compile / native build verification on `A1.Flex` only—do not build natively on 1 GB `E2.1.Micro`)*:
   ```bash
   sudo apt-get install -y build-essential curl git
   curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
   source "$HOME/.cargo/env"
   git clone <repo-url> && cd polymarket-as-rust && cargo check --workspace
   ```
4. Pull results back to Windows:
   ```powershell
   scp -i "$HOME\.ssh\oci_zurich_probe" -r ubuntu@<VM_IP>:~/probe-24h logs/oracle-frankfurt-latency/oci-24h
   ```

### Step C — Exact Teardown Steps (Zero Leftover Resources)

1. In OCI Console → **Compute → Instances → `<instance>` → More Actions → Terminate**.
2. Check **"Permanently delete the attached boot volume"** before confirming termination.
3. Verify **Storage → Block Volumes** and **Boot Volumes** show `0` orphaned volumes (prevents consuming the 200 GB Always Free quota).
4. Delete the temporary VCN / subnet if no longer needed (**Networking → Virtual Cloud Networks → Terminate**).
5. Delete the disposable local SSH key pair:
   ```powershell
   Remove-Item "$HOME\.ssh\oci_zurich_probe", "$HOME\.ssh\oci_zurich_probe.pub"
   ```
