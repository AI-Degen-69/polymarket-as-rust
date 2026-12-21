# PR History Snapshot (all PRs returned by `gh pr list --state all --limit 500`)

Total PRs: 343

| # | State | Merged At | Title |
|---:|---|---|---|
| 1 | MERGED | 2026-11-19T11:25:39Z | chore: establish Git workflow conventions, CI, and phase delivery gate |
| 2 | MERGED | 2026-11-19T13:00:10Z | fix(feeds,cli): Phase 1 feed hardening (bounded closes, PolyBolt & replay guards) |
| 3 | MERGED | 2026-11-19T15:02:51Z | feat(math-engine,cli): Phase 2 zero-alloc quantitative engine (Stations 1-6) & poly-as trace |
| 4 | MERGED | 2026-11-19T17:36:53Z | feat(paper-sim): Phase 3 FIFO matching engine, ledger accounting, and paper runner |
| 5 | MERGED | 2026-11-19T19:04:47Z | feat(phase-4): risk, multi-tier inventory, hysteresis & 300s lifecycle actor pipeline |
| 6 | MERGED | 2026-11-19T23:01:14Z | feat(phase-5): execution ΓÇö EIP-712 signing, CLOB REST, heartbeat, user WS, settlement, exec dry-run |
| 7 | MERGED | 2026-11-20T00:43:53Z | @coderabbitai |
| 8 | MERGED | 2026-11-20T12:47:07Z | [IMPROVE] Update NEX sandbox guidance and align order timestamps |
| 9 | MERGED | 2026-11-21T20:30:39Z | feat(phase-4): pinned, supervised lifecycle actors for live mode |
| 10 | MERGED | 2026-11-21T21:56:41Z | feat(cli): wire local fifo paper-sim, risk state, and 300s rollover into live lifecycle |
| 11 | MERGED | 2026-11-22T00:25:41Z | fix(lifecycle): harden T-30s flatten guard and reconcile orders_canceled |
| 12 | MERGED | 2026-11-22T02:24:18Z | fix(paper): implement epoch rollover and re-discovery in live paper |
| 13 | MERGED | 2026-11-22T02:41:50Z | fix(paper-sim): salvage accounting, directional fills, and reporting hardening |
| 14 | MERGED | 2026-11-22T04:29:51Z | fix(cli): warm up and widen dry-run signing probe |
| 15 | MERGED | 2026-11-22T07:01:12Z | fix(pricer,cli): enable 1-tick BBO join, baseline tick quantization, and CLI overrides |
| 16 | MERGED | 2026-11-22T08:24:30Z | feat(cli): multi-epoch feed capture, lifecycle replay, and offline parameter sweep |
| 17 | MERGED | 2026-11-22T09:39:25Z | feat(logs): standardize log folder layout, UTC naming, capture finalization, and sweep outputs |
| 18 | MERGED | 2026-11-22T09:57:41Z | feat(cli): wait for fresh 5m window start and add --windows to feeds --discover |
| 19 | MERGED | 2026-11-22T11:57:58Z | feat(cli): unified terminal theme and lifecycle stream display |
| 20 | MERGED | 2026-11-22T13:59:10Z | feat(math-engine): cost-aware cross-tick pair quoting & entry guard |
| 21 | MERGED | 2026-11-22T14:14:51Z | fix(cli): align and clarify lifecycle latency rows |
| 22 | MERGED | 2026-11-22T14:54:16Z | fix(cli): unify lifecycle stream row columns |
| 23 | MERGED | 2026-11-22T15:28:25Z | feat(scripts): support multi-capture sweeps and upfront invariant check |
| 24 | MERGED | 2026-11-22T17:17:51Z | feat(polybacktest): harden 31-day backfill & add fill-mode calibration |
| 25 | MERGED | 2026-11-22T17:13:03Z | fix(cli): clarify fill, order, and latency stream rows |
| 26 | MERGED | 2026-11-22T18:43:31Z | [UPDATE] Adjust spread, fee, and entry-probability defaults
 |
| 27 | MERGED | 2026-11-22T19:25:41Z | fix(cli): unify cent formatting, @ spacing, and heartbeat padding |
| 28 | MERGED | 2026-11-22T23:02:38Z | feat(math-engine, risk-lifecycle): rolling directional lead-lag defense & spot vol throttling |
| 29 | MERGED | 2026-11-23T02:04:36Z | [IMPROVE] Update math defaults and configure cross-tick loss limit |
| 30 | MERGED | 2026-11-23T02:18:11Z | docs: document calibration sync surface and live capture safety |
| 31 | MERGED | 2026-11-23T02:22:23Z | chore: guardrails for scripts, hooks, and config drift |
| 32 | MERGED | 2026-11-23T02:35:14Z | docs: add retro guardrails (standards, constraints, grep note) |
| 33 | MERGED | 2026-11-23T02:35:39Z | @coderabbitai |
| 34 | MERGED | 2026-11-23T03:15:02Z | docs: add poly-as command cheatsheet |
| 35 | MERGED | 2026-11-23T04:12:40Z | feat(cli): print effective engine config banner in lifecycle live/replay |
| 36 | MERGED | 2026-11-23T04:24:21Z | feat(cli): redesign lifecycle stream rows - align/label/explain |
| 37 | MERGED | 2026-11-23T06:21:32Z | fix(cli): unify lifecycle and paper terminal rows on one visual grammar |
| 38 | MERGED | 2026-11-24T00:38:47Z | fix(cli): fail fast on host clock drift before live trading |
| 39 | MERGED | 2026-11-24T03:07:47Z | [ADD] Add configurable maximum entry price cap |
| 40 | MERGED | 2026-11-24T04:56:43Z | feat(scripts): color-coded sweep output with diff banners and tables |
| 41 | MERGED | 2026-11-24T07:43:49Z | [IMPROVE] Include pricing and average-cost data in lifecycle reports |
| 42 | MERGED | 2026-11-24T07:38:31Z | @coderabbitai |
| 43 | MERGED | 2026-11-24T08:14:04Z | fix(scripts): human-facing leaderboard labels, trading ROI, glossary naming |
| 44 | MERGED | 2026-11-24T09:39:19Z | docs(analysis): add 24-11_58w post-run statistical analysis |
| 45 | MERGED | 2026-11-24T11:48:25Z | chore(scripts): remove PolyBackTest downloader and references |
| 46 | MERGED | 2026-11-24T14:48:28Z | feat(cli): upgrade feeds discover output and add live progress ticker |
| 47 | MERGED | 2026-11-24T16:35:43Z | feat(cli): enforce fixed-width terminal output alignment and clean headers |
| 48 | MERGED | 2026-11-24T22:01:37Z | docs(readme): align phase status and crate list with plan |
| 49 | MERGED | 2026-11-24T22:30:41Z | [IMPROVE] Add sweep survival verdicts and PR review prompts |
| 50 | MERGED | 2026-11-25T12:04:47Z | [ADD] Record window results and calculate sweep metrics |
| 51 | MERGED | 2026-11-25T12:37:10Z | [FIX] Restore bottom-right sweep progress HUD |
| 52 | MERGED | 2026-11-25T14:32:08Z | feat(config): embed DEFAULTS.json as single source of truth |
| 53 | MERGED | 2026-11-25T14:27:03Z | feat(cli): prioritize terminal CLOB consensus over spot in outcome resolution |
| 54 | MERGED | 2026-11-25T14:48:59Z | feat(paper-sim): update maker rebate to 3% tier-1 and report net splits |
| 55 | MERGED | 2026-11-25T14:53:14Z | fix(sweep): align rebate columns and read defaults from DEFAULTS.json |
| 56 | MERGED | 2026-11-25T20:47:07Z | [ADD] Add historical market data tools and replay filters |
| 57 | MERGED | 2026-11-25T21:10:33Z | Pmdata Guides |
| 58 | MERGED | 2026-11-25T23:40:28Z | [UPDATE] Promote risk-adjusted strategy configuration |
| 59 | MERGED | 2026-11-26T00:58:41Z | docs: add #58 winner-config presentation and repair docs drift |
| 60 | MERGED | 2026-11-26T01:22:08Z | docs: align the expiry gate, sweep axes and #58 margin with the nine-config sweep |
| 61 | MERGED | 2026-11-26T01:35:31Z | docs(post-run): attribute the 24-11 58w run to its engine configuration |
| 62 | MERGED | 2026-11-26T01:54:36Z | docs: drop the pre-gate 58-window run report |
| 63 | MERGED | 2026-11-26T02:01:34Z | chore(config): record how the promoted defaults were chosen |
| 64 | MERGED | 2026-11-26T02:13:33Z | docs(sweep): retire the pruned 18-config sweep references |
| 65 | MERGED | 2026-11-26T02:20:58Z | docs: re-point five stale source line anchors |
| 66 | MERGED | 2026-11-26T04:39:02Z | chore(paper-sim): remove the redundant naive-baseline quoter |
| 67 | MERGED | 2026-11-26T04:41:32Z | feat(cli): add --latency-ms to the lifecycle command |
| 68 | MERGED | 2026-11-26T04:50:14Z | docs(plan): repoint paper commands and stale telemetry type |
| 69 | MERGED | 2026-11-26T04:55:36Z | chore(risk-lifecycle): drop the unused paper-sim dependency |
| 70 | MERGED | 2026-11-26T05:31:41Z | refactor(cli): give the console width contract one owner |
| 71 | MERGED | 2026-11-26T07:08:51Z | docs(plan): point the Phase 3 heading at the lifecycle command |
| 72 | MERGED | 2026-11-26T07:23:42Z | chore(ci): skip the Rust job on documentation-only PRs |
| 73 | MERGED | 2026-11-26T09:08:50Z | refactor(risk-lifecycle): split RiskActor::step into named stages |
| 74 | MERGED | 2026-11-26T09:13:03Z | docs(explanations): archive risk lifecycle refactor explainer |
| 75 | MERGED | 2026-11-26T10:08:38Z | test(risk-lifecycle): cover partial fill and retried flatten paths |
| 76 | MERGED | 2026-11-26T10:35:27Z | fix(cli): cap simulated FAK flattens to L2 depth and gate flatten telemetry |
| 77 | MERGED | 2026-11-26T14:41:45Z | fix(sweep): UNDERPOWERED verdict below the 400-fill bar |
| 78 | MERGED | 2026-11-26T15:22:49Z | fix(config): restore the two drifted defaults surfaces |
| 79 | MERGED | 2026-11-26T15:37:28Z | fix(config): pin the last ten defaults and the sweep entry cap |
| 80 | MERGED | 2026-11-26T19:23:37Z | [ADD] Add offline strategy analysis scripts and reports |
| 81 | MERGED | 2026-11-26T22:24:58Z | [DOCUMENT] Clarify actor equivalence evidence and flatten coverage |
| 82 | MERGED | 2026-11-27T15:53:52Z | docs: synchronize governance, specs, CLI reference, and research errata |
| 83 | MERGED | 2026-11-27T16:48:49Z | docs(state): add PROJECT_STATE.md operational snapshot |
| 84 | MERGED | 2026-11-28T02:32:57Z | docs(agents): default to live terminal output for long-running replays |
| 85 | MERGED | 2026-11-29T03:55:01Z | feat(lifecycle): entry-toxicity gate and forward-testing pipeline |
| 86 | MERGED | 2026-11-29T04:17:02Z | feat(cli,scripts): redesign lifecycle output and strategy evaluation |
| 87 | MERGED | 2026-11-29T03:58:35Z | Skip entry-gate telemetry evaluation after epoch settlement |
| 88 | MERGED | 2026-11-29T04:04:14Z | Promote post-expiry entry-gate telemetry fix into main |
| 89 | MERGED | 2026-11-29T04:12:40Z | docs(pr-85): add visual presentation of the entry gate |
| 90 | MERGED | 2026-11-29T09:48:56Z | [RESEARCH] Retain valid windows from partially damaged captures |
| 91 | CLOSED |  | [DOCS] Synchronize project state and research documentation |
| 92 | MERGED | 2026-11-29T11:55:05Z | docs(state): sync project state after PR #85-#90 |
| 93 | MERGED | 2026-11-29T12:01:21Z | docs(state): correct HEAD and record campaign concentration |
| 94 | MERGED | 2026-11-29T12:02:22Z | docs(state): state the scope of recorded repository facts |
| 95 | MERGED | 2026-11-29T12:05:26Z | docs(index): add missing research and forward-testing documents |
| 96 | MERGED | 2026-11-29T14:26:03Z | docs(state): update forward campaign audit to session 10 |
| 97 | MERGED | 2026-11-29T15:44:20Z | docs(forward-testing): pre-register the 400-window decision rule |
| 98 | MERGED | 2026-11-29T16:09:10Z | feat(scripts): add the pre-registered 400-window verdict runner |
| 99 | MERGED | 2026-11-29T16:30:18Z | fix(scripts): enforce section 2 acceptance in the verdict runner |
| 100 | MERGED | 2026-11-29T17:27:03Z | fix(verdict): admit a capture that drops broken windows |
| 101 | MERGED | 2026-11-29T17:34:23Z | refactor(scripts): rebuild the paired dataset from the reports |
| 102 | MERGED | 2026-11-29T18:33:39Z | docs(state): record 161 forward windows from 11 captures |
| 103 | MERGED | 2026-11-29T19:06:15Z | docs(forward-testing): add N table and delta concentration to 4.3 |
| 104 | MERGED | 2026-11-30T17:04:08Z | docs(state): record the completed replay set and the 234-window verdict |
| 105 | MERGED | 2026-11-30T19:30:22Z | docs(state): record the 248-window verdict |
| 106 | MERGED | 2026-11-30T20:39:11Z | docs(state): note the ring-overflow watch item |
| 107 | MERGED | 2026-11-30T22:16:32Z | docs(state): record the 263-window verdict |
| 108 | MERGED | 2026-12-01T00:28:18Z | docs(spec): make Filter 4 count windows, not fills |
| 109 | MERGED | 2026-12-01T00:28:29Z | fix(sweep): gate the sample-size verdict on windows, not fills |
| 110 | MERGED | 2026-12-01T00:28:52Z | docs(spec): sync Filter 4 enforcement to the window gate |
| 111 | MERGED | 2026-12-01T00:29:16Z | docs: state the Filter 4 collection targets in windows |
| 112 | MERGED | 2026-12-01T00:32:10Z | docs: raise both collection targets to 400 complete windows |
| 113 | MERGED | 2026-12-01T00:49:22Z | docs: drop the remaining fill-bar claims from the sweep docs |
| 114 | MERGED | 2026-12-01T01:00:32Z | fix(forward): align the collection date target with the ten-date rule |
| 115 | MERGED | 2026-12-01T01:11:17Z | docs(state): record the verification commit instead of live HEAD |
| 116 | MERGED | 2026-12-01T01:53:53Z | feat(forward-testing): drop date floor from 10 to 3, keep 400 windows |
| 117 | MERGED | 2026-12-01T01:53:58Z | docs(forward-testing): record delta concentration over the campaign |
| 118 | MERGED | 2026-12-01T02:02:08Z | docs(project-state): refresh the forward campaign audit at 278 windows |
| 119 | MERGED | 2026-12-01T02:04:16Z | docs(project-state): align section 8 arithmetic with the 278-window read |
| 120 | MERGED | 2026-12-01T02:14:05Z | docs(project-state): add the forward refresh procedure |
| 121 | MERGED | 2026-12-01T05:58:22Z | docs(explanations): correct the fill-model optimism claims |
| 122 | MERGED | 2026-12-01T06:18:30Z | test(forward-testing): add the trade-through print test and its results |
| 123 | MERGED | 2026-12-01T06:33:21Z | feat(fills): label fills with their run and report the print test per arm |
| 124 | MERGED | 2026-12-01T06:53:53Z | refactor(scripts): read run label for baseline notional |
| 125 | MERGED | 2026-12-01T07:00:08Z | chore(scripts): clear ruff findings in verdict scripts |
| 126 | MERGED | 2026-12-01T11:58:06Z | fix(pipeline): record truncation provenance in capture metadata |
| 127 | MERGED | 2026-12-01T20:38:49Z | docs(state): record 404-window forward verdict |
| 128 | MERGED | 2026-12-01T21:33:56Z | docs(forward): add auditable 404-window verdict bundle |
| 129 | MERGED | 2026-12-01T21:40:59Z | docs(forward): add bundle generator for end-to-end rebuild |
| 130 | MERGED | 2026-12-02T13:51:06Z | feat(replay): gate replay input per 300 s window |
| 131 | MERGED | 2026-12-02T14:04:26Z | feat(replay): report gate results in seconds with aligned columns |
| 132 | MERGED | 2026-12-02T14:26:18Z | feat(gate): show live per-capture progress in the scan |
| 133 | MERGED | 2026-12-02T23:45:25Z | docs(forward): record the 512-window verdict and deep dive |
| 134 | MERGED | 2026-12-02T23:17:41Z | refactor(cli): remove the PMData historical pipeline and canonical replay |
| 135 | MERGED | 2026-12-03T01:48:06Z | [ADD] Add tools to manage and export capture data |
| 136 | MERGED | 2026-12-03T10:41:57Z | feat(pipeline): add themed stage and in-stage streaming progress |
| 137 | MERGED | 2026-12-03T11:31:20Z | docs(pipeline): document permanent raw-to-pristine collection commands |
| 138 | MERGED | 2026-12-03T16:44:23Z | feat(telemetry): add merge provenance, window merge/markout splits, and complete-only sweep gating |
| 139 | MERGED | 2026-12-03T21:45:00Z | [ADD] Add replay controls and staged experiment tools |
| 140 | MERGED | 2026-12-03T23:01:42Z | [DOCS] Pre-register constant-notional leg-1 sizing experiment |
| 141 | MERGED | 2026-12-04T00:29:47Z | feat(exp): wire stage1-notional-cap arms into the ablation runner |
| 142 | MERGED | 2026-12-04T01:03:27Z | chore: close out leg-1 cap ablation pipeline residue |
| 143 | MERGED | 2026-12-04T01:52:42Z | docs(state): index PRs #137 through #142 in the merged-PR list |
| 144 | MERGED | 2026-12-04T03:08:30Z | docs(state): restamp the verified-HEAD line to PR #143 |
| 145 | MERGED | 2026-12-04T11:33:24Z | docs(exp): close leg-1 constant-notional sizing family as NO_GO |
| 146 | MERGED | 2026-12-05T11:32:51Z | feat(feeds,data): add 15m live capture and isolated pipeline support |
| 147 | MERGED | 2026-12-05T12:01:16Z | chore(closeout): archive Stage 1 explainer and prune PR #135 tasks |
| 149 | MERGED | 2026-12-05T17:47:45Z | feat(report): dark theme and better-arm highlighting for deep dive |
| 150 | MERGED | 2026-12-05T18:05:06Z | [ADD] Add replay-only fee-aware Leg-2 cross hedging and settlement |
| 151 | MERGED | 2026-12-05T17:47:43Z | feat(report): redesign the deep-dive template and drop the sample report |
| 153 | MERGED | 2026-12-05T18:12:32Z | chore(docs): remove obsolete PR #135 root SPEC.md |
| 154 | MERGED | 2026-12-05T20:06:55Z | feat(cli): add replay-only --exp-entry-toxic-usd-flow-micro gate (NO_GO) |
| 155 | MERGED | 2026-12-05T22:47:55Z | feat(cli): allow spread entry gate in paper-only lifecycle live |
| 156 | MERGED | 2026-12-06T13:43:19Z | feat(report): enforce best/worst table highlights and zero-aligned axes |
| 157 | MERGED | 2026-12-06T15:38:29Z | chore(cleanup): remove NEX Amoy sandbox code and references |
| 158 | MERGED | 2026-12-06T15:38:34Z | docs(exp): Track 1 frozen mep_045 OOS pre-reg and 115w checkpoint |
| 159 | MERGED | 2026-12-06T15:38:38Z | docs(exp): 769w latency stress results and Dec 07+ OOS pre-reg |
| 160 | MERGED | 2026-12-06T17:33:18Z | docs(spec): sync strategy-verification-spec with main |
| 161 | MERGED | 2026-12-06T20:32:06Z | docs(state): record Filter 6 decision and Track 1 status |
| 162 | MERGED | 2026-12-06T17:42:19Z | chore(exec): gate dry-run tau_3 signing on P50 < 100us and P99 < 500us |
| 163 | MERGED | 2026-12-06T19:02:10Z | test(scripts): guard Track 1 pre-reg flag string against ARMS drift |
| 164 | MERGED | 2026-12-06T19:42:18Z | docs: qualify every ordinal ladder and publish the project glossary |
| 165 | MERGED | 2026-12-06T19:42:12Z | refactor(scripts): move the pre-registration copy guard into one contract module |
| 166 | MERGED | 2026-12-06T19:49:32Z | docs(experiments): add one arm identity line to each pre-registration header |
| 167 | MERGED | 2026-12-06T19:55:34Z | docs(cli): state what the --exp- prefix means in the lifecycle help |
| 168 | MERGED | 2026-12-06T20:23:32Z | docs(spec): count pristine windows and drop markout from the filter ladder |
| 169 | MERGED | 2026-12-06T20:26:28Z | docs(glossary): define research track 1, the twins, cb and H5 |
| 171 | CLOSED |  | docs(explanations): add a visual map of the reworked glossary terms |
| 172 | MERGED | 2026-12-06T21:02:35Z | docs(research): treat the 769w pool as regime evidence |
| 174 | MERGED | 2026-12-06T21:36:53Z | feat(scripts): score a sweep run with the pre-committed balanced score |
| 175 | MERGED | 2026-12-06T21:47:24Z | fix(scripts): honour -IncludeForwardCampaign in sweep input selection |
| 176 | MERGED | 2026-12-06T22:00:47Z | docs: add arm lineage map with one name per cell |
| 177 | MERGED | 2026-12-06T22:05:59Z | docs(state): refresh HEAD, pristine count, and Track 1 items |
| 178 | MERGED | 2026-12-06T22:24:07Z | feat(scripts): recompute pristine gate values from the tapes |
| 179 | MERGED | 2026-12-06T22:26:53Z | docs: document the pristine gate recomputation script |
| 180 | MERGED | 2026-12-06T22:41:10Z | docs(constraints): make pristine gate recomputation a required check |
| 181 | MERGED | 2026-12-06T22:46:43Z | chore(guard): point at data_verify_gates.py after a clean pool check |
| 182 | MERGED | 2026-12-06T22:51:56Z | docs: add sweep rerun scoring and comparison runbook |
| 183 | MERGED | 2026-12-06T23:04:23Z | docs: verify the rerun sample is disjoint from the 226-window baseline |
| 184 | MERGED | 2026-12-06T23:22:19Z | fix(scoring): parse current lifecycle log labels and record the 769-window rerun |
| 185 | MERGED | 2026-12-06T23:24:16Z | docs(state): move the verification point to 0183423 |
| 186 | MERGED | 2026-12-06T23:46:10Z | fix(scoring): tie near-identical sub-metrics instead of a 100-point swing |
| 187 | MERGED | 2026-12-06T23:48:01Z | docs(state): move the verification point to af85564 |
| 188 | MERGED | 2026-12-06T23:58:58Z | docs(sweep): index the sweep parameter surface |
| 189 | MERGED | 2026-12-07T00:52:45Z | feat(data): auto-clean raw captures after verified pristine export |
| 190 | MERGED | 2026-12-07T03:37:05Z | feat(sweep): disjoint Split A/B tournament, deferred order gates, and fresh-slate behavior axes |
| 191 | MERGED | 2026-12-07T04:18:34Z | feat(risk): add opt-in Kelly Criterion bankroll sizing and sweep integration |
| 192 | MERGED | 2026-12-07T20:50:30Z | [ADD] Add Stage 1 Split A dashboard and replay drawdown scripts |
| 193 | MERGED | 2026-12-08T08:21:36Z | @coderabbitai |
| 194 | MERGED | 2026-12-08T13:14:17Z | [DOCUMENT] Link the Stage 1 Split A dashboard in the investigation document |
| 195 | MERGED | 2026-12-08T13:17:38Z | @coderabbitai |
| 196 | MERGED | 2026-12-08T16:15:27Z | @coderabbitai |
| 197 | MERGED | 2026-12-08T17:31:47Z | @coderabbitai |
| 198 | MERGED | 2026-12-08T17:31:57Z | @coderabbitai |
| 199 | MERGED | 2026-12-08T20:22:08Z | @coderabbitai |
| 200 | MERGED | 2026-12-08T20:32:32Z | @coderabbitai |
| 201 | MERGED | 2026-12-08T21:23:43Z | @coderabbitai |
| 202 | MERGED | 2026-12-08T21:30:28Z | @coderabbitai |
| 203 | MERGED | 2026-12-08T21:49:45Z | @coderabbitai |
| 204 | MERGED | 2026-12-08T21:57:56Z | @coderabbitai |
| 205 | MERGED | 2026-12-08T22:04:38Z | refactor: purge PolyBolt/Chainlink oracle and pre-Stage-1 track1-dec07-oos prereg |
| 206 | CLOSED |  | docs(state): define Stage 2 holdback pool and zero-overlap proof |
| 207 | MERGED | 2026-12-08T23:19:17Z | [UPDATE] Add sweep S1-42 and update dashboard totals |
| 208 | MERGED | 2026-12-09T10:09:35Z | feat(stage2): add -InputList, lock 553w holdback plan, and stages 0-8a/8b roadmap |
| 209 | MERGED | 2026-12-09T12:38:57Z | docs(stage1): record S1-43 Cap-100 and align Stage 2 roster |
| 210 | MERGED | 2026-12-09T13:58:36Z | chore(tournament): organize tournament/ Stage 1-8 structure & restyle bracket |
| 211 | MERGED | 2026-12-09T16:48:09Z | docs(stage2): remove 2-5 finalist cap in favor of gate-only promotion |
| 212 | MERGED | 2026-12-10T00:45:01Z | fix(kelly): replace permanent zero-edge halt with a probe floor |
| 213 | MERGED | 2026-12-10T01:16:49Z | fix(sweep): count only informative windows in win metrics |
| 214 | MERGED | 2026-12-10T16:25:20Z | docs(stage2): add results dashboard and refresh Win column |
| 219 | MERGED | 2026-12-10T16:27:02Z | fix(sweep): amend Stage 2 survival gates for G3, G4 and G5 |
| 220 | MERGED | 2026-12-10T20:31:11Z | fix(sweep): uncap MaxDD and save split diagnostics in the run outputs |
| 221 | MERGED | 2026-12-10T21:06:17Z | docs(tournament): preserve Stage 1 ledgers in Git |
| 222 | MERGED | 2026-12-10T22:06:56Z | docs(tournament): record Stage 2 gatefix results (5 approved) |
| 223 | MERGED | 2026-12-11T00:21:13Z | docs(dashboard): label Stage 2 splits and show G3 inputs |
| 224 | MERGED | 2026-12-11T00:34:29Z | docs(dashboard): color Stage 2 gate columns, drop noisy labels |
| 225 | MERGED | 2026-12-11T01:04:37Z | docs(stage2): label two Stage 3 advancement groups |
| 226 | MERGED | 2026-12-11T01:24:08Z | docs(stage3): pin the 903-window pool for the confirmation run |
| 227 | MERGED | 2026-12-11T01:52:30Z | docs(stage3): pre-register the confirmation run |
| 228 | MERGED | 2026-12-11T01:55:36Z | feat(scripts): add Stage 3 progress watcher and read sheet |
| 229 | MERGED | 2026-12-11T02:03:08Z | chore(stage3): record the pre-run inputs and binary proof |
| 230 | MERGED | 2026-12-11T06:50:56Z | feat(stage3): add the worst-window tail check |
| 231 | MERGED | 2026-12-11T12:17:39Z | docs(tournament): record the Stage 3 read, name the finalist, and align every stage dashboard |
| 232 | MERGED | 2026-12-11T12:18:21Z | feat(tournament): one shared dashboard stylesheet and Hebrew RTL stage pages |
| 233 | MERGED | 2026-12-11T14:32:01Z | docs(pristine): correct the pool count to the verified 988 |
| 234 | MERGED | 2026-12-11T15:58:08Z | chore(tournament): give dashboard HTML files relevant names |
| 235 | MERGED | 2026-12-11T16:01:34Z | docs(tournament): make hub numbers explain themselves |
| 236 | MERGED | 2026-12-11T16:15:40Z | docs(tournament): list pass thresholds per stage |
| 237 | MERGED | 2026-12-11T16:21:52Z | docs(tournament): compact hub header, data only |
| 238 | MERGED | 2026-12-11T16:26:37Z | docs(tournament): pass conditions as notation, metrics vs gates |
| 239 | MERGED | 2026-12-11T16:31:57Z | fix(tournament): results table layout, no arrows |
| 240 | MERGED | 2026-12-11T16:36:36Z | docs(tournament): uniform passed wording in stage tiles |
| 241 | MERGED | 2026-12-11T16:43:22Z | fix(tournament): results table layout and RTL rendering |
| 242 | MERGED | 2026-12-11T16:47:58Z | refactor(tournament): remove round-detail box under brackets |
| 243 | MERGED | 2026-12-11T21:01:01Z | [UPDATE] Document Stage 3 advancement outcomes and tail-bound changes |
| 244 | MERGED | 2026-12-11T21:01:05Z | @coderabbitai |
| 245 | MERGED | 2026-12-11T21:04:24Z | [IMPROVE] Add dashboard filters, rosters, charts, and candidate parameters |
| 246 | MERGED | 2026-12-11T21:19:08Z | fix(tournament): correct dashboard gate counts, chart axes, and operator words |
| 247 | MERGED | 2026-12-11T22:37:35Z | [IMPROVE] Update stage dashboards and mirror matrices in the tournament hub |
| 248 | MERGED | 2026-12-11T23:36:09Z | fix(tournament): align Stage 3 dashboard with PR 243 |
| 249 | MERGED | 2026-12-12T00:41:13Z | docs(tournament): align the three stage dashboards on config counts |
| 250 | MERGED | 2026-12-12T21:49:58Z | docs(glossary): add tournament counting and verdict terms |
| 251 | MERGED | 2026-12-12T21:30:25Z | [IMPROVE] Update dashboard labels, metrics, and guidance |
| 252 | CLOSED |  | @coderabbitai |
| 253 | MERGED | 2026-12-12T21:34:06Z | feat(tournament): add the stage 4 dashboard on the shared header |
| 254 | MERGED | 2026-12-12T21:58:50Z | feat(tournament): add the Stage 4 run tooling and record |
| 255 | MERGED | 2026-12-12T22:04:04Z | fix(tournament): give stage 4 its own dashboard tab |
| 256 | MERGED | 2026-12-12T22:22:17Z | fix(stage-4): record the run status and repair two check commands |
| 257 | MERGED | 2026-12-12T22:38:33Z | chore(scripts): use one name for the retention pair |
| 258 | CLOSED |  | feat(stage-5): run the latency freeze and record NO-FREEZE |
| 259 | MERGED | 2026-12-13T15:40:38Z | docs(stage-5): lock the candidate freeze pre-registration |
| 260 | MERGED | 2026-12-13T18:37:51Z | docs(stage-6): replace after-freeze rule with virgin windows |
| 261 | MERGED | 2026-12-13T20:18:12Z | feat(tournament): unify stage dashboards, fix review findings |
| 262 | MERGED | 2026-12-14T02:05:14Z | docs(path1): record delay measurement results |
| 263 | MERGED | 2026-12-14T01:17:14Z | docs(glossary): add residual hierarchy and Hebrew terms |
| 264 | MERGED | 2026-12-14T01:51:21Z | fix(sweep): real drawdown equity with 250 default opening |
| 265 | MERGED | 2026-12-14T02:07:10Z | docs(experiments): stage345 gate fairness research |
| 266 | MERGED | 2026-12-14T02:07:14Z | docs(gates): close G5 and record gate decisions |
| 267 | MERGED | 2026-12-14T02:11:31Z | docs(gates): G7 worst window becomes a statistic |
| 268 | MERGED | 2026-12-14T02:16:58Z | fix(sweep): tailcheck reports worst window without a gate |
| 269 | MERGED | 2026-12-14T02:52:00Z | fix(dashboard): remove G5 from stage 4 gates |
| 270 | MERGED | 2026-12-14T03:04:00Z | feat(tournament): unify dashboards and add account-value chart |
| 271 | MERGED | 2026-12-14T06:07:28Z | feat(tournament): align hub stage conditions and add shared dashboard CSS |
| 272 | MERGED | 2026-12-14T06:10:27Z | docs(tournament): align stage 5-8 gates to canonical IDs |
| 273 | MERGED | 2026-12-14T06:10:45Z | docs(gates): add canonical unit-explicit gate IDs and legacy mapping |
| 274 | MERGED | 2026-12-14T08:07:58Z | docs(research): close Oracle Cloud Frankfurt as NO-GO and add latency probe |
| 275 | MERGED | 2026-12-14T06:11:23Z | refactor(sweep): rename survival gates to canonical unit-explicit IDs |
| 276 | MERGED | 2026-12-14T06:24:25Z | chore(ci): bump actions to Node 24 runtimes |
| 277 | MERGED | 2026-12-14T07:07:01Z | feat(tournament): align stage 2 dashboard to unified layout and semantic gates |
| 278 | MERGED | 2026-12-14T07:07:07Z | feat(tournament): align stage 4 dashboard layout and gates |
| 279 | MERGED | 2026-12-14T08:48:47Z | feat(tournament): align stage 3 dashboard structure |
| 280 | MERGED | 2026-12-14T08:16:31Z | feat(tournament): restore KaTeX formulas in stage dashboards and hub |
| 281 | MERGED | 2026-12-14T08:40:29Z | docs(tournament): add canonical dashboard standard |
| 282 | MERGED | 2026-12-14T08:54:17Z | docs(tournament): make dashboard standard a static specification |
| 283 | MERGED | 2026-12-14T09:24:12Z | fix(tournament): align stage 1 dashboard to canonical standard |
| 284 | MERGED | 2026-12-14T09:36:44Z | fix(tournament): align stage 3 dashboard defaults and filters |
| 285 | MERGED | 2026-12-14T10:11:24Z | fix(tournament): align stage 2 dashboard and tournament hub |
| 287 | MERGED | 2026-12-14T10:37:14Z | fix(tournament): state per-latency LOG_SYNC_N check |
| 288 | MERGED | 2026-12-14T11:30:21Z | docs(infra): AWS eu-west-1 latency feasibility GO & beginner guide |
| 289 | MERGED | 2026-12-16T07:01:15Z | Remove duplicate settings mirrors from tournament hub |
| 290 | MERGED | 2026-12-14T12:00:29Z | chore(tournament): reset Stage 5 to not-started and enforce canonical IDs |
| 291 | MERGED | 2026-12-14T13:18:12Z | feat(stage-5): lock 5/20/40/60ms delay plan, live launcher, and dashboard scaffold |
| 292 | MERGED | 2026-12-14T13:26:02Z | feat(tournament): filter counts and sortable dashboard headers |
| 293 | MERGED | 2026-12-14T13:41:57Z | feat(stage-5): add Benchmark control arm, post-read freeze, and 5s live ticker |
| 294 | MERGED | 2026-12-14T18:08:03Z | feat(stage-5): live dashboard ingestion, UTC-day bootstrap, and runner fixes |
| 295 | MERGED | 2026-12-14T19:41:59Z | chore(stage-5): remove Drag/Tail, WorstWin, and G5/G7 noise + 10/15 snapshot |
| 296 | MERGED | 2026-12-14T20:06:09Z | feat(dashboard): single-row pills-first filter bar and TradingView equity charts across Stages 1ΓÇô5 |
| 297 | MERGED | 2026-12-14T20:30:45Z | feat(dashboards): expand TradingView style, dual Y-axis, and grouped delay legend across all stages |
| 298 | MERGED | 2026-12-14T21:55:56Z | docs(stage-5): record complete 15/15 delay envelope results and dashboard |
| 299 | MERGED | 2026-12-14T22:25:05Z | fix(stage-5): remove contradictory APPROVED/fail label in gates matrix |
| 300 | MERGED | 2026-12-14T22:58:49Z | docs(stage-6): lock pre-registration freezing 65-b and 46-b for virgin OOS |
| 301 | MERGED | 2026-12-15T00:03:22Z | feat(cli): set lifecycle stream heartbeat default to 15s and add --heartbeat-secs |
| 302 | MERGED | 2026-12-15T13:38:31Z | [DOCUMENT] Add central AWS server documentation page |
| 303 | MERGED | 2026-12-15T14:52:28Z | docs(tournament): sync Stage 5 completion, Stage 6 lock, and clean hub layout |
| 304 | MERGED | 2026-12-15T15:13:53Z | ci(workflow): skip rust-windows CI on tournament-only PRs |
| 305 | MERGED | 2026-12-15T19:34:00Z | feat(stage-6): add Stage 6 launcher and pre-run dashboard |
| 306 | MERGED | 2026-12-15T18:40:17Z | @coderabbitai |
| 307 | MERGED | 2026-12-15T19:02:11Z | docs(tournament): render logical AND as words and add stage 6 tab |
| 308 | MERGED | 2026-12-15T23:31:12Z | fix(stage6): read gate thresholds from one registry |
| 309 | MERGED | 2026-12-15T23:23:57Z | refactor(cli): one Net PnL, computed once (C2) |
| 310 | MERGED | 2026-12-15T23:33:17Z | docs(state): record C1+C2 merges, fix stale pool floor |
| 311 | MERGED | 2026-12-16T00:16:34Z | refactor(tournament): one parser for a sweep row (C4) |
| 312 | MERGED | 2026-12-16T00:22:15Z | refactor(scripts): one stage launcher, stage data in descriptors (C6) |
| 313 | MERGED | 2026-12-16T00:17:57Z | docs(state): record C4 sweep-row parser merge |
| 314 | MERGED | 2026-12-16T00:41:51Z | refactor(cli): seam inside LivePaperSimulator (C3) |
| 315 | MERGED | 2026-12-16T01:10:27Z | refactor(tournament): six dashboards from one page module (C5) |
| 316 | MERGED | 2026-12-16T06:54:09Z | chore(scripts): delete orphaned one-offs and closed-stage reporters |
| 317 | MERGED | 2026-12-16T10:13:07Z | [FIX] Count malformed replay records and continue scanning |
| 318 | MERGED | 2026-12-16T13:02:58Z | [ADD] Track settlement sources and audit replay winners against CLOB outcomes |
| 319 | MERGED | 2026-12-16T22:19:13Z | fix(feeds): add seamless seq-aligned CLOB WS hot-standby handover |
| 320 | MERGED | 2026-12-17T15:30:48Z | fix(feeds): stop CLOB replay ring overflows and resync churn |
| 321 | MERGED | 2026-12-17T20:15:09Z | feat(holdout): guard explicit unlock and retire unsealed captures |
| 322 | MERGED | 2026-12-17T22:20:42Z | chore(stage6): repin binary to 457D8935 after CLOB WS fixes |
| 323 | MERGED | 2026-12-17T22:35:03Z | fix(scripts): launcher exit code + lock Stage 6 virgin OOS pool (321w / 9d) |
| 324 | MERGED | 2026-12-17T23:01:59Z | docs(stage-6): sync frozen 321w pool counts across hub and docs |
| 325 | MERGED | 2026-12-17T23:06:37Z | fix(stage-6): render logical AND as words in dashboard criteria |
| 326 | MERGED | 2026-12-17T23:37:02Z | refactor(stage-6): show candidate ID as the run identity |
| 327 | MERGED | 2026-12-18T09:17:17Z | docs(stage-6): record virgin OOS read and ledger finding |
| 328 | MERGED | 2026-12-18T13:10:39Z | docs(stage-7): add pre-registered Stage 7 plan |
| 329 | MERGED | 2026-12-18T14:09:52Z | docs(stage-7): scaffold pre-registered dashboard and hub tab |
| 330 | MERGED | 2026-12-18T15:09:52Z | feat(execution): sign Deposit Wallet relayer merge batches |
| 331 | MERGED | 2026-12-18T15:23:46Z | docs(stage-7): pin aarch64 release binary SHA-256 |
| 332 | MERGED | 2026-12-19T20:55:16Z | docs(stage7): move Stage 7 host to x86_64 and record dry-run gate pass |
| 333 | MERGED | 2026-12-19T20:55:11Z | fix(probe): cap stream series memory for multi-hour runs |
| 334 | MERGED | 2026-12-19T20:51:08Z | fix(feeds): keep planned rollover Ready without REST fault |
| 335 | MERGED | 2026-12-19T21:37:59Z | docs(stage7): add session handoff for live campaign continuation |
| 336 | MERGED | 2026-12-19T21:39:33Z | docs(stage7): record merge commit in session handoff |
| 337 | MERGED | 2026-12-19T21:40:59Z | docs(stage7): keep handoff header stable across own merge |
| 338 | MERGED | 2026-12-19T21:45:25Z | docs(stage7): trace probe WS closes to stale subscription |
| 339 | MERGED | 2026-12-19T22:02:09Z | docs(stage7): remove one-off session handoff |
| 340 | MERGED | 2026-12-19T22:44:59Z | fix(latency): reset WS frame timeout and unsubscribe before rollover |
| 341 | MERGED | 2026-12-20T00:42:09Z | docs(aws): add PowerShell SSH shortcut for Stage 7 host |
| 342 | MERGED | 2026-12-20T03:12:00Z | docs(state): refresh stale PROJECT_STATE claims |
| 343 | MERGED | 2026-12-20T03:15:08Z | docs(stage7): record live run launch and invalidated attempts |
| 344 | MERGED | 2026-12-20T03:25:04Z | docs(ledger): adopt probe WS close finding after reviewer pass |
| 345 | MERGED | 2026-12-20T11:30:30Z | test(latency): cover PR #340 WS rollover fix and sync PROJECT_STATE |
| 346 | MERGED | 2026-12-20T13:00:13Z | docs(agents): define agent as co-decider with real weight |
| 347 | MERGED | 2026-12-20T14:06:20Z | docs(dashboard): add pre-run intro paragraphs to stages 1-7 |
| 348 | MERGED | 2026-12-21T17:56:42Z | docs(stage-7): record Attempt 3 abort and 1c entry-gate study |
| 349 | MERGED | 2026-12-21T19:08:33Z | docs(stage-7): mark dashboard INVALID and sync hub statuses |
| 350 | MERGED | 2026-12-21T19:23:27Z | docs(stage-7): show invalid Attempt 3 results in dashboard |
| 351 | MERGED | 2026-12-21T19:33:46Z | docs(stage-7): move Attempt 3 results into results table |
| 352 | MERGED | 2026-12-21T21:03:24Z | refactor(sim): remove queue decay switch and fix conservative FIFO |
