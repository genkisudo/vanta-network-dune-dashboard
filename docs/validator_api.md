# Vanta validator REST API: field notes

Probed by hand on **2026-11-21 ~17:08 UTC** with this project's key (`VALIDATOR_API_KEY`, **tier 0**). This page records only what was observed. For the full route list see `~/Documents/vanta/vanta-network/docs/validator_rest_server.md`; where the docs and the server code disagree, the code is right.

Raw responses are saved in `scratch/validator/probe/` (git-ignored). Each probe has a `<name>.body` and a `<name>.hdr` file. The positions dump was deleted after inspection; see the rules at the end.

## Contract

| Item | Observed |
|---|---|
| Base URL | `https://validator.mainnet.vantatrading.io` (server: `waitress`) |
| Auth | `Authorization: Bearer <key>`. The raw key without `Bearer` also works |
| Errors | JSON `{"error": "..."}`. **401** for a missing or wrong key (`Unauthorized access`), **403** when the key's tier is too low (`Your API key does not have access to tier N data`), **404** for an unknown or eliminated hotkey (`Miner ID … not found`) |
| Pagination | None. Each endpoint returns its whole snapshot in one response |
| Rate limits | No rate-limit headers, and 21 calls 2 s apart got no 429. Limits are undocumented, so stay gentle: a few calls per run |
| Compression | Responses are gzipped (`Content-Encoding: gzip`). `requests` decompresses automatically; use `curl --compressed` |
| Caching | `/statistics` sends `ETag` and `Last-Modified` (the snapshot file's time) and `Cache-Control: no-cache` |

## Endpoints

Sizes are given as wire size (gzipped) → decoded size.

| Endpoint | Auth | Status | Size | Contents |
|---|---|---|---|---|
| `/api/health` | none | 200 | 82 B | `status`, `service`, `timestamp_ms` |
| `/api/health/rpc` | none | 200 | 1 KB → 6 KB | Status of 23 internal services. Includes `elimination.num_eliminations` (4,711) and `num_deregistered` (718). Several services show `daemon_running: false` while still reporting `ok` |
| `/trade-pairs` | none | 200 | 21 KB → 604 KB | `allowed[]` / `disabled[]` trade pairs (category, leverage limits, `is_pro`), plus leverage tiers |
| `/hl-leaderboard` | none | 200 | 25 KB → 177 KB | `summary` plus a row per Hyperliquid-linked trader (`challengeTraders[]`, `fundedTraders[]`), each with pnl, volume, drawdown and `since` |
| `/statistics?checkpoints=false` | key | 200 | 0.56 MB → 6.3 MB | 601 active accounts. Top-level keys: `version`, `created_timestamp_ms`, `created_date`, `data[]`, `constants`, `network_data` |
| `/statistics?checkpoints=true` | key | 200 | 3.6 MB → 36 MB | Same, with a `checkpoints` series on each row. Not needed |
| `/statistics/<hk>/?checkpoints=false` | key | 200 / 404 | 9 KB | One row of `data[]` |
| `/eliminations` | key | 200 | 0.2 MB → 1.9 MB | `{"eliminations": [...]}`: 4,711 rows (3,750 subaccounts), from 2024-05-10 to today |
| `/miner-hotkeys` | key | 200 | 13 KB → 101 KB | A list of 1,829 hotkey strings |
| `/challenge-period/<hk>` | key | 200 / 404 | 245 B | `challenge_period.{bucket, start_time_ms, bucket_start_time, reverted_ms}`. Returns 404 for eliminated hotkeys |
| `/perf-ledger/<hk>` | key | 200 | 2 KB | `{hk: {initialization_time_ms, max_return, cps[]}}`. The checkpoints are 12 h long |
| `/collateral/` | key | 200 | 0.43 MB → 6 MB | `{status, data, miner_count, total_records, timestamp}`. `data` maps each hotkey to a list of records; see below. Covers 6,642 hotkeys, **eliminated accounts included** |
| `/miner-positions?tier=0` | key | 200 | **23 MB → 182 MB** | `{hk: {positions[], thirty_day_returns, all_time_returns, n_positions, percentage_profitable, tier}}`. 5,569 hotkeys and 70,514 positions, with orders. Per-trader data; see the rules |
| `/miner-positions` (no tier) | key | **403** | | Defaults to tier 100. Pass `?tier=0` |
| `/validator-checkpoint` | key | **403** | | Needs tier 100 |
| `/entities` | key | **403** | | Needs tier 200 (the entity registry) |

### Freshness with a tier-0 key
- `/statistics`: about **13 minutes** old (`created_timestamp_ms`). The file is rebuilt every 5 minutes, so tier 0 doesn't delay it.
- `/miner-positions?tier=0`: the newest order was **24.07 h** old. As documented, the last 24 hours of orders are withheld.
- `/eliminations`, `/collateral/`, `/hl-leaderboard`: current. The newest elimination is from today.

## Key fields

**`/statistics` `data[]`** (active accounts only: status `testing` 494 / `success` 107; 490 are subaccounts, i.e. hotkeys that end in `_<n>`):
`hotkey`, `challengeperiod.{status, start_time_ms}`, `scores` / `augmented_scores` (`<asset_class>.<metric>.{value, rank, percentile}`), `daily_returns[]`, `drawdowns.*` (thresholds and current drawdown), `engagement.{n_positions, total_volume, …}`, `account_size_info.account_size_statistics.{account_size, miner_bucket, balance, equity, total_realized_pnl, …}`, `weight.{value, rank, percentile}`.

**`/eliminations` rows:** `hotkey`, `reason`, `elimination_initiated_time_ms`, `bucket_at_elimination`, `dd`, `intraday_dd`, `eod_dd`, `positions_closed`, `collateral_slashed`. They carry **no account size and no start time**. None of them overlap `/statistics`.

**`/collateral/` records per hotkey.** Each hotkey's list mixes two record types:
- Size history: `{account_size, account_size_theta, update_time_ms, valid_date_timestamp}`.
- One current-state record: `{miner_hotkey, miner_bucket, account_size, balance, equity, total_realized_pnl, hl_address, …}`.

For the 5,729 subaccounts, `miner_bucket` is `SUBACCOUNT_CHALLENGE` 2,527, `ELIMINATED` 2,427, `null` 637, `SUBACCOUNT_FUNDED` 111 and `PRO_CHALLENGE_FROM_STANDARD` 27. All 3,750 eliminated subaccounts have a record, so **`/collateral/` is the only endpoint that gives an account size for eliminated accounts**.

**`initial_bucket`** (the bucket an account was created in, which is what marks an account as Instant Funded or direct-Pro) **is not returned by any endpoint available at tier 0.**

## Checked against Vanta's metrics page

Compared with vantanetwork.io/metrics on 2026-11-21:

| Vanta metric | Vanta value | Our value | Derivation |
|---|---|---|---|
| Traders Over Time (cumulative entity subaccounts, eliminated included) | 5,704 (00:20 UTC) | **5,729** | Count of hotkeys containing `_` in `/collateral/` `data` (17:08 UTC; new accounts were opened in between) |
| Network 30-day trading volume | $2.33B (03:00 UTC) | **$2.29B** | Σ \|order.value\| for orders with `processed_ms` in the last 30 days, from `/miner-positions?tier=0`. The last 24 h are missing because of the tier-0 lag; the window t−31 d → t−1 d gives $2.46B |
| Funding Over Time since Apr 1 | $32.58M | no match | The sum of first or maximum `account_size` from `/collateral/` is about $157M, so Vanta uses another definition. Open question |
| HL-only totals (`/hl-leaderboard` `summary`) | n/a | 1,055 traders, 903 in challenge, 152 eliminated, $255K volume | `totalPaidOut` and `fundedTraders` always return 0. This covers Hyperliquid-linked traders only |

## Live in the sync (2026-11-21)
`sync_dune.py` → `fetch_network_snapshot()` → `dune.blockchain_explorators.vanta_network_snapshot` (1 row), on the dashboard as "Network: traders & 30-day volume" (`dune/network.sql`, query 9168488). Uses metrics 1 and 4 below. Two calls per run (`/collateral/`, `/miner-positions?tier=0`): about 6 s and ~1 GB RAM while parsing the positions JSON. Skipped, with the last good data kept, if the key is missing, a call fails after 2 retries, the result is empty, or the newest order is more than 72 h old.

## Candidate MVP metrics (all aggregates, one row per run)

1. **Total traders** = subaccounts in `/collateral/` (matches Vanta to within about 0.5%). Cheap: one 0.4 MB call.
2. **Active traders by stage** = `/statistics` subaccounts by `miner_bucket`, or by status (`testing` / `success`).
3. **Eliminated traders** = subaccount rows in `/eliminations`.
4. **30-day volume** = computed from `/miner-positions?tier=0`. This matches Vanta to within about 2%, but costs a **23 MB download per run** and is lagged by 24 h. Only the total would be published.

## Rules
- Publish **aggregates only**: no per-trader positions, P&L or addresses (Vanta's terms, `dune_plan.md`). Never commit raw dumps (`scratch/` is git-ignored). Delete the positions dump after use.
- Never print or log the key.
- `POST` endpoints (collateral, entity, asset selection) change state on the server. Never call them.
