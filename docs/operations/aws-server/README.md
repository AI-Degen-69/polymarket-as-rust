# AWS Server — Canonical Hub

One start page for all server work. Every other server document links here.
This page holds no measurements of its own. It points at the evidence.

## Current state

| Item | State |
|---|---|
| Primary region | AWS `eu-west-1` (Dublin, Ireland) — **GO**, verified on a paired 5-minute probe |
| London `eu-west-2` | Blocked for us until Polymarket KYC/KYB co-location approval |
| Fallback region | `eu-central-2` (Zurich) first, `eu-north-1` (Stockholm) secondary |
| Profiles | `management` (billing/org only, never runs servers), `poly-bot` (workload account that runs EC2) |
| Hardening baseline | SSH port `29417` from home IP /32 only, key-only auth, no root/password login, `ufw`, `fail2ban`, `unattended-upgrades`, `chrony` to Amazon Time Sync, IMDSv2 required |
| Live status | Paper only. `canary-live` stays hard-gated off in code until Stage 6/7 gates pass |

The measurements behind the GO verdict live in the feasibility doc. See pointers below. Do not copy them here. They drift.

## Canonical pointers

| Question | Go to |
|---|---|
| Latency measurements vs Windows Israel, region matrix, ARM64 audit, strategy impact, cost shapes | [aws-eu-west-1-latency-feasibility.md](../aws-eu-west-1-latency-feasibility.md) |
| Disposable probe setup, hardening, and zero-spend teardown runbook | Same doc, §5 (provision) and teardown steps at the end of §5 |
| Plain-language account map, pricing, and beginner walkthrough (Hebrew) | [aws-ireland-server-guide.html](../../explanations/aws-ireland-server-guide.html) |
| Raw paired probe data (redacted) | [research/aws-eu-west-1-latency/](../../research/aws-eu-west-1-latency/) |
| Probe code | [scripts/latency_probe.py](../../../scripts/latency_probe.py) and its test |
| Docs index entries | [docs/README.md](../../README.md) — Operations (feasibility) and Explainers (guide) |

## Local station folder (working parking, not in git)

Live server operations park outside the repo so results files and server state never enter git:

`C:\Users\Tiger\projects\ai-trading\aws-server\`

- `inbox\` — files pulled from servers. One timestamp folder per pull. Read-only history.
- `outbox\` — files waiting to be pushed to a server.
- `transfers.log` — every pull/push: time, direction, instance, files, bytes, JSONL hash.
- `cheatsheet.md` — generic copy-paste command reference (no instance specifics).
- One kebab-case folder per instance run, named `<run>-<DD-MM>`. It holds that run's `state.json`, checker script, analysis tools, and report.

Latest completed run recorded there: a 12-hour Ireland live-paper run of the frozen `65-b` arm (144 complete windows, net -$55.13 paper, 0.51 fills/w vs 3.11/w in replay — a fill-model gap, not a Stage 6 verdict). Full report: `65b-live-paper-15-12\65b-livepaper-update-report.html` inside that instance folder. Results JSONL sits in `inbox\20261215-141509\`, hash-verified against the server finalization record.

## Connect from Windows (PowerShell)

Copy-paste shortcut for the Stage 7 host (`c7i.large`, `eu-west-1`). The key stays under `$HOME\.ssh\` and is never committed.

```powershell
$env:AWS_PROFILE='poly-bot'; $env:AWS_DEFAULT_REGION='eu-west-1'
$ssh = @('-i',"$env:USERPROFILE\.ssh\poly-as-stage7-eu-west-1.pem",'-p','29417','ubuntu@108.129.166.66')
ssh @ssh
ssh @ssh "systemctl --user is-active stage7-live stage7-capture"
ssh @ssh -t "tail -n 30 -f ~/stage7/live-46-b/live.log"
```

- The Stage 7 live run and its raw capture run as `systemd --user` units (`stage7-live`, `stage7-capture`) with `Linger=yes` and `Restart=no`. They do not depend on SSH, `tmux`, or closing PowerShell.
- Instance: `i-0e9222708730d87fc`, private IP `172.31.35.82`, public IP `108.129.166.66`.
- The public IP changes when the instance is stopped and started without an Elastic IP. Look it up first:
  ```powershell
  aws ec2 describe-instances --instance-ids i-0e9222708730d87fc --query "Reservations[0].Instances[0].PublicIpAddress" --output text
  ```
- `172.31.35.82` is private. Do not use it from home.
- Closing PowerShell does not stop the run. A process death still invalidates the run by the Stage 7 locked rule.

## Rules that bind every server run

- No private keys, `.pem` files, or credentials in this repo. Ever. Keys live under `$HOME\.ssh\` with single-user read ACL.
- Never open ports `22`, `80`, or `443`. Custom SSH port `29417`, home IP /32 only.
- Teardown is part of every disposable run: terminate instance, delete security group, delete key pair, delete local key, then verify zero instances, volumes, and Elastic IPs remain.
- Paper before paper-tiger, paper-tiger before live. A live-paper result never tunes a frozen tournament arm.
- The 24-hour synchronized probe passed on `2026-12-19` ([live-paper.md](../../../tournament/stage-7/reports/live-paper.md)). A systemd-managed production unit remains an open item for any 24/7 Live deployment. Stage 7 uses `systemd --user` units with `Restart=no`. See feasibility doc §3 and §5.

## Maintenance

When a server doc is added, moved, or retired: update the pointer table above and the index entry in [docs/README.md](../../README.md) in the same change. One hub, no orphan server docs.
