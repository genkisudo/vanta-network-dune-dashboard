# Vanta (Bittensor SN8) → Dune sync

Context file for AI agents working on this project. Read this before changing or running the code.

## Goal
Track **Vanta Trading payouts** (on-chain trader payouts in USD, from Vanta's public ledger) and the **on-chain reserve balance** on a public Dune dashboard. Payouts come from `https://www.vantatrading.io/verify.json`; SN8 market and reserve data come from the Taostats explorer API, because Dune does not index Bittensor.

## What it does
`sync_dune.py` pulls on-chain market data for **Vanta**, Bittensor subnet 8 (`netuid = 8`, formerly Taoshi/PTN), from the **Taostats** API (`https://api.taostats.io`, new `/v1` endpoints) and uploads it to **Dune** as uploaded tables (`https://api.dune.com/api/v1/uploads`), so it can be queried and charted in Dune dashboards.

## Run
Keys can go in `.env` next to the script (`KEY=value` lines; loaded automatically and overrides the shell env, since a stale exported `DUNE_API_KEY` caused a 401 on 2026-11-21; ignored by git), or be exported:
```bash
export TAOSTATS_API_KEY=...   # Taostats API key (sent as the Authorization header)
export DUNE_API_KEY=...       # Dune API key (sent as X-DUNE-API-KEY)
python3 sync_dune.py          # incremental burns + full refresh of other tables
python3 sync_dune.py --full   # ignore the local burns cache and backfill everything
```
Optional env: `DUNE_NAMESPACE` (default `blockchain_explorators`), `DUNE_PRIVATE` (default `0`).
Dependency: `requests` (Python 3).
Tests (offline, mocked, <1 s): `python3 -m unittest -v test_sync_dune test_publish`. They cover unit conversion, the payout and outflow filters, verify.json retries, reserve sums, rate-limit spacing and 429 retries, and the empty-data safety check. Exit codes: 0 ok, 1 sync failed, 2 missing env var.

## Output tables (Dune)
Each run **fully replaces** every table (create-if-missing → clear → insert NDJSON), so reruns never duplicate rows.

| Table | Contents | Source endpoint |
|---|---|---|
| `dune.blockchain_explorators.taostats_sn8_snapshot` | 1 row: latest pool state + 24h market aggregates (volume, buys/sells, buyers/sellers, high/low, 1h/1d/1w/1m price change), `synced_at` | `/v1/subnets/pools`, `/v1/subnets/pools/aggregate` |
| `dune.blockchain_explorators.taostats_sn8_pool_history` | Daily pool snapshots: alpha price (TAO), market cap, liquidity, TAO/alpha in pool, alpha staked, total alpha, root_prop | `/v1/subnets/pools/history` (`frequency=by_day`) |
| `dune.blockchain_explorators.taostats_sn8_alpha_burns` | Every SN8 `burn_alpha` call: ts, block, extrinsic_id, hotkey, coldkey, alpha_burned, tao_value | `/v1/subnets/burns` |
| `dune.blockchain_explorators.vanta_payouts` | Vanta's official on-chain trader payouts since 2026-06-01: ts, amount_usd, network, asset, tx_hash, explorer_url, subaccount_id, subaccount_url. Mostly USDC on Base, some SN8 on Bittensor | `verify.json` (no key) |
| `dune.blockchain_explorators.vanta_reserve_outflows` | SN8 alpha transfers out of the reserve since 2026-06-01, internal wallets excluded: ts, block, extrinsic_id, recipient, hotkey, alpha, tao_value, usd_value (at transfer time), alpha_price_tao. Treasury movements, **not** trader payouts | `/v1/subnets/stake-events` (`coldkey=reserve`, `is_transfer=true`) |
| `dune.blockchain_explorators.vanta_reserve_snapshot` | 1 row: reserve SN8 alpha balance, its TAO value, free TAO, TAO/USD price, total USD | `/v1/accounts/{address}`, `/v1/price?asset=tao` |

### Payout definition
- **Payouts = Vanta's official ledger** (`VERIFY_URL`, public, no key). Only rows with `status=onchain` and a `tx_hash` are kept (`reference`/`withheld` rows can't be verified on-chain), from `PAYOUTS_SINCE`. They're deduplicated on (tx_hash, subaccount_id, amount_usd, ts), because one tx can pay several subaccounts. Amounts are already in USD. Bank payouts aren't in the ledger.
- The download retries network errors, 429 and 5xx up to `VERIFY_RETRIES` (3) times with 15/30/45 s backoff. Other 4xx codes fail immediately.
- **Reserve outflows** (`vanta_reserve_outflows`) are the old Taostats-based definition, kept for treasury analysis: stake events with `is_transfer=true` and `action=unstake` on coldkey = reserve (SN8 alpha moved to `transfer_address`). Incoming `action=stake` events are ignored. Transfers to **internal wallets** are excluded (`INTERNAL`): the reserve, buyback `5CXSLbyK…`, `5EjfvkK5…7jc5` (burn coldkey) and `5F6tnxzA…jw8y` (Vanta wallet). Alpha only; the reserve's TAO dust transfers are ignored. They're not trader payouts, since most of those are USDC on Base.
- `5FX6TJDE…Ehk2` (`DISTRIBUTION`, label pending Vanta confirmation) is the primary alpha distribution wallet. It gets 1,000 α about twice a day and stays in the outflows table (it isn't in `INTERNAL`).
- Free Taostats plan: `/v1/alpha/portfolio` returns 403, so the reserve balance comes from `/v1/accounts/{address}` `alpha_balances` (netuid 8, summed across hotkeys).
- **Dashboard reserve** = SN8 reserve USD (`vanta_reserve_snapshot.total_usd`) + USDC held by the Base payout wallet `0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3`, computed in `dune/kpis.sql` from Dune's native Base transfers.

## Dashboard (saved on Dune, reproducible)
Public dashboard: https://dune.com/blockchain_explorators/vanta-trading-payouts-reserve (id 223302, created 2026-11-21).
- `dune/*.sql` holds the saved queries, one file per query: `kpis.sql` (payout count, subaccounts paid, total/avg/median/largest/last-30-days in USD, plus the reserve in SN8 and USDC), `top_payouts.sql`, `last_payouts.sql`.
- `dune/publish.py` publishes them with the `dune` CLI: it creates each query, a table viz per query, and the dashboard only if they are missing. Otherwise it runs `dune query update` with the SQL. IDs are kept in `dune/ids.json` (query 9168090/9168092/9168094, viz 13221006/13221008/13221011). Don't delete it, or reruns create duplicates.
  - `python3 dune/publish.py --dry-run` prints the planned calls (0 API calls).
  - `python3 dune/publish.py kpis` updates one query (1 call). With no args it updates all 3 (3 calls). Creating from scratch is 7 calls.
- The median is exact (sorted array), not `approx_percentile`.
- **Budget Dune calls.** The free plan returns 429 on API query execution (`dune query run-sql` / `run`) after a few runs. Keep each session to about 10 Dune CLI calls, and check results in the Dune UI. Queries re-execute when the dashboard is viewed or refreshed there.
- Verified 2026-11-21 under the old alpha-outflow definition, before the switch to `verify.json` (`dune query run 9168090`): 381 payouts, 165 recipients, 115,127.45 α, reserve 29,706.86 α ≈ $204,032. This matches the local Taostats calculation.
- To add a widget: add `dune/<key>.sql` and an entry in `QUERIES` in `publish.py`. Adding to the existing dashboard then needs `dune dashboard update` (not automated yet).

Last successful run (from `sync.log`): 2026-11-03 — snapshot 1 row, pool_history 625 rows (2025-02-14 → 2026-11-02), alpha_burns 3,556 rows (2026-01-31 → 2026-11-02), 7 Taostats calls, 89 s. 2026-11-21: first run with the payouts/reserve tables, OK in 150 s with 12 Taostats calls: payouts 381 rows, reserve 1 row. It found 381 payouts (2026-08-10 → 2026-11-21, 165 recipients) and a reserve of ~29.7k α (~$204k).

## Units and conversions
- Taostats returns TAO/alpha amounts in **rao** (1 TAO = 1e9 rao); `rao()` divides by 1e9 using `Decimal`.
- `price` / `alpha_price_tao` is already in TAO per alpha (no conversion).
- Timestamps are normalised to `YYYY-MM-DDTHH:MM:SSZ` (UTC).

## Design details / gotchas
- **Rate limit:** Taostats allows ~5 calls/min. The client keeps ≥13 s between calls, backs off 60 s on HTTP 429 (up to 4 retries) and retries 5xx twice after 30 s. A full run takes ~1.5 min; don't parallelise calls.
- **Pagination:** `limit=200`, follows `pagination.next_page`, capped at 100 pages.
- **Burns are incremental:** cached in `state/sn8_burns.json` keyed by `block|extrinsic_id|hotkey|coldkey|amount`. Each run re-fetches from (max cached block − 600 blocks, ~2 h) to catch late indexing; the cache is written atomically (`.tmp` + `os.replace`).
- **Safety check:** if pool history, burns or payouts come back empty, or the reserve alpha balance is 0, the run aborts **before** clearing Dune tables.
- **Insert verification:** raises if Dune's `rows_written` differs from the rows sent.
- **Dune plan:** private uploads return HTTP 402 ("Private data uploads are not enabled for this account"), so tables must stay public (`DUNE_PRIVATE=0`).
- Pool history is de-duplicated by `block_number`.

## Files in this folder
- `sync_dune.py` — the sync script (only code that matters).
- `dune/` — saved dashboard queries (`*.sql`), `publish.py`, `ids.json`.
- `test_publish.py` — offline tests for `dune/publish.py`.
- `test_sync_dune.py` — offline unit tests.
- `.env` — API keys (never commit or print).
- `sync.log` — run log (appends each run).
- `state/sn8_burns.json` — local burns cache (delete or use `--full` to rebuild).
- `openapi.json`, `llms.txt` — Taostats API reference captured during development.
- `taostats.md` — Taostats "Docs for AI agents" guide (`.md` page twins, `llms.txt`, MCP at `https://mcp.taostats.io/`, key hygiene).
- `CLAUDE.md` — Claude Code instructions (imports this file).
- Related planning docs (validator REST API, broader Dune plan) live in `/Users/genkisudo/Documents/vanta/docs/`.

## Ideas / not done
- Scheduler: GitHub Actions `.github/workflows/sync.yml` runs daily at 06:00 UTC plus on manual dispatch (repo `genkisudo/vanta-network-dune-dashboard`, private; secrets `TAOSTATS_API_KEY`, `DUNE_API_KEY`). It runs the tests, restores `state/` (the burns cache) with `actions/cache` (a new key per run, restored by prefix), then runs `sync_dune.py` incrementally. If the cache is missing it backfills in full. The first run (`--full`, no cache, 2026-11-21) took 424 s with 33 Taostats calls and no 429s. It doesn't touch the Dune queries or dashboard.
- Only SN8; generalise `NETUID` / table names to sync other subnets.
- No Dune queries or dashboards are stored here; they live in the Dune account under the `blockchain_explorators` namespace.
- Add another data source (vanta validator public data; see `../vanta/docs/dune_plan.md`)
- Reserve history (only the current balance is tracked) and the buyback wallet / EVM collateral contract.

## Metrics for the final dashboard (MVP, all in `dune/kpis.sql`, `top_payouts.sql`, `last_payouts.sql`)
- Top 10 largest single payouts
- Last 10 payouts
- Average payout
- Median payout
- On-chain reserve. Token value = tokens held × SN8's on-chain pool price (TAO/α) × current TAO/USD.

Track data since 1 June 2026 (`PAYOUTS_SINCE`).

## Wallets

Buyback wallet: 5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK

https://taostats.io/account/5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK/transactions

Vanta Trading reserve wallet (SN8 held to pay Vanta Trading traders): 5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn

Primary Vanta Trading alpha distribution wallet (label pending Vanta confirmation): 5FX6TJDEeJ2yYfC7uhaVDE6tBo6aAGNhfpHkeCJHFH5oEhk2

Collateral contract (Bittensor EVM): 0xdb2e064f877b27Fcc83fb0DE98e718785aEdd072

## Taostats API

### Key semantics
- `price` is **TAO per alpha** (not USD). Alpha/USD = `price × TAO_USD`, e.g. 0.0379 × 180.74 ≈ $6.85 (2026-11-21; always read live values).
- All rao amounts are decimal strings, the same as balances. Divide by 1e9 (`rao()`).
- `tao_in_pool` (`total_tao`) and `alpha_in_pool` are the two sides of the constant-product AMM pool. `price = tao_in_pool / alpha_in_pool`.
- `alpha_out = total_alpha − alpha_in_pool` is the alpha that has left the pool (staked or held).
- `root_prop`: e.g. 0.1316 means 13.16% of emission goes to root (TAO) stakers and the rest to subnet alpha stakers. *Unverified, so check the Taostats glossary before using it in a metric.*
- `market_cap` and `liquidity` are in rao of TAO. Divide by 1e9 to get TAO, then multiply by TAO/USD.
- Market cap ≈ `price × (alpha_in_pool + alpha_staked)`, not `× total_alpha`.

### Unit conversion cheat sheet
| Want | Formula |
|---|---|
| rao → TAO | `value / 1e9` |
| TAO → USD | `tao × price` from `/v1/price?asset=tao` (the script uses this) or `/v1/price/simple` |
| Alpha → TAO | `alpha × pool.price` |
| Alpha → USD | `alpha × pool.price × tao_usd` |
| Alpha market cap (USD) | `market_cap_rao / 1e9 × tao_usd` |
