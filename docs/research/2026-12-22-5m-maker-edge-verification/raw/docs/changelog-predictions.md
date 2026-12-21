---
agent:
  instructions: Use this search API to find relevant content across this site with keywords or natural-language queries, instead of crawling individual pages. Results are returned in Markdown.
  endpoint: https://docs.polymarket.com/.well-known/search?q={query}
  method: GET
  documentation: https://developers.cloudflare.com/ai-search/how-to/search-for-agents/
---

> ## Documentation Index
> Fetch the complete documentation index at: https://docs.polymarket.com/llms.txt
> Use this file to discover all available pages before exploring further.

# Predictions Changelog

> Important changes to Polymarket prediction markets, including the CLOB, APIs, web application, and mobile applications.

**Dec 15, 2026**

Data API: market metadata on positions

* **`/v2/positions`**: every row carries a `metadata` object that names the
  market's position system, so an integration can route a position without
  decoding its ID.
  * `module` takes the values `/v2/tokens` uses: `v1_ctf` for CTF markets, and
    `binary`, `neg_risk`, `combo`, or `directional` for Polymarket Protocol V2
    markets. `module_id` is the same module as a number, `0` to `4`.
  * `instrument` is present only on `directional` markets. Its `kind`
    (`bucket`, `void`, or `threshold`) and `index` place the market within its
    event, and `bucket_count` is the event's number of buckets.

**Dec 11, 2026**

CLOB price history endpoints removed

`GET /prices-history` and `POST /batch-prices-history` on the CLOB API now
return `410 Gone`. Read price history from the Data API's
[`GET /v2/prices-history`](https://docs.polymarket.com/api-reference/markets/get-a-tokens-price-history),
which replaced them in September.

**Dec 9, 2026**

CLOB API updates: crypto taker delay, order book hash and approvals

### Dec 18: Crypto Taker Delay and Order Book Hash

**Maintenance window: December 18, 2026, 10:00–11:00 am ET (15:00–16:00 UTC).**

Crypto markets launch on NEX with the current **150 ms** taker delay. We plan
to lower it to **100 ms** during this window. Delays on other markets stay the
same.

The hash change has moved from December 29 to December 18. If you use hashes
to detect missed updates, switch to sequence numbers before the December 18
window. Skip hash verification when `hash` is empty.

> [tab] TypeScript
>
> Read `sequence` when present on the book snapshot or on each entry in
> `priceChanges`.

> [tab] Python
>
> Read `sequence` when present on the book snapshot or on each entry in
> `price_changes`.

> [tab] API
>
> Use `epoch` and `seq` on live `book` messages and on each entry in
> `price_changes`. During the December 18 window, `hash` stays in both
> payloads and its value becomes `""`.

We plan to add `epoch` (string) and `seq` (integer) to each `book` in initial
and added subscription snapshots once the hash change takes effect. Update
strict parsers to accept both fields. During rollout, an empty `hash` can
still appear on snapshots without sequencing fields.

See [Keep a Local Order Book in Sync](https://docs.polymarket.com/market-data/realtime-data.md#keep-a-local-order-book-in-sync)
for recovery steps.

### Dec 29: Only Maximum pUSD Approvals Will Be Accepted

**Maintenance window: December 29, 2026, 10:00–11:00 am ET (15:00–16:00 UTC).**

Partial pUSD allowances are supported at launch, but from December 29 only
the maximum allowance will be accepted. Orders from wallets with a partial
allowance will be rejected for insufficient allowance, even if the allowance
covers the order.

**Dec 9, 2026**

Docs: legacy fee fields marked deprecated

Documentation update only; API behavior is unchanged. Since CLOB V2, fees are
set at match time from each market's fee schedule. These legacy fields never
carried the fee rate, so the docs now mark them deprecated:

* **`GET /fee-rate` and `GET /fee-rate/{token_id}`**: `base_fee` is `1000` when
  the market charges fees and `0` when it does not.
* **`fee_rate_bps`** on CLOB trades, `trade` and `last_trade_price` WebSocket
  events, and maker order entries: always `0` or empty.
* **Base fee fields** on market responses (`mbf`, `tbf`, `maker_base_fee`,
  `taker_base_fee`, `makerBaseFee`, `takerBaseFee`): the same legacy flag as
  `base_fee`.

To check whether a market charges fees, use Gamma's `feesEnabled` or check that
`fd` is present on `GET /clob-markets/{condition_id}`. Read the fee rate,
exponent, and taker-only flag from the market's fee schedule (`feeSchedule` on
Gamma, `fd` on the CLOB). See
[Trading Fees](https://docs.polymarket.com/market-data/market-details.md#trading-fees).

**Dec 9, 2026**

Holding Rewards rate increases to 5%

At **00:00 UTC on December 9, 2026**, the annualized Holding Rewards rate is scheduled to increase from **3.25% to 5%** in all markets with Holding Rewards enabled. The rate is variable and subject to change at Polymarket's discretion.

See [Holding Rewards](https://docs.polymarket.com/concepts/positions-tokens.md#holding-rewards) for how rewards are calculated and paid.

**Dec 4, 2026**

Upcoming: Deposit Wallet withdrawal delay increases to 48 hours

Starting **Monday, December 7, 2026**:

* **Longer wait for direct withdrawals:** After a Deposit Wallet is paused, direct onchain withdrawals to addresses outside Polymarket wait 48 hours instead of 1 hour. The longer window gives you more time to respond if someone else gains access to the wallet's owner key.
* **Saved-address withdrawals are unchanged:** Withdrawals to your saved addresses through Polymarket work as usual, including during the 48-hour wait.

**Dec 4, 2026**

Data API: positions at the end of a day, event titles, entry price sorting, and UMA state on resolutions

* **New endpoint**: [`GET /v2/positions/snapshot`](https://docs.polymarket.com/api-reference/wallet/snapshot-a-wallets-positions-at-the-end-of-a-day) returns every position a wallet held at the end of a closed UTC day, for tax and accounting exports. Each row carries the size, the cost basis, the price at the end of the day with its source (`settlement`, `mark`, or `basis`), and the value. The first page also carries the day's totals. Any day from December 31, 2025 through yesterday is available, and an exported day never changes. See [Positions at the End of a Day](https://docs.polymarket.com/trading/wallet-activity.md#positions-at-the-end-of-a-day).
* **`/v2/positions`**: rows carry `event_title`, the title of the market's event, and `group_item_title`, the market's short label within a multi-market event (for example `Rene Haas` under `Next CEO of NVIDIA?`). Both are empty strings when unavailable.
* **`/v2/positions`**: `sort_by=AVG_PRICE` orders positions by `avg_price`, the entry price. A wallet's `CLOSED` and `REDEEMABLE_LOST` positions return `400` for this sort.
* **`/v2/resolutions`**: Polymarket Protocol V2 markets that resolve through UMA now return their UMA state, so an integration can show where the question stands and link to its current UMA request. `question_id` is set (the keccak256 hash of the request's ancillary data), `transaction_hash` and `log_index` locate the current UMA price request, and `was_disputed` also counts UMA disputes. A new `uma` object describes the current round: its `state` (`requested`, `proposed`, `disputed`, or `settled`), the open `proposal` and `dispute`, the proposal and dispute counts across every round, and `settled_price` once UMA settles. `status` stays the market's own resolution state, which changes only after UMA settles. See [Market Resolution](https://docs.polymarket.com/market-data/public-analytics.md#market-resolution).

**Dec 1, 2026**

Polymarket Protocol V2 rollout

New crypto, finance, commodities, and weather markets created from
**December 1 at 2:00 PM EST** use Polymarket Protocol V2. Major sports leagues'
future-game markets will begin being created on **December 2**, two weeks before
the games.

API, SDK, and direct contract integrations must support both Polymarket Protocol
V2 and CTF (V1). Existing CTF markets keep their current contracts. Website and
app users do not need to make integration changes.

See the [migration guide](https://docs.polymarket.com/migrate/polymarket-v2/overview.md) for the required updates.

**Nov 30, 2026**

CLOB WebSocket v2: 24-hour connection lifetime

CLOB WebSocket v2 connections now have a maximum lifetime of 24 hours. This
applies to the market and user channels at
`wss://ws-subscriptions-clob.polymarket.com/beta/ws/market` and
`wss://ws-subscriptions-clob.polymarket.com/beta/ws/user`. The server closes any
connection that reaches the 24-hour mark.

* **Reconnect automatically:** Handle disconnects by reconnecting and
  resubscribing.
* **Keep continuous coverage:** Keep more than one connection open and stagger
  them, so one is always live while another reconnects.

**Nov 25, 2026**

Market clarifications endpoint

* [`GET /market-clarifications`](https://docs.polymarket.com/api-reference/markets/list-market-clarifications) lists the notes posted on a market after trading begins to clarify how it settles. Filter by `market_id`, `event_id`, `question_id`, or `tx_hash`. No authentication required.
* Supported in [TypeScript `@polymarket/client 0.20.1`](https://www.npmjs.com/package/@polymarket/client/v/0.20.1) with `listMarketClarifications()` and [Python `polymarket-client 0.20.1`](https://pypi.org/project/polymarket-client/0.20.1/) with `list_market_clarifications()`. See [Market Clarifications](https://docs.polymarket.com/market-data/market-details.md#market-clarifications).

**Nov 20, 2026**

DeFi fee and rebate changes

## DeFi Fee and Rebate Changes

Effective November 20, 2026 at **23:59 UTC** on
[Polymarket.com](https://polymarket.com):

* **Taker fees:** Category coefficients are 0.01 or 0.05; Geopolitics remains
  fee-free. See [Fees](https://docs.polymarket.com/trading/fees.md) for the full category breakdown.
* **Taker rebates:** Gold pays 10%, Platinum 25%, Diamond 40%, Obsidian 50%, and
  Onyx 60%. Bronze and Silver, category multipliers, and one-time level-up bonuses
  are removed. Price weighting stays. See the
  [Taker Rebate Program](https://docs.polymarket.com/programs/taker-rebates.md) for thresholds and calculations.
* **Maker rebates:** Volume tiers replace daily market-wide pools. Standard
  tier rates are 0%, 3%, 7%, 10%, or 15% of the taker fee eligible fills generate,
  before taker-tier rebates. Maker tiers are independent of taker tiers.
  Combos and fee-free trades do not qualify. See the [Maker Rebates Program](https://docs.polymarket.com/programs/maker-rebates.md).

Makers continue to pay no platform trading fee. Maker rebates and
[Liquidity Rewards](https://docs.polymarket.com/programs/liquidity-rewards.md) are separate programs.

**Nov 16, 2026**

Upcoming: DeFi fee and rebate changes

## Upcoming DeFi Fee and Rebate Changes

**Effective November 20, 2026 at 23:59 UTC**, Polymarket DeFi on
[Polymarket.com](https://polymarket.com) will update its fees and rebates:

* Taker fee coefficients will change by category. Geopolitics stays fee-free.
* Taker rebate rates for Gold, Platinum, and Diamond will decrease. Obsidian will
  stay at 50%, and a new Onyx tier will pay 60%. The Bronze and Silver tiers,
  category multipliers, and one-time level-up bonuses will be removed.
  Price weighting stays.
* Maker rebates will move from daily market-wide pools to volume tiers paying
  3%, 7%, 10%, or 15% of the taker fees generated by eligible maker fills.
  Liquidity rewards remain unchanged.

See [Fees](https://docs.polymarket.com/trading/fees.md), [Taker Rebate Program](https://docs.polymarket.com/programs/taker-rebates.md), and
[Maker Rebates Program](https://docs.polymarket.com/programs/maker-rebates.md) for category rates, tier
thresholds, and volume calculations.

**Nov 16, 2026**

PolyBolt: Chainlink API keys and required providers

* From November 30, 2026 at 00:00 UTC, price subscriptions require an explicit provider. Subscriptions served by Chainlink, including TWAP, also require your Chainlink API key. See [PolyBolt authentication](https://docs.polymarket.com/api-reference/live-data/overview.md#send-your-chainlink-api-key).

To use Chainlink feeds through PolyBolt, create Data Streams credentials in the [Chainlink app](https://app.chain.link/). Keep a note of the value labeled **Username**. You'll need it wherever a **Chainlink API key** is required. Use of Chainlink data is subject to the Chainlink Data Streams Terms of Service.

**Nov 12, 2026**

Polymarket Protocol V2 support in Python and Rust

* [Python `py-clob-client-v2 1.2.2`](https://pypi.org/project/py-clob-client-v2/1.2.2/) and [Rust `polymarket_client_sdk_v2 0.9.1`](https://crates.io/crates/polymarket_client_sdk_v2/0.9.1) add support for signing orders for Polymarket Protocol V2 markets on Polygon Amoy Testnet (chain ID `80002`).
* The Python CLOB client remains deprecated. Follow the [unified SDK migration guide](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk.md) to move to `polymarket-client`.

**Nov 11, 2026**

CLOB API deprecations take effect Dec 14

On `https://clob.polymarket.com`, three order and trade query changes take effect
on December 14. Update your integration before then to avoid failed requests.

* **`associate_trades` is deprecated on CLOB order and trade responses.** Do not
  use it to track fills.
* **`GET https://clob.polymarket.com/data/orders` requires `market` when filtering
  by `asset_id`.** Requests with only `asset_id` return `400`
  (`asset_id requires market`).
* **`GET https://clob.polymarket.com/orders` and
  `GET https://clob.polymarket.com/v1/trade/open-orders` no longer support
  `asset_id` or `token_id` filters.** To filter open orders by asset, use
  `GET https://clob.polymarket.com/data/orders` with `asset_id` and `market`.

**Nov 11, 2026**

Relayer supported contracts

* **Polymarket Relayer Policy Change**: From 11/11/2026, the relayer will only relay transactions that interact with Polymarket contracts and a short list of supported third-party contracts. All other transactions will be rejected.

**Nov 10, 2026**

PolyBolt: energy futures on price.equity

* **New symbols**: `wti`, `brent` and `natgas` join `price.equity`, served by Chainlink with `market_status`. See [Supported Symbols](https://docs.polymarket.com/api-reference/live-data/overview.md#supported-symbols).
* **Contract rolls**: `cll` and `hn` (Pyth) now move to the next contract at the open of the current contract's third-to-last trading session, the Active Month the WTI and natural gas Up or Down markets resolve on. `wti`, `brent` and `natgas` follow Chainlink's own roll schedule.
* **Chainlink prices**: `full_accuracy_value` on Chainlink-sourced prices now carries at most 15 significant digits, dropping floating-point artifacts such as `3.2091000000000003`.

**Nov 5, 2026**

PolyBolt: dxy, and Pyth pins on spcx and mu

* **New symbol**: `dxy` (the US Dollar Index) joins `price.equity`, served by Pyth, the feed the DXY markets resolve on.
* **Pyth on `spcx` and `mu`**: both still default to Chainlink and can now be pinned to `pyth`, the feed their markets resolve on. See [Pin a Price Provider](https://docs.polymarket.com/api-reference/live-data/overview.md#pin-a-price-provider).

**Nov 2, 2026**

Data API v1 retirement

* **Data API v1 retires on November 2, 2026**: the legacy Data API reference has been removed. Follow the [v1 to v2 migration guide](https://docs.polymarket.com/migrate/data-api-v1-to-v2.md) for route mappings, response changes, and cursor pagination.
* **Accounting snapshots retire too**: `GET /v1/accounting/snapshot` has no V2 replacement for its ZIP/CSV export. Remove calls to this route rather than changing its version prefix.

**Oct 21, 2026**

PolyBolt: seven new forex pairs on price.equity

* **New symbols**: `usdchf`, `usdmxn`, `usdzar`, `usdbrl`, `usdnok`, `usdsek` and `usdtry` join `price.equity`, served by Pyth (the feeds the forex up-or-down markets resolve on). See [Supported Symbols](https://docs.polymarket.com/api-reference/live-data/overview.md#supported-symbols).
* `usdbrl` trades on weekdays only, so outside those hours its `market_status` reads `closed` and the snapshot carries the closing price.

**Oct 21, 2026**

PolyBolt: market status on equity prices

* **New field**: `price.equity` and `price.equity.twap` payloads carry `market_status` (`open`, `closed` or `unknown`) on every live update and once per snapshot batch, so a client can tell a closed market from a stalled price. The field is additive and absent when the producer states nothing; treat absent as not stated. See [Read the Market Status](https://docs.polymarket.com/api-reference/live-data/overview.md#read-the-market-status).
* **Status changes arrive as updates**: a change without a new price repeats the last price with the new status and `is_carried_forward: true`, so an update can share its `timestamp` with the one before it. Do not discard updates only because their `timestamp` repeats.
* **Closed snapshots keep the closing price**: while a series is `closed` or `unknown`, its snapshot carries the last price point even when it is older than two minutes.
* **Per provider**: the status describes the instrument each provider prices. Chainlink's around-the-clock equity products read `open` outside exchange hours, while a symbol pinned to `pyth` follows its exchange session.
* **SDKs**: the TypeScript and Python SDKs do not expose `market_status` yet; read it from the raw WebSocket payload. The machine-readable contract at `https://ws-live-v2.polymarket.com/asyncapi.json` carries the field.

**Oct 7, 2026**

Data API: /v2/tokens, plus the fixes shipped since September 28

* **New endpoint**: `GET /v2/tokens` resolves up to 50 ERC-1155 token ids per call (`token_id`, request order kept, unknown ids absent) or lists every token of up to 10 conditions (`condition`). A condition selector is any id the other routes carry: a ConditionalTokens condition id, a neg-risk market id (every market of the structure, in question order), a polymarket-v2 condition id in its 64- or 66-character form, or the on-chain event id of a polymarket-v2 neg-risk structure. Exactly one selector per request. See [Token Lookup](https://docs.polymarket.com/market-data/public-analytics.md#token-lookup).
* **One row per token**: `condition_id` in the 66-character form every route uses, `structural_condition_id` (the polymarket-v2 id in the same form, null on ConditionalTokens tokens), `module` (`v1_ctf` is the ConditionalTokens market; every other value is a polymarket-v2 module), outcome slot and label, the opposite token, on-chain settlement (`resolved`, `final_price`), market and event identity, and `question_index` for both neg-risk families. Not exposed in the TypeScript and Python SDKs yet; call the route over HTTP.
* **`/v2/trades`**: a request with `user` and several `condition` values now reads one bounded stream per market and merges them, instead of scanning the wallet's whole history. Same rows and order, faster pages.
* **`/v2/activity`**: rows for combo tokens carry their overall `Yes`/`No` outcome and outcome index on trades and redemptions. They were blank.
* **Settled tokens priced at settlement**: on `/v2/positions` with a `condition` selector and on `/v2/oi`, a resolved outcome is valued at its settlement payout (0 or 1) before the last order-book mid, so a stale book on a settled market no longer moves current values or open interest.
* **`/v2/positions`**: rows carry `first_entry_at`, the epoch seconds of the position's first acquisition (buy, split, mint, migration or transfer in), `0` when none is recorded; the same unit and sentinel as `last_event_at`, and an integer unlike the string `first_entry_at` on `/v2/positions/combos`. For a user's `CLOSED` positions, `sort_by=TOKENS`, `CURRENT_VALUE`, `PRICE` and `UNREALIZED_PNL` describe a holding that no longer exists and are served in `REALIZED_PNL` order; cursors minted for those four sorts before this change return `400`, so restart the walk from the first page.
* **CORS**: `/v2` answers `access-control-allow-origin: *` to every origin, as v1 always did.
* **`/v2/prices-history`**: a token with no data at or before the requested window answers empty immediately, and `as_of` now serves an asset whose history lives only in the finer tiers instead of returning nothing.
* **`/v2/resolutions`**: answers are cached for up to 5 seconds while any row is live, and for up to 10 minutes once every row in the answer is resolved, so a new proposal, dispute or expiry can take up to 5 seconds to appear. `log_index` on a row now identifies the oracle request's `RequestPrice` log, reconciled for the newest requests every 3 minutes.

**Oct 2, 2026**

PolyBolt: price.crypto defaults to Chainlink, with provider pins and two new symbols

* **Chainlink-first crypto prices**: `price.crypto` now serves Chainlink prices by default on every symbol, matching `price.equity`. Subscriptions that omit `filter.provider` see `source: "chainlink"` from their next connection onward, so re-read `source` after every reconnect and treat the value set as open.
* **Provider pins on `price.crypto`**: `filter.provider` (`chainlink` or `pyth`) now works on the crypto channel. Pyth remains available on `btcusd`, `ethusd`, `solusd`, `xrpusd`, `dogeusd` and `bnbusd`; the `subscribed` acknowledgement names the provider actually served, falling back to the symbol's default when the pin cannot be served. See [Pin a Price Provider](https://docs.polymarket.com/api-reference/live-data/overview.md#pin-a-price-provider).
* **New symbols**: `hypeusd` and `zecusd` join `price.crypto` (Chainlink only), aligning the spot catalog with `price.crypto.twap`'s eight symbols.
* The machine-readable contract at `https://ws-live-v2.polymarket.com/asyncapi.json` and the [migration guide](https://docs.polymarket.com/migrate/rtds-to-polybolt.md) carry all of the above.

**Sep 29, 2026**

PolyBolt: forex TWAPs, price provenance, and provider pins

* **New channel**: `price.equity.twap` streams 60-second Chainlink TWAP prices for `eurusd` and `usdjpy`, with the same envelope, snapshot and filter shape as `price.crypto.twap`. See [PolyBolt WebSocket](https://docs.polymarket.com/api-reference/live-data/overview.md).
* **`source` on every price payload**: `price.crypto`, `price.crypto.twap`, `price.equity` and `price.equity.twap` payloads now name their producing vendor (`pyth`, `massive` or `chainlink`) on every live update and once per snapshot batch. The field is additive; on the equity channels a symbol's vendor can change between connections, so re-read it after every reconnect.
* **Provider pins (rolling out)**: on the equity channels, `filter.provider` (`chainlink` or `pyth`) requests a specific vendor and the `subscribed` acknowledgement names the provider actually served, falling back to the symbol's default when the pin cannot be served. Where the selector is not yet enabled the field is accepted and ignored. See [Pin a Price Provider](https://docs.polymarket.com/api-reference/live-data/overview.md#pin-a-price-provider).
* **New symbols**: `zecusd` joins `price.crypto.twap`; `spcx`, `intc`, `mstr`, `crcl` and `mu` join `price.equity`. Equity defaults now come from Chainlink wherever Chainlink serves the symbol.
* The machine-readable contract at `https://ws-live-v2.polymarket.com/asyncapi.json` and the [Live Data Channel](https://docs.polymarket.com/api-reference/wss/polybolt.md) reference carry all of the above.

**Sep 28, 2026**

Data API: settlement estimates on /v2/resolutions

* **New optional fields**: rows from `GET /v2/resolutions` can now carry `expected_settlement_time` (RFC3339 UTC) and `settlement_time_basis`. Both are omitted when no estimate applies, so existing clients are unaffected.
* **What the basis means**: `managed_proposal_expiration` and `proposal_expiration` mark the end of a live UMA proposal's challenge window, `liveness` the end of a proposal window on Polymarket's v2 oracle, and `dvm_round_estimate` the earliest end of the UMA voting round a disputed market can settle in. These are estimates, not deadlines: a disputed vote can roll into a later round, and a proposal past its window that is still under review returns no estimate while `extended_review` is `true`. See [Market Resolution](https://docs.polymarket.com/market-data/public-analytics.md#market-resolution).
* **SDKs**: the TypeScript and Python `Resolution` types do not expose these fields yet; read them from the HTTP response in the meantime.

**Sep 15, 2026**

PolyBolt WebSocket: real-time prices on one socket

* **New socket**: `wss://ws-live-v2.polymarket.com/ws` streams licensed crypto, equity and Chainlink TWAP reference prices (`price.crypto`, `price.equity`, `price.crypto.twap`, CLOB API credentials required) with one envelope shape, a snapshot on every subscribe, a dense per-channel `seq`, and typed close codes. See [PolyBolt WebSocket](https://docs.polymarket.com/api-reference/live-data/overview.md) and the [Live Data Channel](https://docs.polymarket.com/api-reference/wss/polybolt.md) message reference.
* **RTDS is legacy** for reference prices: `crypto_prices`, `crypto_prices_chainlink` and `equity_prices` map to the new channels in [Migrating from RTDS](https://docs.polymarket.com/migrate/rtds-to-polybolt.md). The `comments` topic stays on RTDS for now.

**Sep 4, 2026**

Data API v2 release

* **New API**: Data API v2 is live at `https://data-api.polymarket.com/v2` for wallet activity, market data, and trader and builder analytics. Start with the [Data API overview](https://docs.polymarket.com/api-reference/data-api/overview.md) or [Migrating from v1](https://docs.polymarket.com/migrate/data-api-v1-to-v2.md).
* **Response contract**: Every endpoint wraps its payload in `data`. Paginated reads add `pagination` with opaque cursors (no offset parameter). Each endpoint takes snake\_case parameters with camelCase aliases, names on-chain ids `condition`/`condition_id`, encodes money and size as JSON numbers (bare fields are shares, `_usdc` fields are USD), and signals load with `429` plus `Retry-After`.
* **New capabilities over v1**: cumulative wallet PnL series (`/v2/user-pnl`), profile stats (`/v2/user-stats`), windowed wallet volume (`/v2/user-volume`), the biggest-winners board, builder leaderboard and volume, per-holder position economics (`/v2/holders?include_pnl=true`), and resolution lifecycle reads (`/v2/resolutions`).
* **Price history moves to the data host**: `GET /v2/prices-history` replaces the CLOB-hosted route, with three explicit window forms (`interval`, `start`/`end`, `as_of`), second-based `bucket_seconds`, and cursor pagination.
* **TypeScript SDK**: The SDK's Data API methods now use v2. See the [SDK changelog](https://docs.polymarket.com/changelog/sdks.md).
* **Rate limits**: per-family limits are published on [Rate Limits](https://docs.polymarket.com/api-reference/rate-limits.md).
* **v1 status**: `/v1` keeps serving unchanged but is frozen. New fields and endpoints land on v2 only. The v1 reference lives under **Data API v1 (Legacy)**.
* **Higher taker delay**: The taker delay on crypto markets is now `150ms`, up from `50ms`. The change took effect on **September 4 at 14:00 UTC (10:00 AM ET)**.

**Aug 17, 2026**

Crypto taker delay reduced to 50ms

* **Lower taker delay**: The taker delay on crypto markets is now `50ms`, down from `250ms`. The change took effect on **August 17 at 11:00 UTC (7:00 AM ET)**.

**Aug 14, 2026**

5-minute crypto markets moved to a 60-second Chainlink TWAP

* **Longer TWAP window**: All 5-minute crypto markets now resolve using a `60-second` Chainlink TWAP, replacing the `30-second` window introduced on August 7. The change took effect at **00:00 UTC**.
* **Updated documentation**: See [Chainlink TWAP Prices](https://docs.polymarket.com/market-data/realtime-data.md#twap-prices).

**Aug 10, 2026**

Data API: per-outcome redemption activity, position fee basis fields, and event artwork fallback

* **Redemptions are now reported per outcome**: on `GET /activity`, a `REDEEM` row carries the outcome it settles in `asset`, `outcome`, and `outcomeIndex`, with `size` as the tokens burned for that outcome and `usdcSize` as that outcome's payout. Redeeming both sides of a market returns **two rows** — one per outcome — where a single combined row appeared before, and the losing outcome's `usdcSize` is `0`. Sum `usdcSize` across a transaction's rows to get the total payout. See [Resolution](https://docs.polymarket.com/concepts/resolution.md).
* **New position basis fields**: `GET /positions` entries can include `grossInitialValue`, the remaining entry basis including attributed buy fees, and `entryFeesUsdc`, that fee component. `initialValue` and `avgPrice` keep their existing fee-exclusive meaning, so the fee-exclusive basis is `grossInitialValue - entryFeesUsdc`. Both fields are optional — treat an omitted field as unavailable, not as zero. See [Positions and Tokens](https://docs.polymarket.com/concepts/positions-tokens.md).
* **New `includeArchived` filter**: `GET /positions` accepts `includeArchived` to return positions in archived markets that are still active. Archived positions remain excluded by default, so existing clients are unaffected.
* **Event artwork fallback**: `icon` on `GET /activity` and `GET /trades` now falls back to the market image, then the parent event's icon and image, when a market has no icon of its own. Previously these rows returned an empty `icon`.

**Aug 7, 2026**

Chainlink TWAP resolution for crypto up/down markets

* **TWAP-based resolution**: Crypto up/down markets now resolve using Chainlink-computed time-weighted average prices instead of a single price snapshot.
* **Opening and settlement prices**: Both the price to beat and the final settlement price come from the applicable TWAP feed.
* **Averaging windows**: 5-minute markets use a `30-second` lookback; 15-minute and 4-hour markets use a `60-second` lookback.
* **Developer access**: See [Chainlink TWAP Prices](https://docs.polymarket.com/market-data/realtime-data.md#twap-prices) for the current streaming workflow.

**Jul 17, 2026**

Latency improvements and order response changes — Friday July 24, 04:00 UTC

* **Rollout Friday, July 24 at 04:00 UTC**: An async commit pipeline cuts matching latency. `POST /order` and `POST /orders` will no longer return `transactionHashes` on successful FAK/FOK matches — you get `tradeIDs` instead. `tradeIDs` behavior is unchanged; websocket fills are unaffected.
* **SDK users**: Bump to the latest CLOB client (TypeScript, Python, Rust) before rollout — it resolves hashes from `tradeIDs` for you.
* **Custom REST integrations**: If you depend on inline `transactionHashes`, poll trades by `tradeID` until each has a hash or returns `FAILED`. See [TypeScript](https://github.com/Polymarket/clob-client-v2/pull/89), [Python](https://github.com/Polymarket/py-clob-client-v2/pull/101), and [Rust](https://github.com/Polymarket/rs-clob-client-v2/pull/83).

**Jul 14, 2026**

Relayer: deprecating CLOB v1 Neg Risk Adapter

* **Old adapter retired**: Relayer calls to the CLOB v1 Neg Risk Adapter (`0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296`) are being deprecated. CLOB v2 integrations should use the current Neg Risk Adapter at `0xadA2005600Dec949baf300f4C6120000bDB6eAab` for all pUSD-collateral actions.
* **Grace period for redeems**: Relayer redeems targeting the old adapter remain available until **Friday, July 17, 2026 at 00:00 UTC**. After that, relayer calls to the old address are fully retired.
* **Updated documentation**: See [Contracts](https://docs.polymarket.com/resources/contracts.md).

**Jul 10, 2026**

Sports taker fee and maker rebate update

* **Sports fee coefficient**: The sports taker fee rate increases from `0.03` to `0.05` at midnight UTC.
* **Sports maker rebate**: The sports maker rebate decreases from 25% to 15% of collected taker fees.
* **Updated documentation**: [Fees](https://docs.polymarket.com/trading/fees.md) and [Maker Rebates Program](https://docs.polymarket.com/programs/maker-rebates.md).

**Jul 2, 2026**

World Cup markets decimalized to a 0.0025 (0.25¢) tick size

* **Finer tick size for World Cup markets**: All World Cup *to advance*, *moneyline*, *spreads*, and *totals* markets are now decimalized to a **0.0025 (0.25¢)** tick size. This lets you execute at smaller ticks and tighter spreads for the most competitive prices. Applies only to those World Cup markets — see [Place Orders](https://docs.polymarket.com/trading/place-orders.md).

**Jun 25, 2026**

Bridge API: optional X-Builder-Code header

* **New optional header**: `POST /deposit` and `POST /withdraw` now accept an `X-Builder-Code` header (bytes32 hex) for builder attribution. Without it, requests still succeed but return a `missing_builder_code` warning; a malformed code returns `400`. See [Deposit](https://docs.polymarket.com/trading/bridge/deposit.md) and [Withdraw](https://docs.polymarket.com/trading/bridge/withdraw.md).

**Jun 15, 2026**

CLOB DELETE /orders maximum batch size reduced to 1000

* **`DELETE /orders` limit**: The maximum number of order IDs per cancel request is now `1000`. Split larger cancellation batches across multiple requests.

**Jun 1, 2026**

Increased CLOB order rate limits

Raised burst and sustained rate limits for several CLOB trading endpoints.

* CLOB POST /order - 120000 every 10 minutes (200/s) - (SUSTAINED)
* CLOB DELETE /order - 120000 every 10 minutes (200/s) - (SUSTAINED)
* CLOB POST /orders - 2000 every 10s (200/s) - (BURST)
* CLOB DELETE /orders - 2000 every 10s (200/s) - (BURST)

See [Rate Limits](https://docs.polymarket.com/api-reference/rate-limits.md) for the full table.

**May 18, 2026**

Data API: builderCode added to /v1/builders/leaderboard and /v1/builders/volume

* **New field**: Both `GET /v1/builders/leaderboard` and `GET /v1/builders/volume` now include a `builderCode` string on each entry — the builder's onchain attribution code as attached to orders via `builderCode` (see [Migrating to CLOB V2](https://docs.polymarket.com/v2-migration)).
* **Additive change**: existing clients are unaffected. Legacy builders without a registered code return an empty string.

**May 14, 2026**

GET /markets/keyset maximum limit reduced to 100

* **`GET /markets/keyset` limit**: The maximum `limit` value is now `100`. Requests should use `after_cursor`/`next_cursor` to paginate through larger result sets.

**Apr 28, 2026**

CLOB V2 is live on production

Polymarket's CLOB V2 upgrade is live on `https://clob.polymarket.com`.

* **Production URL unchanged**: V2 now runs on the standard CLOB host. New integrations should use `https://clob.polymarket.com`.
* **No V1 compatibility**: Legacy V1 SDKs and V1-signed orders are no longer supported on production.
* **Open orders wiped**: Resting orders from before the cutover did not migrate and must be re-created with V2 signing.
* **Migration guide**: See [Migrating to CLOB V2](https://docs.polymarket.com/v2-migration) for the SDK, raw order signing, pUSD, and builder attribution changes.

**Apr 21, 2026**

Relayer API: POST /submit returns immediately without transactionHash

* **Faster `POST /submit` responses**: The Relayer's `POST /submit` endpoint now returns immediately with just `{ transactionID, state: "STATE_NEW" }`. The `transactionHash` field has been removed from the submit response to improve performance.
* **How to get the hash**: Poll [`GET /transaction`](https://docs.polymarket.com/api-reference/relayer/get-a-transaction-by-id) with the returned `transactionID` to retrieve the onchain `transactionHash` once the transaction has been broadcast.

**Apr 17, 2026**

CLOB V2: upgrades go live April 28 at \~11:00 UTC, with \~1 hour of downtime

Polymarket is shipping a coordinated upgrade: **new Exchange contracts, a rewritten CLOB backend, and a new collateral token (pUSD)**.

**Exchange upgrades go live April 28, 2026 at \~11:00 UTC with \~1 hour of downtime.** All integrations must migrate to the V2 SDK before the cutover — there will be no backward compatibility after go-live.

**Full walkthrough:** [Migrating to CLOB V2](https://docs.polymarket.com/v2-migration). Follow [Discord](https://discord.gg/polymarket), Telegram, and [status.polymarket.com](https://status.polymarket.com) for the exact start time.

**Historical pre-cutover note:** before go-live, integrations could test against `https://clob-v2.polymarket.com`. As of April 28, V2 runs on `https://clob.polymarket.com`.

**What's changing**

* New Exchange contracts (CTF Exchange V2 + Neg Risk CTF Exchange V2)
* **pUSD** replaces USDC.e as the collateral token (standard ERC-20 on Polygon, backed by USDC, backing enforced onchain)
* Order struct: `nonce`, `feeRateBps`, `taker` removed — `timestamp` (ms), `metadata`, `builder` added
* Fees are now set at match time — no more `feeRateBps` on orders
* Builder attribution is native via `builderCode` on orders (no more `builder-signing-sdk`)
* EIP-712 Exchange domain version bumps from `"1"` to `"2"` (ClobAuth stays at `"1"`)

**What you need to do**

* Install the V2 SDK — [`@polymarket/clob-client-v2`](https://www.npmjs.com/package/@polymarket/clob-client-v2) or [`py-clob-client-v2`](https://pypi.org/project/py-clob-client-v2/) — and remove the legacy `clob-client` / `py-clob-client` packages
* Update constructor from positional args to options object; rename `chainId` → `chain`
* Remove `feeRateBps`, `nonce`, and `taker` from your order creation code
* If you're a builder, copy your code from [Settings → Builder](https://polymarket.com/settings?tab=builder) and attach it to orders
* If you sign orders without the SDK, update the `verifyingContract` and the signed Order fields — see [For API users](https://docs.polymarket.com/v2-migration#for-api-users)
* Plan for all open orders to be wiped at cutover

**During the window:** Trading will be paused for \~1 hour on April 28 starting around 11:00 UTC. The SDK's hot-swap mechanism will auto-refresh the client when V2 goes live — no manual action needed if you're on the latest SDK.

**Apr 13, 2026**

Bridge API: added support link for bridging issues

* **Support contact**: Added a link to [our Bridge API provider's support](https://intercom.help/funxyz/en/articles/10732578-contact-us) (Fun.xyz) for failed, stuck, or compliance-held bridge transactions. See [Deposit Status](https://docs.polymarket.com/trading/bridge/status.md).

**Apr 10, 2026**

New keyset pagination endpoints for markets and events

* **New endpoints**: Added `GET /markets/keyset` and `GET /events/keyset` for cursor-based pagination, replacing offset-based `GET /markets` and `GET /events`.
* **How it works**: These use an opaque `after_cursor`/`next_cursor` token instead of `offset`, providing stable and efficient paging through large result sets. Same filters, same response shape per item — the only differences are the wrapper response (`{ "markets": [...], "next_cursor": "..." }`) and the rejection of `offset`.
* **Migration**: The existing `GET /markets` and `GET /events` endpoints remain available but will be deprecated in a future release. New integrations should use the keyset variants.

**Apr 9, 2026**

GET /markets: closed defaults to false

* **`closed` default change**: The `closed` query parameter on `GET /markets` now defaults to `false`. Closed markets are excluded from results unless you explicitly pass `closed=true`.

**April 8, 2026**

Increased API Rate Limits

Increased burst and sustained rate limits for several CLOB trading endpoints.

* CLOB POST /order - 5000 every 10s (500/s) - (BURST)
* CLOB POST /order - 48000 every 10 minutes (80/s)
* CLOB DELETE /order - 5000 every 10s (500/s) - (BURST)
* CLOB DELETE /order - 48000 every 10 minutes (80/s)
* CLOB POST /orders - 1500 every 10s (150/s) - (BURST)
* CLOB POST /orders - 21000 every 10 minutes (35/s)
* CLOB DELETE /cancel-market-orders - 1500 every 10s (150/s) - (BURST)
* CLOB DELETE /cancel-market-orders - 21000 every 10 minutes (35/s)

See [Rate Limits](https://docs.polymarket.com/api-reference/rate-limits.md) for the full table.

**Mar 31, 2026**

REST API Fee Fields Update

* **Fee calculation source**: Fees should now be calculated using the `feeSchedule` object within a market.

**Mar 30, 2026**

Fee Structure V2

* **New fee categories**: Fees now apply to Crypto, Sports, Finance, Politics, Economics, Culture, Weather, Tech, Mentions, and Other / General markets with updated rates per category. Geopolitical and world events markets remain fee-free.
* **Updated documentation**: [Trading Fees](https://docs.polymarket.com/trading/fees.md) and [Maker Rebates Program](https://docs.polymarket.com/programs/maker-rebates.md).

**Mar 17, 2026**

March Madness: \$2M+ in Liquidity Rewards

* **March Madness Liquidity Rewards**: Adding \$2M+ in liquidity rewards to both live and pregame markets.
* **How it works**: Liquidity rewards are payments for placing competitive bids. Rewards are paid out based on the size of your orders, how close they are to the midpoint, and how consistently they are quoted relative to other liquidity providers. Orders must be active on the book for a minimum of **3.5 seconds** to be eligible.

**Daily reward rates for markets (subject to change):**

**48 hours before GameStartTime:**

* \$7.5k for full game ML market
* \$500 for 5 other markets (most recently created full game spread, most recently created full game total, 1st half ML, most recently created 1st half spread, most recently created 1st half total)

**From game live to game completion (note: rewards are expressed in daily rates):**

* \$60k for full game ML
* \$4k for most recently created full game spread and most recently created full game total

**From game live to halftime (note: rewards are expressed in daily rates):**

* \$8k for 1st half ML, most recently created 1st half spread, most recently created 1st half total

* **Markets**: [Browse March Madness markets](https://polymarket.com/sports/cbb/games)

* **More details**: [Liquidity Rewards documentation](https://docs.polymarket.com/programs/liquidity-rewards.md)

**Mar 1, 2026**

Taker Fees & Maker Rebates: All Crypto Markets

* **Crypto market fees expansion**: Starting March 6, 2026, taker fees and maker rebates extend to all crypto markets including 1H, 4H, daily, and weekly. The same fee structure as existing crypto markets applies. Only new markets created after March 6 are affected.
* **Updated documentation**: [Trading Fees](https://docs.polymarket.com/trading/fees.md) and [Maker Rebates Program](https://docs.polymarket.com/programs/maker-rebates.md) updated to reflect all crypto market coverage.

**Feb 12, 2026**

5-Minute Crypto Markets

* **5-minute crypto markets**: Launched with taker fees enabled. Fees follow the same curve as 15-minute crypto markets, peaking at 1.56% at 50% probability.
* **Maker Rebates**: Liquidity providers earn daily USDC rebates funded by taker fees, same as 15-minute crypto markets.

**Feb 11, 2026**

Taker Fees & Maker Rebates: NCAAB and Serie A

* **Sports market fees**: Taker fees to be enabled on NCAAB (college basketball) and Serie A markets on February 18, 2026.
* **Per-market rebate calculation**: Rebates are now calculated per market, makers only compete with other makers in the same market.
* **Updated documentation**: [Maker Rebates Program](https://docs.polymarket.com/programs/maker-rebates.md) updated with sports fee tables and parameters.

**Jan 28, 2026**

Bridge API: Withdrawal Endpoint

* **Withdrawal Endpoint**: New `/withdraw` endpoint to bridge USDC.e from Polymarket to any supported chain and token.
* **Multi-chain withdrawals**: Withdraw to EVM chains (Ethereum, Arbitrum, Base, etc.), Solana, and Bitcoin.
* **Updated documentation**: Bridge API docs updated to reflect deposit and withdrawal functionality.

**Jan 16, 2026**

Docs Update: RTDS documentation

* RTDS docs updated to reflect RTDS supports **comments** and **crypto prices** only.
* Removed legacy CLOB references and `clob_auth` from RTDS docs.

**Jan 16, 2026**

Docs Update: Maker Rebates Program

* **Maker Rebates Program**: Updated funding schedule with distribution method (volume-weighted vs fee-curve weighted).
* **Fee-curve weighted rebates**: Documented fee-equivalent formula and rebate calculation.
* **FAQ**: Clarified how rebates are calculated during fee-curve weighted periods.

**Jan 6, 2026**

New API Features

* **Releases**: Daily Releases timing
* **HeartBeats API**: HeartBeats endpoint for monitoring connection status and canceling orders
* **Post Only Orders**: Orders that are rejected if they would immediately match against an existing order

**Jan 5, 2026**

Taker Fees & Maker Rebates

* **Taker Fees**: Enabled on 15-minute crypto markets. Fees vary by price and peak at 1.56% at 50% probability.
* **Maker Rebates**: Daily USDC rebates paid to liquidity providers, funded by taker fees.

**Sept 24, 2025**

Polymarket Real-Time Data Socket (RTDS) official release

* **Crypto Price Feeds**: Access real-time cryptocurrency prices from two sources (Binance & Chainlink)
* **Comment Streaming**: Real-time updates for comment events including new comments, replies, and reactions
* **Dynamic Subscriptions**: Add, remove, and modify subscriptions without reconnecting
* **TypeScript Client**: Official TypeScript client available at [real-time-data-client](https://github.com/Polymarket/real-time-data-client)
  For complete documentation, see [Market Data](https://docs.polymarket.com/market-data/overview.md).

**September 15, 2025**

WSS price\_change event update

* There has been a significant change to the structure of the price change message. This update will be applied at 11PM UTC September 15, 2025. We apologize for the short notice
  * Please see [Real-Time Data](https://docs.polymarket.com/market-data/realtime-data.md) for details.

**August 26, 2025**

Updated /trades and /activity endpoints

* Reduced maximum values for query parameters on Data-API /trades and /activity:
  * `limit`: 500
  * `offset`: 1,000

**August 21, 2025**

Batch Orders Increase

* The batch orders limit has been increased from 5 -> 15. Read more about the batch orders functionality [here](https://docs.polymarket.com/trading/place-orders.md#post-a-batch-of-orders).

**July 23, 2025**

Get Book(s) update

* We’re adding new fields to the `get-book` and `get-books` CLOB endpoints to include key market metadata that previously required separate queries.
  * `min_order_size`
    * type: string
    * description: Minimum price increment.
  * `neg_risk`
    * type: boolean
    * description: Boolean indicating whether the market is neg\_risk.
  * `tick_size`
    * type: string
    * description: Minimum price increment.

**June 3, 2025**

New Batch Orders Endpoint

* We’re excited to roll out a highly requested feature: **order batching**. With this new endpoint, users can now submit up to five trades in a single request. To help you get started, we’ve included sample code demonstrating how to use it. Please see [Place Orders](https://docs.polymarket.com/trading/place-orders.md) for more details.

**June 3, 2025**

Change to /data/trades

* We're adding a new `side` field to the `MakerOrder` portion of the trade object. This field will indicate whether the maker order is a `buy` or `sell`, helping to clarify trade events where the maker side was previously ambiguous. For more details, refer to the MakerOrder object on the [Manage Orders](https://docs.polymarket.com/trading/manage-orders.md) page.

**May 28, 2025**

Websocket Changes

* The 100 token subscription limit has been removed for the Markets channel. You can now subscribe to as many token IDs as needed for your use case.
* New Subscribe Field `initial_dump`
  * Optional field to indicate whether you want to receive the initial order book state when subscribing to a token or list of tokens.
  * `default: true`

**May 28, 2025**

New FAK Order Type

We’re excited to introduce a new order type soon to be available to all users: Fill and Kill (FAK). FAK orders behave similarly to the well-known Fill or Kill (FOK) orders, but with a key difference:

* FAK will fill as many shares as possible immediately at your specified price, and any remaining unfilled portion will be canceled.
* Unlike FOK, which requires the entire order to fill instantly or be canceled, FAK is more flexible and aims to capture partial fills if possible.

**May 15, 2025**

Increased API Rate Limits

All API users will enjoy increased rate limits for the CLOB endpoints.

* CLOB - /books (website) (300req - 10s / Throttle requests over the maximum configured rate)
* CLOB - /books (50 req - 10s / Throttle requests over the maximum configured rate)
* CLOB - /price (100req - 10s / Throttle requests over the maximum configured rate)
* CLOB markets/0x (50req / 10s - Throttle requests over the maximum configured rate)
* CLOB POST /order - 500 every 10s (50/s) - (BURST) - Throttle requests over the maximum configured rate
* CLOB POST /order - 3000 every 10 minutes (5/s) - Throttle requests over the maximum configured rate
* CLOB DELETE /order - 500 every 10s (50/s) - (BURST) - Throttle requests over the maximum configured rate
* DELETE /order - 3000 every 10 minutes (5/s) - Throttle requests over the maximum configured rate


This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.