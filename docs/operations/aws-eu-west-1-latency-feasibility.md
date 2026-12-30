# AWS Ireland (`eu-west-1`) Latency & Hosting Feasibility for `poly-as`

- **Date:** `2026-12-14`
- **Branch:** `aws_london_server_test`
- **Scope:** Read-only paired market-data probe (`AWS eu-west-1 t4g.micro` vs. `Windows Israel` baseline in the same UTC window), Polymarket/Binance geolocation and cloud-IP verification, Linux/ARM64 compatibility audit, `poly-as` strategy latency impact, and disposable EC2 setup/teardown runbook. Zero live orders, zero capital touched, zero credentials committed.
- **Probe script:** [`scripts/latency_probe.py`](../../scripts/latency_probe.py) (stdlib-only Python 3; tests in [`scripts/tests/test_latency_probe.py`](../../scripts/tests/test_latency_probe.py)).
- **Raw paired data:** [`docs/research/aws-eu-west-1-latency/`](../research/aws-eu-west-1-latency/) (`aws-smoke5m-*` and `win-smoke5m-*`: `summary.json`, `rest_samples.csv`, `ws_rtt_samples.csv`, `clock_samples.csv`; IPs redacted).
- **Canonical hub:** [`docs/operations/aws-server/README.md`](aws-server/README.md) — index of all server docs, the local station layout, and binding server rules. Start there.

> **Epistemic labels:** **[Verified Fact]** directly measured or read from primary docs/code; **[Estimate]** analytical projection or physical propagation estimate; **[Pending 24h]** awaits a full-UTC-day run before live Track B deployment.

---

## 0. Verdict & Decision Rule

### Decision Rule (Locked Before Measurement)

| Verdict | Criteria |
| :--- | :--- |
| **GO** | Cloud Polymarket CLOB p95 RTT `<= 80 ms` (`<= 40 ms` one-way), faster than home baseline, `chrony` offset `< 1 ms`, **non-geoblocked for live CLOB API orders**, and clean Binance public WS connectivity (zero cloud-ASN blocks). |
| **PIVOT TO ZURICH** | Polymarket passes, but Binance rejects or drops AWS `eu-west-1` IPs (fallback target: AWS `eu-central-2` Zurich). |
| **NO-GO** | Polymarket CLOB API geoblocks the region for new orders, OR p95 RTT `> 120 ms` / `> baseline + 25 ms`, OR instance hardware cannot sustain the workload. |

### Verdict: **GO** for AWS `eu-west-1` (Dublin, Ireland) — Verified on Paired 5-Minute Probe

**[Verified Fact]** Every pre-committed **GO** gate passed on a disposable `t4g.micro` (Ubuntu 24.04 LTS ARM64, `eu-west-1a`) running simultaneously with the Windows Israel baseline (`2026-12-14T10:36:31Z` to `10:41:40Z`):

1. **Polymarket CLOB REST warm `GET /time`:** **`22.25 ms` p50 / `27.22 ms` p95** (`n=100`, `0` drops, Cloudflare `DUB` PoP, `1.70 ms` TCP) — **`4.0×` faster p50 and `4.5×` faster p95** than Israel (`87.85` / `123.18 ms`), and nearly **3× below** the `80 ms` p95 **GO** bar.
2. **Polymarket CLOB WS `PING/PONG`:** **`11.74 ms` p50 / `16.68 ms` p95** (`~5.9 ms` one-way median) — **`5.5×` faster p50 and `7.2×` faster p95** than Israel (`64.23` / `120.91 ms`).
3. **Polymarket geolocation:** Confirmed `country: IE` (`region: L`, Dublin). Frontend `/api/geoblock` reports `blocked: true` as documented because Ireland is close-only on the web frontend while the **CLOB API is unrestricted** — Polymarket explicitly lists `eu-west-1` as its closest non-georestricted region.
4. **Binance public WS (`stream.binance.com:9443`):** **`247.89 ms` p50 / `290.56 ms` p95 RTT**, **`103.89 ms` p50 one-way** (`sd 2.08 ms`, `4.5×` lower jitter than Israel), **`0` drops**, `65,971` messages received cleanly with no `403`/`418` cloud-ASN block.
5. **Clock sync (`chrony` → Amazon Time Sync `169.254.169.123`):** **`+0.0116 ms` → `-0.0021 ms`** (`0.0016 ms` median offset, `0.38 ms` root delay) vs. Windows `w32tm` drifting `+78.8` → `+102.6 ms` ahead of UTC.
6. **Teardown verified:** The disposable probe EC2 instance, security group, and key pair were terminated immediately after the 5-minute run (`0` instances, `0` EBS volumes, `0` Elastic IPs remaining; `$0/hr` ongoing spend).

---

## 1. Paired 5-Minute Measurement Table (`AWS eu-west-1` vs. `Windows Israel`)

**[Verified Fact]** Both hosts ran `scripts/latency_probe.py --duration-secs 300 --rest-interval-secs 3 --ws-ping-interval-secs 5 --clock-interval-secs 150 --compat-check` in the same UTC window (`2026-12-14T10:36:31Z..10:41:40Z`).

- **One-way clock-correction formula:** `corrected_one_way_ms = raw(local_recv - exchange_ts) + clock_median_offset_ms` (`-79.41 ms` on Windows, `+0.0016 ms` on AWS).

| Endpoint & Metric | Type | Israel (`win-smoke5m`) p50 / p95 (ms) | AWS `eu-west-1` (`aws-smoke5m`) p50 / p95 (ms) | AWS Jitter sd (ms) | Drops (IL / AWS) | Delta vs. Israel |
| :--- | :--- | ---: | ---: | ---: | :---: | :--- |
| Polymarket CLOB REST — cold total | RTT | `227.48` / `369.52` | **`32.51` / `39.74`** | `3.82` | `0` / `0` | **`7.0×` / `9.3×` faster** |
| Polymarket CLOB REST — cold TCP | RTT | `65.96` / `93.58` | **`1.70` / `2.01`** | `0.31` | `0` / `0` | Cloudflare `DUB` vs. `FRA` |
| Polymarket CLOB REST — cold TLS | RTT | `64.46` / `85.05` | **`6.46` / `8.65`** | `1.66` | `0` / `0` | **`10.0×` faster p50** |
| **Polymarket CLOB REST — warm `GET /time`** | **RTT** | **`87.85` / `123.18`** | **`22.25` / `27.22`** | **`8.22`** | **`0` / `0`** | **`4.0×` / `4.5×` faster** |
| **Polymarket CLOB WS — `PING/PONG`** | **RTT** | **`64.23` / `120.91`** | **`11.74` / `16.68`** | **`10.72`** | **`1` / `1`** | **`5.5×` / `7.2×` faster** |
| Polymarket CLOB WS — inter-arrival | Stream | `0.025` / `3.82` | `0.033` / `3.08` | `12.54` | `1` / `1` | `~397k` msgs (`~1,320/s`) |
| Polymarket CLOB WS — clock-corrected 1w | One-Way | `~51.2` / `~267.0` (`min 26.8`) | **`21.16` / `455.60`** (`min 6.48`) | `154.88` | `1` / `1` | See probe-loop note below |
| **Binance WS — `PING/PONG`** | **RTT** | **`346.13` / `435.31`** | **`247.89` / `290.56`** | **`27.74`** | **`0` / `0`** | **`-98` / `-145 ms`** |
| Binance WS — `aggTrade` (clock-corrected) | One-Way | `~142.4` / `~148.9` (`sd 9.49`) | **`103.89` / `104.93`** | **`2.08`** | `0` / `0` | **`-38.5 ms`, `4.5×` lower sd** |
| Local clock offset (`w32tm` vs. `chrony`) | NTP | `-78.8` → `-102.6 ms` | **`+0.012` → `-0.002 ms`** | — | — | Sub-`0.02 ms` lock |

**[Verified Fact] Measurement diagnostics & caveats:**
- **CLOB WS `1` reconnect on both hosts:** Expected 5-minute epoch rollover (`btc-updown-5m-1797244800` crossed `10:40:00Z` during the run; both Windows and AWS logged `connect_attempts=2, drops_reconnects=1` and a `~6.0 s` rollover pause).
- **CLOB WS raw one-way p95 tail (`455.6 ms` AWS vs. `267 ms` corrected Windows):** Both hosts parsed `~397,000` book messages in 5 minutes (`~1,320 msg/s`) inside a single-threaded stdlib Python JSON/CSV loop. On the burstable `t4g.micro` ARM vCPU, Python queued slightly behind message bursts while the minimum one-way delay (`6.48 ms`) matched `PING/PONG / 2` (`5.87 ms`). Rust `poly-as` processes a full 300-second window in `1.23 s` CPU time, so Python loop queuing does not reflect Rust ingress latency. Confirm native Rust ingress jitter once `poly-as` is compiled for `aarch64-unknown-linux-gnu`.
- **Remaining validation before live Track B:** Run a synchronized 24-hour probe (`[Pending 24h]`) and verify a clean `aarch64-unknown-linux-gnu` release build + replay on Linux.

---

## 2. Endpoint Hosting & AWS European Region Matrix

**[Verified Fact]** Verified via live DNS, HTTP response headers, and [Polymarket Geographic Restrictions](https://docs.polymarket.com/api-reference/geoblock#server-infrastructure-and-co-location) (`2026-12-14`):

| Endpoint | Observed Edge / IPs (`eu-west-1`) | Confirmed Origin Region | Notes |
| :--- | :--- | :--- | :--- |
| `clob.polymarket.com` (REST) | Cloudflare (`104.18.34.205`, `172.64.153.51`), `cf-ray: ...-DUB` | **AWS `eu-west-2` (London, UK)** (`euw2-az1` per NEX docs) | `1.70 ms` TCP to Dublin PoP; `22.25 ms` warm RTT to matching engine. |
| `ws-subscriptions-clob.polymarket.com` (WS) | AWS CloudFront (`54.230.114.*`) | **AWS `eu-west-2` (London, UK)** | `11.74 ms` p50 `PING/PONG` RTT (`~5.9 ms` one-way). |
| `stream.binance.com:9443` (WS) | AWS `ap-northeast-1` Tokyo (`13.192.*`, `52.196.*`, `54.150.*`, `57.181.*`) | **AWS `ap-northeast-1` (Tokyo, JP)** | `247.89 ms` p50 RTT, `103.89 ms` p50 one-way, `0` drops from `eu-west-1`. |

| AWS Region | Country | Polymarket CLOB API | Binance Public WS | RTT to `eu-west-2` | Verdict for Live `poly-as` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`eu-west-1` (Ireland)** | `IE` | **API Allowed** (frontend close-only; Polymarket's named closest region) | **Verified Open (`0` drops)** | **`11.7 ms` WS / `22.2 ms` REST (verified)** | **GO (Primary Target)** |
| `eu-west-2` (London) | `GB` | **Blocked (Close-Only)** without Polymarket KYC/KYB co-lo approval | Restricted | `< 2 ms` `[Estimate]` | **Skip until KYC/KYB co-lo approved** |
| `eu-central-2` (Zurich) | `CH` | **Unrestricted** | Open | `~19–21 ms` `[Estimate]` | **Fallback** (opt-in region) |
| `eu-north-1` (Stockholm) | `SE` | **Unrestricted** | Open | `~29–31 ms` `[Estimate]` | **Secondary fallback** (default AWS Free Plan region) |
| `eu-central-1` (Frankfurt) | `DE` | **Blocked (Close-Only on Frontend & API)** | Open | `~12–18 ms` `[Estimate]` | **NO-GO** |
| `eu-west-3` (Paris) / `eu-south-1` (Milan) | `FR` / `IT` | **Blocked (Close-Only on Frontend & API)** | Open | `~10–25 ms` `[Estimate]` | **NO-GO** |

---

## 3. Linux, ARM64 (`aarch64`), and EC2 Hardware Compatibility Audit

### Source Code & Dependency Audit (`[Verified Fact]`)

- **Zero OpenSSL dependency:** `cargo tree` confirms `reqwest 0.12` and `tokio-tungstenite 0.26` use pure `rustls 0.23.46` + `ring 0.17.14` + `rustls-webpki 0.103.17`. No Linux OpenSSL ABI conflicts.
- **ARM64 (`aarch64-unknown-linux-gnu`) compilation:** `ring 0.17.14` compiles C + AArch64 assembly in `build.rs`. Native Linux ARM64 builds need `build-essential` (`gcc` + `libc6-dev`); cross-compilation from x86_64 Linux needs `gcc-aarch64-linux-gnu`. Static source audit found zero unguarded Windows-only calls; run `cargo check --workspace` natively on Linux ARM64 (or cross-compile on a `>= 2–4 GiB` box) to confirm link-level green.
- **Windows-specific gating:** `windows-sys` (`crates/core-types/Cargo.toml`), `QueryPerformanceFrequency` / `timeBeginPeriod(1)` (`crates/core-types/src/clock.rs`), and `enable_stdout_vt_processing()` (`crates/core-types/src/lib.rs`) all carry clean `#[cfg(not(windows))]` fallbacks.
- **Linux paper-cuts to fix before production Linux deploy:**
  1. `crates/cli/src/preflight.rs:140-153` spawns `sc.exe query w32time` unconditionally (non-fatal — HTTP exchange clock offset still runs — but prints a PowerShell fix hint instead of `chronyc`).
  2. `crates/risk-lifecycle/src/runtime.rs:544-561` core pinning (`--pin-pricing-core` / `--pin-risk-core`) fails closed if requested indices exceed available logical cores. On `2`-vCPU `t4g.micro` / `t4g.small` instances, leave pinning unset or cap indices at `0..1`.
  3. Operational sweep wrappers (`scripts/sweep-params.ps1`, `scripts/run-stage4.ps1`) target Windows PowerShell; add a tracked `systemd` unit before 24/7 Linux deployment.

### Measured `poly-as` Footprint vs. AWS `eu-west-1` EC2 Shapes (`[Verified Fact]`)

`poly-as` replay footprint measured across `10` pristine `300 s` windows (`2026-11-28`, non-virgin, zero Holdout); `t4g.micro` hardware verified via `--compat-check`:

| Metric | Measured `poly-as` (`10 × 300s`) | `t4g.micro` (`2 vCPU / 1 GiB` ARM64) | `t4g.small` (`2 vCPU / 2 GiB` ARM64) |
| :--- | :--- | :--- | :--- |
| **Peak RSS RAM** | **`10.28 MB` mean** (`10.20–10.43 MB`) | `627 MB` free RAM verified — runtime trivial (`~1%`); **native `cargo build` will OOM** without swap/off-box build | Comfortable runtime; builds with swap |
| **CPU time per 300 s window** | **`1.233 s` mean** (`0.411%` of 1 core) | Zero idle-reclamation risk on AWS; negligible CPU credit burn | Headroom for telemetry + live capture |
| **Raw JSONL capture rate** | `65.34 MB / 300 s` (`0.22 MB/s`, `18.7 GB/day`) | Verified `708.45 MB/s` seq write / `382.9` 4KB fsync IOPS; **never leave raw capture unrotated on `8 GB` EBS** | Rotate/compress daily or attach dedicated `gp3` volume |
| **Est. 24/7 monthly cost (`eu-west-1`)** | — | **`~$10–$12/mo`** (`~$6.13` compute + `~$3.65` public IPv4 + `~$0.70–$2.64` `gp3`) | **`~$16–$18/mo`** (`~$12.26` compute + IPv4 + `gp3`) |

---

## 4. Strategy Impact: Converting AWS `eu-west-1` Latency into 5m BTC Maker Edge

### Microstructure Model (`crates/math-engine` & `crates/paper-sim`)

A resting order in `PendingCancel` remains fillable until the cancel reaches `eu-west-2` (`fifo_book.rs:105`), giving a cancel vulnerability window $\Delta t_{\text{vuln}} \approx \text{RTT}_{\text{CLOB}}$ (compute + EIP-712 signing `< 0.2 ms`). Under Jacobi binary diffusion at $p = 0.50$ ($\sigma_p \approx \sqrt{0.25/300} = 0.0289\text{ USD}/\sqrt{\text{s}}$):

| Latency Regime (One-Way / RTT) | $\Delta t_{\text{vuln}}$ | Expected Adverse Move $\mathbb{E}[|\Delta p|]$ | $1\sigma$ Adverse Move | Half-Spread Pressure vs. `$0.01` Tick |
| :--- | ---: | ---: | ---: | :--- |
| **AWS `eu-west-1` verified (`~6–11 ms` 1w / `12–22 ms` RTT)** | **`12–22 ms`** | **`$0.0025–$0.0034`** | **`$0.0032–$0.0043`** | **Well inside half a tick; minimal stale-quote sniping** |
| Replay baseline (`40 ms` 1w / `80 ms` RTT) | `80 ms` | `$0.0065` (`0.65c`) | `$0.0082` (`0.82c`) | Inside 1 tick; profitable for Track A & Track B |
| Home baseline IL (`~44–62 ms` 1w / `88–123 ms` RTT) | `88–123 ms` | `$0.0068–$0.0081` | `$0.0086–$0.0101` | Borderline 1 full tick at $1\sigma$ |
| Stage 4 stress (`100 ms` 1w / `200 ms` RTT) | `200 ms` | `$0.0103` (`1.03c`) | `$0.0129` (`1.29c`) | Exceeds 1 tick in expectation — erases thin pair margin |
| Outage (`250 ms` 1w / `500 ms` RTT) | `500 ms` | `$0.0163` (`1.63c`) | `$0.0204` (`2.04c`) | Exceeds entire `$0.02` minimum pair margin |

### Verified Empirical Replay Divergence (Track B vs. Track A)

**[Verified Fact]** From `903`-window and `769`-window replays:

| Strategy Track & Config | `40 ms` 1w Net | `60 ms` 1w Net | `100 ms` 1w Net | `250 ms` 1w Net | Empirical Finding |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Track B — Kelly `$1000` (`V2`, `S4-L02a #2/4`, `903w`)** | `+$257.83` (`Lo +$58.77`) | — | **`+$8.09` (`3%` retained)** | — | **Collapses:** paired diff `-$249.73` ($t = -3.35$), `+40` stale fills, `0/19` Stage 4 latency rows eligible. |
| **Track B — Kelly `$1000` (`S4-L01b #2/5`, `903w`)** | `+$572.09` | — | **`+$46.86` (`8%` retained)** | — | **Collapses** (`DayCI95` includes zero). |
| **Track 1 — Flat `$50` (`arm0_control`, `769w`)** | `+$86.38` | — | `+$64.77` (`75.0%` retained) | **`-$20.67` (`-23.9%`)** | Degrades at `100 ms` (`DayCI95` crosses zero); negative at `250 ms`. |
| **Track A — Flat `$25` (`S2-04a #1/2`, `PX $0.75`, `903w`)** | `+$172.71` (`Lo +$91.24`) | **`+$176.65` (`102.3%`, `Lo +$83.72`)** | **`+$161.76` (`93.7%`, `Lo +$95.74`)** | — | **Latency-resilient up to `100 ms` 1w.** |
| **Track A — Flat `$25` (`S2-04a #2/2`, `PX off`, `903w`)** | `+$164.09` (`Lo +$84.89`) | **`+$162.63` (`99.1%`, `Lo +$66.19`)** | **`+$162.17` (`98.8%`, `Lo +$83.20`)** | — | **Latency-resilient up to `100 ms` 1w.** |

**Strategic conclusion:**
- **Track A (`S2-04a` flat `$25` canary)** does not strictly require AWS — home Israel latency already sits inside its proven `60–100 ms` one-way envelope.
- **Track B (Kelly `$500–$1000`)** strictly requires sub-`40 ms` one-way (`<= 80 ms` RTT) to `eu-west-2`, which **AWS `eu-west-1` comfortably satisfies (`11.7 ms` WS / `22.2 ms` REST p50)** with `0` Binance drops.
- **Binance WS lead-lag (`DEFAULTS.json`):** The `1.5% / 1000 ms` move threshold is a flash-crash circuit breaker, so Tokyo's `103.9 ms` one-way delay from `eu-west-1` (`38.5 ms` faster and `4.5×` lower jitter than Israel) is well within budget.

---

## 5. Disposable AWS `eu-west-1` Setup, Hardening, 24h Probe & Zero-Spend Teardown Runbook

> **Security baseline (verified active on AWS at `$0`):**
> - **Account-level AWS defaults enabled (`eu-west-1` & `eu-north-1`):** EBS encryption by default (`true`), EC2 IMDSv2 required (`HttpTokens=required`, hop limit `1`), EBS snapshot public sharing blocked (`block-all-sharing`), and S3 account-level Block Public Access (all 4 flags `true` on both Management and Bot accounts).
> - **Profile separation:** `management` (Management Account — billing, Organizations SCPs, budgets only; never runs servers) and `poly-bot` (Bot Workload Account — `eu-west-1` EC2 servers).
> - **Host & network hardening:** Never save `.pem` keys inside the Git repository (store under `$HOME\.ssh\` with single-user read ACL). Never open inbound ports `22`, `80`, or `443` — use **custom SSH port `29417`** (below Linux's `32768–60999` ephemeral range) configured via cloud-init at first boot, locked strictly to `<your-home-IP>/32`, with ED25519 key-only auth (`PasswordAuthentication no`, `PermitRootLogin no`), `ufw`, `fail2ban`, and `unattended-upgrades`. For persistent production servers, prefer **AWS SSM Session Manager** (`0` inbound ports open).

### Prerequisites (One-Time Account Setup)

- On the new AWS experience, unlock `eu-west-1` by upgrading to Paid Plan, activating Advanced Features, and adding `"eu-west-1"` to the Organizations `RegionFloor` Service Control Policy (`AdvancedModeRegionRestrictionSecurityControlPolicy`) using `--profile management`.
- Authenticate AWS CLI v2 via browser flow (`aws login --region eu-west-1 --profile poly-bot`) targeting the Bot workload account (`First Bot Server (eu-west-1, London)`).

### Step A — Provision Hardened Disposable `t4g.micro` in `eu-west-1` (PowerShell)

```powershell
$region = 'eu-west-1'
$profile = 'poly-bot'
$sshPort = 29417
$keyName = 'poly-as-eu-west-1-probe'
$keyPath = Join-Path $HOME ".ssh\$keyName.pem"

# 1. Resolve default VPC, first public subnet, and latest Ubuntu 24.04 ARM64 AMI
$vpcId = aws ec2 describe-vpcs --filters Name=isDefault,Values=true --region $region --profile $profile --query 'Vpcs[0].VpcId' --output text
$subnetId = aws ec2 describe-subnets --filters Name=vpc-id,Values=$vpcId --region $region --profile $profile --query 'Subnets[0].SubnetId' --output text
$amiId = aws ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id --region $region --profile $profile --query 'Parameter.Value' --output text

# 2. Create ED25519 key pair outside repo (preserve newlines) and lock ACL
$keyLines = aws ec2 create-key-pair --key-name $keyName --key-type ed25519 --region $region --profile $profile --query 'KeyMaterial' --output text
[System.IO.File]::WriteAllText($keyPath, ($keyLines -join "`n") + "`n", (New-Object System.Text.UTF8Encoding($false)))
icacls $keyPath /inheritance:r /grant:r "${env:USERNAME}:(R)" | Out-Null

# 3. Create hardened Security Group: ONLY custom SSH port 29417 from your /32 IP (port 22 never opens)
$myIp = (Invoke-RestMethod -Uri 'https://checkip.amazonaws.com').Trim()
$sgId = aws ec2 create-security-group --group-name "$keyName-sg" --description "Hardened SSH-only probe SG (port $sshPort)" --vpc-id $vpcId --region $region --profile $profile --query 'GroupId' --output text
aws ec2 authorize-security-group-ingress --group-id $sgId --protocol tcp --port $sshPort --cidr "$myIp/32" --region $region --profile $profile | Out-Null

# 4. Cloud-init hardening: move SSH to port 29417 on first boot, disable root/password login, enable ufw + fail2ban + chrony
$userData = @"
#!/bin/bash
set -e
mkdir -p /etc/ssh/sshd_config.d
cat <<'EOF' > /etc/ssh/sshd_config.d/99-poly-hardening.conf
Port $sshPort
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
MaxAuthTries 3
AllowUsers ubuntu
EOF
systemctl daemon-reload
systemctl disable --now ssh.socket || true
systemctl enable --now ssh.service
systemctl restart ssh.service
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq chrony ufw fail2ban unattended-upgrades
printf 'server 169.254.169.123 prefer iburst minpoll 4 maxpoll 4\n' > /etc/chrony/conf.d/aws-time-sync.conf
systemctl restart chrony
ufw default deny incoming
ufw default allow outgoing
ufw allow $sshPort/tcp
ufw --force enable
systemctl enable --now fail2ban
"@ -replace "`r`n", "`n"
$udFile = Join-Path $env:TEMP "poly-as-userdata.sh"
[System.IO.File]::WriteAllText($udFile, $userData, (New-Object System.Text.UTF8Encoding($false)))

# 5. Launch t4g.micro with encrypted, auto-deleting 8 GB gp3 root volume & IMDSv2 required
$bdm = '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":8,"VolumeType":"gp3","Encrypted":true,"DeleteOnTermination":true}}]'
$instanceId = aws ec2 run-instances --image-id $amiId --instance-type t4g.micro --key-name $keyName --security-group-ids $sgId --subnet-id $subnetId --associate-public-ip-address --block-device-mappings $bdm --metadata-options "HttpTokens=required,HttpPutResponseHopLimit=1,HttpEndpoint=enabled" --user-data "file://$udFile" --region $region --profile $profile --query 'Instances[0].InstanceId' --output text
Remove-Item -Force $udFile
aws ec2 wait instance-running --instance-ids $instanceId --region $region --profile $profile
$pubIp = aws ec2 describe-instances --instance-ids $instanceId --region $region --profile $profile --query 'Reservations[0].Instances[0].PublicIpAddress' --output text
```

### Step B — Verify Clock Sync & Run Synchronized 24h Probe (Port `29417`)

```powershell
scp -P $sshPort -i $keyPath scripts/latency_probe.py "ubuntu@${pubIp}:~/latency_probe.py"
ssh -p $sshPort -i $keyPath "ubuntu@$pubIp" "chronyc waitsync 10 0.01 && chronyc tracking && sudo ufw status"
```

Start both hosts in the same UTC window (`86400 s`, `< $0.40` total AWS credit):

- **Windows baseline:**
  ```powershell
  python scripts/latency_probe.py --label baseline-win-24h --duration-secs 86400 --rest-interval-secs 10 --ws-ping-interval-secs 10 --clock-interval-secs 3600 --out-dir logs/aws-eu-west-1-latency/win-24h --compat-check
  ```
- **AWS `eu-west-1` VM:**
  ```bash
  nohup python3 ~/latency_probe.py --label aws-eu-west-1-24h --duration-secs 86400 --rest-interval-secs 10 --ws-ping-interval-secs 10 --clock-interval-secs 3600 --out-dir ~/probe-24h --compat-check > ~/probe.out 2>&1 &
  ```

Pull artifacts back to Windows:
```powershell
scp -P $sshPort -r -i $keyPath "ubuntu@${pubIp}:~/probe-24h" logs/aws-eu-west-1-latency/aws-24h
```

### Step C — Zero-Spend Teardown & Verification (PowerShell)

```powershell
aws ec2 terminate-instances --instance-ids $instanceId --region $region --profile $profile
aws ec2 wait instance-terminated --instance-ids $instanceId --region $region --profile $profile
aws ec2 delete-security-group --group-id $sgId --region $region --profile $profile
aws ec2 delete-key-pair --key-name $keyName --region $region --profile $profile
icacls $keyPath /grant "${env:USERNAME}:(F)" | Out-Null; Remove-Item -Force $keyPath

# Confirm zero leftover billable resources (all three must return [])
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running,stopping,stopped --region $region --profile $profile --query 'Reservations[*].Instances[*].InstanceId'
aws ec2 describe-volumes --region $region --profile $profile --query 'Volumes[*].VolumeId'
aws ec2 describe-addresses --region $region --profile $profile --query 'Addresses[*].AllocationId'
```
