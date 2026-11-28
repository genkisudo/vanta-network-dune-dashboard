# Vanta (Bittensor SN8) → Dune sync

Context file for AI agents working on this project. Read this before changing or running the code.

## Goal
Track **Vanta Trading payouts** (on-chain trader payouts in USD, from Vanta's public ledger) and the **on-chain reserve balance** on a public Dune dashboard. Payouts come from Vanta's public ledger (`https://www.vantatrading.io/verify/payouts.csv` rows, `verify.json` lifetime totals incl. bank); SN8 market and reserve data come from the Taostats explorer API, because Dune does not index Bittensor. Since 2026-11-28 it also tracks **evaluation sales** (Vanta's main revenue line, self-reported) from `https://www.vantatrading.io/api/transparency`; see "Evaluation sales (revenue)" below.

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
Optional env: `DUNE_NAMESPACE` (default `blockchain_explorators`), `DUNE_PRIVATE` (default `0`). Both are read after `.env` is loaded, so `.env` overrides the shell.
Dependency: `requests` (Python 3).
Tests (offline, mocked, <1 s): `python3 -m unittest -v test_sync_dune test_publish`. They cover unit conversion, the payout and outflow filters, verify.json retries, reserve sums, rate-limit spacing and 429 retries, the empty-data safety check, and the validator table (trader count, 30-day volume window, skip on missing key / API failure / empty or stale data). Exit codes: 0 ok, 1 sync failed, 2 missing env var.

## Output tables (Dune)
Each run **fully replaces** every table (create-if-missing → clear → insert NDJSON), so reruns never duplicate rows.

| Table | Contents | Source endpoint |
|---|---|---|
| `dune.blockchain_explorators.taostats_sn8_snapshot` | 1 row: latest pool state + 24h market aggregates (volume, buys/sells, buyers/sellers, high/low, 1h/1d/1w/1m price change), `synced_at` | `/v1/subnets/pools`, `/v1/subnets/pools/aggregate` |
| `dune.blockchain_explorators.taostats_sn8_pool_history` | Daily pool snapshots: alpha price (TAO), market cap, liquidity, TAO/alpha in pool, alpha staked, total alpha, root_prop | `/v1/subnets/pools/history` (`frequency=by_day`) |
| `dune.blockchain_explorators.taostats_sn8_alpha_burns` | Every SN8 `burn_alpha` call: ts, block, extrinsic_id, hotkey, coldkey, alpha_burned, tao_value | `/v1/subnets/burns` |
| `dune.blockchain_explorators.vanta_payouts` | Vanta's official on-chain trader payouts since 2026-06-01: ts, amount_usd, network, asset, tx_hash, explorer_url, subaccount_id, subaccount_url. Mostly USDC on Base, some SN8 on Bittensor | `verify/payouts.csv` (no key) |
| `dune.blockchain_explorators.vanta_payout_totals` | 1 row: Vanta's official lifetime totals over all rails (on-chain + bank/Stripe): paid_to_date_usd, rewards, verifiable_rewards, crypto_rewards, bank_rewards, traders_paid, paying_since, generated_at, synced_at. Feeds the "Total Payouts (incl. bank withdrawals)" tile. A missing/zero total aborts the run before any Dune clear | `verify.json` `counters` + `rails` (no key) |
| `dune.blockchain_explorators.vanta_reserve_outflows` | SN8 alpha transfers out of the reserve since 2026-06-01, internal wallets excluded: ts, block, extrinsic_id, recipient, hotkey, alpha, tao_value, usd_value (at transfer time), alpha_price_tao. Treasury movements, **not** trader payouts | `/v1/subnets/stake-events` (`coldkey=reserve`, `is_transfer=true`) |
| `dune.blockchain_explorators.vanta_network_snapshot` | 1 row: `total_traders` (entity subaccounts with a collateral record, eliminated included; Vanta's "Traders Over Time"), `funded_traders` (ever funded, eliminated included; definition in `docs/metrics.md`; an empty `/eliminations` skips the table), `volume_30d_usd` (Σ\|order value\| over the 30 days ending at the newest order; tier-0 data lags 24 h), `volume_window_start/end`, `data_lag_hours`, `synced_at`. **Skipped (left untouched) if the validator API fails or `VALIDATOR_API_KEY` is unset** | validator `/collateral/`, `/eliminations` (~2 MB), `/miner-positions?tier=0` (23 MB gzip, ~1 GB RAM) |
| `dune.blockchain_explorators.vanta_buyback_events` | Every SN8 stake event of the buyback wallet `5CXSLbyK…`: ts, block, extrinsic_id, direction (`buy` = alpha bought with TAO, `transfer_in`, `transfer_out`, `sell`), counterparty, hotkey, alpha, tao_value, usd_value (at settlement), alpha_price_tao. An empty result aborts the run before any Dune clear | `/v1/subnets/stake-events` (`coldkey=buyback`, 1 call) |
| `dune.blockchain_explorators.treasury_reserve` | 1 row: total balance of Vanta wallet `5F6tnxzA…jw8y` (`TREASURY`): free TAO, SN8 alpha and other-subnet alpha in TAO, `total_tao`, `tao_usd`, `total_usd`, `synced_at`. Probed 2026-11-23: 39,299 TAO ≈ $7.68M, ~100% SN8 alpha. An empty/zero balance aborts the run before any Dune clear | `/v1/accounts/{address}`, `/v1/price?asset=tao` |
| `dune.blockchain_explorators.vanta_daily_history` | **Append-only, never cleared** (the only table that isn't fully replaced). 1 row per daily run: synced_at, alpha_price_tao, market_cap_tao, tao_usd, reserve_alpha, reserve_sn8_usd (SN8 part only; the Base USDC part lives in Dune SQL), treasury_tao, treasury_usd, onchain_payouts, onchain_paid_usd, paid_all_rails_usd, payouts_all_rails, total_traders, volume_30d_usd, funded_traders (added 2026-11-25; NULL before that and when the validator step is skipped). Appended only when `HISTORY_APPEND=1` (the daily job on `main`); a failure is logged and noted in the job summary, never fails the run. Read it with `dune/history.sql` (latest row per day). See "Daily history" below | the other tables of the same run |
| `dune.blockchain_explorators.hl_vault_snapshot` | 1 row: Vanta Net Exposure Vault `0x5580ac4f…57b1` on Hyperliquid: account_value_usd, pnl_all_time/30d/7d/24h_usd, volume_all_time_usd, leader_commission (share of depositor profits, 0.1 = 10%), leader_fraction, apr, followers, is_closed, as_of, synced_at. Probed 2026-11-28: $85,260, PnL −$42, 10%, 3 depositors. **Skipped (left untouched) if the API fails or returns no value**, like the validator table. Dashboard section "Hyperliquid Vault": tiles `tile_hl_value`, `tile_hl_pnl`, `tile_hl_commission` + table (`dune/hl_vault.sql`) | Hyperliquid `POST https://api.hyperliquid.xyz/info` `{"type":"vaultDetails"}` (no key, 1 call) |
| `dune.blockchain_explorators.vanta_eval_sales_daily`, `vanta_eval_sales_by_size`, `vanta_eval_sales_totals` | Vanta's **self-reported** evaluation sales (not on-chain): daily `day, usd, card_usd, crypto_usd, sales`; lifetime by account size `size_usd` (NULL = a bucket Vanta gives no size), `sales, usd`; 1 totals row `net_usd, card_net_usd, crypto_usd, sales, last_30d_usd, since, as_of, synced_at`. Probed 2026-11-28: $596,512.74 net from 2,462 sales since 2026-02-25, and the daily rows sum to exactly that. **Skipped (left untouched) if the API fails or the total is 0**, like the HL vault. Dashboard section "Evaluation Sales": tile `tile_eval_sales` (`net_usd`), weekly stacked bar chart card/crypto + cumulative line (`dune/eval_sales_weekly.sql`), totals table (`dune/eval_sales.sql`). IDs: query `eval_sales` 9207255 (viz 13261703, tile 13261707), `eval_sales_weekly` 9207257 (viz 13261706); first live run 2026-11-28. Use `/api/transparency` (`{ok, data}`), never `/data/transparency.json` (a stale fallback copy, 2026-11-18) | `GET https://www.vantatrading.io/api/transparency` (no key, 1 call, via `verify_get`) |
| `dune.blockchain_explorators.vanta_reserve_snapshot` | 1 row: reserve SN8 alpha balance, its TAO value, free TAO, TAO/USD price, total USD | `/v1/accounts/{address}`, `/v1/price?asset=tao` |

### Payout definition
- **Payouts = Vanta's official ledger** (`PAYOUTS_CSV_URL`, public, no key; same rows as `verify.json`'s `payouts` list. That list was missing from `verify.json` for a short time on 2026-11-24 (generated 10:08 UTC; back at 10:24 UTC, same 352 on-chain rows), which would have stopped the sync, so the rows now come from the CSV and `verify.json` is used for totals only). Only rows with `status=onchain` and a `tx_hash` are kept (`reference`/`withheld` rows can't be verified on-chain), from `PAYOUTS_SINCE`. They're deduplicated on (tx_hash, subaccount_id, amount_usd, ts), because one tx can pay several subaccounts. Amounts are already in USD. **Rollout order:** `vanta_payout_totals` must exist before `dune/kpis.sql` is published (it reads it), so run the sync first, then `publish.py kpis --viz --dashboard`, then `dune query run 9168090`. Bank (Stripe) payouts have no rows; they're only in `verify.json`'s lifetime total (`vanta_payout_totals`), shown as a separate tile. On 2026-11-24: $1,216,168 all rails (492 payouts, 136 bank, since 2026-04-07) vs 352 on-chain rows / $998,547 since 2026-06-01.
- The download retries network errors, 429 and 5xx up to `VERIFY_RETRIES` (3) times with 15/30/45 s backoff. Other 4xx codes fail immediately.
- **Reserve outflows** (`vanta_reserve_outflows`) are the old Taostats-based definition, kept for treasury analysis: stake events with `is_transfer=true` and `action=unstake` on coldkey = reserve (SN8 alpha moved to `transfer_address`). Incoming `action=stake` events are ignored. Transfers to **internal wallets** are excluded (`INTERNAL`): the reserve, buyback `5CXSLbyK…`, `5EjfvkK5…7jc5` (burn coldkey) and `5F6tnxzA…jw8y` (Vanta wallet). Alpha only; the reserve's TAO dust transfers are ignored. They're not trader payouts, since most of those are USDC on Base.
- `5FX6TJDE…Ehk2` (`DISTRIBUTION`, label pending Vanta confirmation) is the primary alpha distribution wallet. It gets 1,000 α about twice a day and stays in the outflows table (it isn't in `INTERNAL`).
- Free Taostats plan: `/v1/alpha/portfolio` returns 403, so the reserve balance comes from `/v1/accounts/{address}` `alpha_balances` (netuid 8, summed across hotkeys).
- **Buyback tiles** (`dune/buyback.sql`, like Vanta's dashboard): *Lifetime assets received* = Σ `usd_value` of `buy` + `transfer_in`; *Alpha deployed (USD)* = Σ `usd_value` of `transfer_out` ($298,140 on 2026-11-22; the α-count tile was removed 2026-11-24, `deployed_alpha` stays in the query). Checked 2026-11-22 against Vanta's figures: deployed 38,180.01 α is an exact match. Received is $298,826 vs Vanta's $298,415 (+0.14%; the purchases alone are $293,666). The wallet held 0 SN8 alpha. More alpha left the wallet than came in (38,180 out vs 38,096 in), probably because of staking yield.
- **Dashboard reserve** = SN8 reserve USD (`vanta_reserve_snapshot.total_usd`) + USDC held by the Base payout wallet `0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3`, computed in `dune/kpis.sql` from Dune's native Base transfers.

### Evaluation sales (revenue, added 2026-11-28)
- **Source:** `GET https://www.vantatrading.io/api/transparency` (`TRANSPARENCY_URL`): public, no key, returns `{ok, data}`, refreshed by Vanta daily at ~06:00 UTC (`data.asOfIso`). It's the feed behind https://www.vantatrading.io/transparency ("Sales of evaluations"). Fetched with `verify_get()` (same retries, raw copy saved), 1 call per run. **Never use `/data/transparency.json`**: it's the page's committed fallback snapshot and was stale (as of 2026-11-18: $514,717 / 2,218 sales vs the live $596,513 / 2,462). The page shows whichever of the two is newer.
- **Synced** (`fetch_eval_sales()` → `vanta_eval_sales_daily`, `_by_size`, `_totals`): `sales.netUsd`, `cardNetUsd`, `cryptoUsd`, `count`, `last30dUsd`, `sales.daily[]` (`date, usd, cardUsd, cryptoUsd, count`), `evaluations.bySize[]` (`sizeUsd, count, usd`; one bucket has `sizeUsd: null`, 20 sales / $15,648 on 2026-11-28). A failure or zero total skips only these tables (last good data kept).
- **Checked 2026-11-28:** the daily rows add up exactly to `netUsd` ($596,512.74) and `count` (2,462), since 2026-02-25. `dune query run` on 9207255 / 9207257 matched the page.
- **In the feed but not synced yet:** `evaluations.dailyBySize`, `passed` / `failed` / `inProgress` / `instant` / `passRatePct` (17.4% on 2026-11-18) and a daily passed/failed series, `lifespan` (median/avg days, days to pass/fail), `activeAccounts` by stage (evaluation/funded/grow/pro, with daily history), `traders` (signups, paid, new paid, daily), `funnel` (signups → paid → passed), `simulatedFunded`. This could cover the on-hold pass-rate step ("Validator data", step 3) without the validator API, but these are Vanta's own numbers, not Payout Junction's rules.
- **Caveats:** self-reported by Vanta, not verifiable on-chain (unlike payouts), so the dashboard labels it so. "Net" is Vanta's word; it's probably net of refunds, but that's unconfirmed. Evaluation sales are not all of Vanta's revenue (e.g. SN8 emissions and the HL vault commission are separate), so don't call the tile "revenue".

## Daily history (append-only, added 2026-11-24)
- Each daily run on `main` writes one row to `history_out/<synced_at>.json`, appends it to `vanta_daily_history` on Dune (create-if-missing → insert, **no clear**), and the workflow copies the file to Cloud Storage: `gs://vanta-dune-history-raw/vanta/daily/YYYY/MM/<synced_at>.json`. The bucket is the source of truth; the file is also kept in the run's `sync-log` artifact.
- **GCP:** project `vanta-dune-history` (number 467672423561), bucket `vanta-dune-history-raw` in `europe-west1`, private, versioned. GitHub logs in keylessly (Workload Identity Federation pool `github`, provider `github-repo`, accepted only for this repo on `refs/heads/main`) as `vanta-sync@vanta-dune-history.iam.gserviceaccount.com`, which may only create and read objects in that bucket (no overwrite or delete). Repo variables: `GCP_WIF_PROVIDER`, `GCP_SA_EMAIL`, `GCS_BUCKET`. Manual runs from another branch skip history (login would be refused).
- **Local runs don't append** (`HISTORY_APPEND` unset), so they never add extra rows. Don't set it locally.
- **Duplicates:** a rerun on the same day adds a second row. Queries must take the latest row per day (`dune/history.sql`).
- **Rebuild** (bad row, schema change): `gcloud storage cp -r gs://vanta-dune-history-raw/vanta/daily ./scratch/history && python3 sync_dune.py --rebuild-history scratch/history` (refuses an empty folder). To change columns: update `HISTORY_SCHEMA` and `history_row()`, add the new field to old files if needed, then rebuild.
- `dune/history.sql` isn't on the dashboard yet: add it to `QUERIES` in `publish.py` and `dashboard.json` once a few days of rows exist.

## Raw landing (added 2026-11-24, step 1 of the DuckDB move)
- Every API response of a run (Taostats, `verify.json`, `payouts.csv`, validator `/collateral/`) is saved untouched to `raw_out/<YYYYMMDDTHHMMSSZ>/NNN_<source>_<path>.json.gz`: an envelope `{source, url, params, fetched_at, body}`. Saved from inside `taostats()`, `verify_get()` and `validator()`, so it costs **no extra API calls** and never touches Dune. `/miner-positions` (per-trader positions, ~1 GB parsed) is never stored (`RAW_SKIP`). A failed save only logs a warning.
- Text bodies (`payouts.csv`) are also written byte-for-byte to their own `<NNN>_vanta_verify_payouts_csv.csv.gz` (envelope `body_file`), so DuckDB can `read_csv` them; `verify.json` is stored parsed. The `vanta_network_snapshot` aggregate row is landed as `<NNN>_derived_vanta_network_snapshot.json.gz`, because positions aren't stored and dbt can't recompute it.
- Burns: raw runs hold only the last ~2 h, so the workflow also copies the full burns cache, gzipped, to `gs://vanta-dune-history-raw/vanta/seed/YYYY/MM/DD/sn8_burns_<run>.json.gz` (~2 MB raw per run, much less gzipped). dbt takes the newest seed plus raw burn pages.
- **Idempotency.** Run folders are `<UTC start>_gh<run_id>-<attempt>` (`RAW_RUN_ID`, set by the workflow; `_local` for local runs); every envelope carries `run`. All GCS copies use `--no-clobber` and the account can't overwrite, so re-copying is a no-op and nothing is ever replaced. Raw stays append-only on purpose: reruns add a new folder, and **the dbt models make results idempotent** by reading only the newest run per day and deduplicating on keys (see `docs/dbt-duckdb-plan.md`, "Idempotency rules"). Daily history keeps the same rule (newest row per day, `dune/history.sql`).
- Only `main()` turns it on (`_raw["dir"]`), so tests and imports never write files. Local runs write `raw_out/` (git-ignored) but don't upload.
- On `main` the workflow copies it to `gs://vanta-dune-history-raw/vanta/raw/YYYY/MM/DD/<run>/`, also after a failed sync, with `continue-on-error` so a copy problem never fails the job.
- Next: DuckDB + `dbt-duckdb` staging models over these files, then a shadow comparison against the uploaded tables (no Dune calls) before any switch-over. Keep the SQL portable so BigQuery can read the same GCS files later.

## Dashboard (saved on Dune, reproducible)
Public dashboard: https://dune.com/blockchain_explorators/vanta-trading-payouts-reserve (id 223302, created 2026-11-21).
- `dune/*.sql` holds the saved queries, one file per query: `network.sql` (total traders + 30-day volume, from `vanta_network_snapshot`), `treasury.sql` ("Treasury reserve" tile + table, from `treasury_reserve`), `kpis.sql` (payout count, subaccounts paid, total/avg/median/largest/last-30-days in USD, plus the reserve in SN8 and USDC), `top_payouts.sql`, `last_payouts.sql`. `traders_daily.sql` (bar chart of total traders per day) was removed from the dashboard on 2026-11-28; the SQL file and saved query 9207145 remain but aren't in `QUERIES`. `payouts_weekly.sql` (added 2026-11-28) feeds a chart: weekly on-chain payouts (black columns) + cumulative (grey line, right axis); a QUERIES entry whose options have `globalSeriesType` is created as a chart, not a table. Layout since 2026-11-28: section headers (Payouts, Evaluation Sales, Reserve & Treasury, Network, Buyback, Proof of Payments) with each section's tiles and tables below them; definitions live in the headers, tile labels stay short.
- `dune/publish.py` publishes them with the `dune` CLI: it creates each query, a table viz per query, and the dashboard only if they are missing. Otherwise it runs `dune query update` with the SQL. IDs are kept in `dune/ids.json` (kpis 9168090, network 9168488, top_payouts 9168092, last_payouts 9168094; viz 13221006/13221476/13221008/13221011; counter tiles `tile_total_paid` 13223426 ("Onchain Payouts (bank withdrawals excluded)"), `tile_total_paid_all` 13235667 (all rails incl. bank, created 2026-11-24), `tile_reserve` 13223427, `tile_traders` 13223428; buyback query 9171038, viz 13224020, tiles `tile_buyback_received` 13224022, `tile_buyback_deployed_usd` 13224025; `tile_volume` 13224062 = 30-day trading volume in $B; treasury query 9178327, viz 13231042, tile `tile_treasury` 13231045 (added 2026-11-23); the explanation of the network numbers is in README.md). Don't delete it, or reruns create duplicates.
  - `python3 dune/publish.py --dry-run` prints the planned calls (0 API calls).
  - `python3 dune/publish.py kpis` updates one query (1 call). With no args it updates all 7 (7 calls). Creating from scratch is 13 calls (the dashboard is created, then one update places the widgets, since `create` can't set positions).
  - `--viz` also pushes each table's column options (+1 call per query). `--dashboard` re-sends **every** widget from `dune/dashboard.json`, because Dune replaces ALL widgets on update (+1 call). Example: `publish.py --dashboard none` makes only the dashboard call.
  - **`dune/dashboard.json` is the dashboard layout's source of truth:** all text widgets (the Vanta Network logo and profile blocks, the intro) and each visualization's position and size, keyed by query. Edit it for layout changes. Queries missing from it are appended at the bottom, never dropped.
  - **Edited the dashboard on dune.com?** Run `publish.py --pull-dashboard none` (1 call) first. It saves the live layout into `dashboard.json`; commit that before any `--dashboard` update, or the manual edits are overwritten. It refuses to save if the dashboard has a visualization that isn't in `ids.json`.
  - Calls are spaced `GAP` = 10 s apart.
- **Payouts in USDC on Base** (renamed 2026-11-28 from "Payouts verified on-chain"; `dune/verify_payouts.sql`, added 2026-11-28, section "Proof of Payments"): per tx_hash, the Base USDC ledger rows (`vanta_payouts`) are matched to Base USDC `tokens.transfers` from the payout wallet `0xdfbe…1ab3`. A tx counts as verified if on-chain USDC is within $10 of the ledger (rounding/fees; 2 txs differ by $8.88 and $0.40). SN8 payouts on Bittensor aren't checked (not indexed by Dune). IDs: query `verify_payouts` 9207337 (viz 13261790), tile `tile_verified` 13261791 (verified USD). First run 2026-11-28: 329/329 Base payouts, $954,219.
- The median is exact (sorted array), not `approx_percentile`.
- **Display formatting lives in the SQL** (`round(...)`, volume in USD bn): the CLI has no documented number format for table columns. Every query column must be listed in the viz options in `publish.py` (`cols(..., hidden=(...))`); unlisted columns show with their raw names.
- **Run the queries after publishing.** Visitors who aren't logged in see each query's *last saved result*; a query that was never run shows "Click Run to get results" (this happened to top/last payouts until 2026-11-22). **Scheduled refresh (set 2026-11-24 in the Dune UI):** every query on the dashboard re-runs daily at 08:00–08:30 UTC (Medium tier, ~173 credits/month, about 4% of the quota, no expiry), after the 06:17 UTC sync (started by Cloud Scheduler since 2026-11-28; before that the GitHub cron ran 9–12 h late, so the refresh used the previous day's data), so daily syncs need no manual run. New queries on the dashboard are included automatically. After `publish.py` or a manual sync outside the schedule, still run each changed query once (`dune query run <id>`, 1 call each) to show it right away.
- **Budget Dune calls, be gentle.** The free plan returns 429 on API query execution (`dune query run-sql` / `run`) after a few runs, and on bursts of upload calls. On 2026-11-21 an 18-call upload burst got a 429; `sync_dune.py` now waits `DUNE_GAP` = 2 s between upload calls and backs off 60 s on 429. Keep each session to about 10 Dune CLI calls, and check results in the Dune UI. Queries re-execute when the dashboard is viewed or refreshed there.
- **Verified 2026-11-21** (`dune query run 9168090`, ledger definition): 325 payouts, $954,656 total, avg $2,937, median $624, largest $100,111, last 30 d $175,775, 157 subaccounts. Reserve $207,151 = SN8 28,999.5 α ($205,809) + $1,342.10 USDC. This matches `verify.json` exactly. Payout Junction (payoutjunction.com/firms/vanta-trading, same scope: on-chain only, no bank) showed 320 / $949,704 / median $604 / the same top 10, 30 d $175,288, reserve $204,654 incl. $1,342 USDC. The 5-payout / ~$5k gap is on their side, and their reserve was read about an hour earlier at a lower TAO price.
- **Big-number tiles** (`TILES` in `publish.py`, added 2026-11-22): counter vizzes on existing queries (Total paid = `kpis.total_usd`, Reserve = `kpis.reserve_usd`, Traders = `network.total_traders`), in a row at the top of the dashboard. No extra SQL or query runs. `publish.py tiles` handles only the tiles; `publish.py kpis` also handles that query's tiles. `--viz` re-sends their options.
- To add a widget: add `dune/<key>.sql` and an entry in `QUERIES` in `publish.py`, run `publish.py <key>` (creates the query and viz), then `publish.py --dashboard none` to place it.
- The old Dune table `vanta_reserve_payouts` (alpha-outflow definition) was deleted on 2026-11-21 (`DELETE /v1/uploads/...`). Other tables in the `blockchain_explorators` namespace (`dm_*`, `raw_node_fills_*`) belong to other projects, so never clear or delete them.

Last successful run (from `sync.log`): 2026-11-03 — snapshot 1 row, pool_history 625 rows (2025-02-14 → 2026-11-02), alpha_burns 3,556 rows (2026-01-31 → 2026-11-02), 7 Taostats calls, 89 s. 2026-11-21: first run with the payouts/reserve tables, OK in 150 s with 12 Taostats calls: payouts 381 rows, reserve 1 row. 2026-11-21 (later): first run with `vanta_network_snapshot`, OK in 251 s (12 Taostats calls, one Dune 429 absorbed by the 60 s backoff): 5,729 traders, $2.46B 30-day volume (2026-10-21 → 2026-11-20, lag 24.1 h); verified with `dune query run 9168488`. 2026-11-22: first CI run with the validator step (manual dispatch), OK in 525 s: 5,740 traders, $2.42B (2026-10-22 → 2026-11-21). No burns cache was found, so it backfilled in full (33 Taostats calls); it saved `sn8-burns-45007423360` for the next run. 2026-11-23: first run with `treasury_reserve`, OK in 304 s (15 Taostats calls, one Dune 429 absorbed): treasury 39,287 TAO ≈ $7.72M (query 9178327), 5,807 traders, $2.27B 30-day volume. 2026-11-24: first run reading `payouts.csv` + `vanta_payout_totals`, OK in 306 s (15 Taostats calls, one Dune 429 absorbed): 352 on-chain payouts $998,547; all rails $1,216,168 (492 payouts); reserve $178,444; 5,828 traders, $2.29B 30-day volume; verified with `dune query run 9168090`. The earlier run found 381 payouts (2026-08-10 → 2026-11-21, 165 recipients) and a reserve of ~29.7k α (~$204k).

## Units and conversions
- Taostats returns TAO/alpha amounts in **rao** (1 TAO = 1e9 rao); `rao()` divides by 1e9 using `Decimal`.
- `price` / `alpha_price_tao` is already in TAO per alpha (no conversion).
- Timestamps are normalised to `YYYY-MM-DDTHH:MM:SSZ` (UTC).

## Design details / gotchas
- **Rate limit:** Taostats allows ~5 calls/min. The client keeps ≥13 s between calls, backs off 60 s on HTTP 429 (up to 4 retries) and retries 5xx twice after 30 s. A local incremental run takes ~3 min (12 Taostats calls); don't parallelise calls.
- **Pagination:** `limit=200`, follows `pagination.next_page`, capped at 100 pages.
- **Burns are incremental:** cached in `state/sn8_burns.json` keyed by `block|extrinsic_id|hotkey|coldkey|amount`. Each run re-fetches from (max cached block − 600 blocks, ~2 h) to catch late indexing; the cache is written atomically (`.tmp` + `os.replace`).
- **Safety check:** if pool history, burns, ledger payouts, the all-rails payout total, reserve outflows or buyback events come back empty, or the reserve alpha balance or the treasury total is 0, the run aborts **before** clearing Dune tables.
- **Sanity checks (added 2026-11-28, `sanity_check()`):** run right after the emptiness check, also before any Dune clear. They compare this run with the last fully successful run's headline numbers in `state/last_good.json` (counts and totals only, written atomically at the end of a successful run, restored with the `state/` cache in CI; missing or unreadable file = day-on-day checks skipped with a warning, next good run writes it). The run aborts (exit 1, job summary "Sync aborted: sanity check failed", Dune untouched, baseline not moved) if: on-chain payout rows or `traders_paid` go down, on-chain or all-rails paid USD go down by more than $1; burns / outflows / buyback / pool-history rows drop by more than 1%; reserve alpha, treasury TAO, alpha price or TAO/USD move more than ±60%; the CSV's on-chain rows differ from `verify.json` `verifiable_rewards` by more than 5% (353 = 353 on 2026-11-28; note `crypto_rewards` is a *count* incl. pre-June payouts, not USD); or on-chain USD exceeds the all-rails total. Eval sales (optional) are checked separately: if the daily rows don't add up to `net_usd` (±$1) or the total / sale count goes down, only the eval-sales tables are skipped. Thresholds are the `SANITY_*` constants. **Override:** after a real, large change, run once by hand with `SANITY_OVERRIDE=1` (logs the reasons, continues, and the new numbers become the baseline). Never set it in the workflow.
- **Optional tables** (HL vault, eval sales) upload after the daily history row, via `optional_upload()`: an empty table is left untouched (never cleared) and a Dune error is logged + noted in the job summary without failing the run.
- **Insert verification:** raises if Dune's `rows_written` differs from the rows sent.
- **Dune plan:** private uploads return HTTP 402 ("Private data uploads are not enabled for this account"), so tables must stay public (`DUNE_PRIVATE=0`).
- Pool history is de-duplicated by `block_number`.

## Files in this folder
- `sync_dune.py` — the sync script (only code that matters).
- `dune/` — saved dashboard queries (`*.sql`), `publish.py`, `ids.json`, `dashboard.json` (layout and text widgets). `dune/howtodune.md` is Dune's "Writing Efficient Queries" guide (docs.dune.com): use partition filters (`block_date`, `blockchain`) on big tables such as `tokens.transfers`, as `kpis.sql` does.
- `test_publish.py` — offline tests for `dune/publish.py`.
- `dbt/` — medallion models on DuckDB (**dbt Core 1.12 + dbt-duckdb, never dbt Fusion 2.x**; run via `dbt/dbt.sh`). Skeleton, bronze sources and 12 silver `stg_*` models with tests, source freshness checks (`dbt/dbt.sh source freshness`: warn 30 h, error 54 h) (steps 2–3 of `docs/dbt-duckdb-plan.md`); not used by the sync or CI yet. See `dbt/README.md`.
- `docs/metrics.md` — metric definitions, the single source of truth for every dashboard number (incl. planned "Funded traders"). Update it first when a definition changes.
- `docs/validator_api.md` — Vanta validator REST API field notes (probed 2026-11-21): endpoints, errors, sizes, freshness, matches with Vanta's metrics page.
- `docs/append-snapshot-history.md` — original plan for the daily history (implemented 2026-11-24 as `vanta_daily_history`); ledgers keep full replace.
- `test_sync_dune.py` — offline unit tests.
- `.env` — API keys: `TAOSTATS_API_KEY`, `DUNE_API_KEY`, and `VALIDATOR_API_KEY` for the validator data step (never commit or print).
- `sync.log` — run log (appends each run).
- `state/sn8_burns.json` — local burns cache (delete or use `--full` to rebuild).
- `state/last_good.json` — sanity-check baseline (headline numbers of the last successful run; safe to delete, the next good run rewrites it).
- `openapi.json`, `llms.txt` — Taostats API reference captured during development.
- `taostats.md` — Taostats "Docs for AI agents" guide (`.md` page twins, `llms.txt`, MCP at `https://mcp.taostats.io/`, key hygiene).
- `CLAUDE.md` — Claude Code instructions (imports this file).
- Related planning docs (validator REST API, broader Dune plan) live in `/Users/genkisudo/Documents/vanta/docs/`.

## Validator data

The MVP is live. `fetch_network_snapshot()` writes `vanta_network_snapshot` (total traders + 30-day volume). First live fetch: 5,729 traders, $2.46B (2026-10-21 → 2026-11-20); Vanta's page showed 5,704 and $2.33B (its window and timing differ). Merged to `main` (PR #5), synced and on the dashboard (widget "Network: traders & 30-day volume", query 9168488). Probe notes: `docs/validator_api.md`. The daily workflow passes `VALIDATOR_API_KEY` into the sync step. Safeguards: skipped if the key is missing, the API fails, the data is empty, or the newest order is older than `MAX_VALIDATOR_LAG_H` (72 h); malformed orders are ignored. A skip leaves the Dune table untouched and the run exits 0. On GitHub Actions it also appends a job summary (`GITHUB_STEP_SUMMARY`) so the green run still shows the skip. Pass rate and elimination reasons are not built yet.

**Source.** `https://validator.mainnet.vantatrading.io`, header `Authorization: Bearer <key>`. Reference: `/Users/genkisudo/Documents/vanta/docs/learn_validator_api.md` (endpoints, auth, tiers) and `dune_plan.md` (table plan). The key is **tier 0**, so position data has a **24 h delay**. Aggregates are unaffected.

| Endpoint | Auth | Use |
|---|---|---|
| `GET /statistics?checkpoints=false` | key | One row per miner/subaccount: scores, engagement, volume. Gzipped snapshot; `checkpoints=false` keeps it small |
| `GET /eliminations` | key | Eliminated accounts + reason (drawdown / daily loss, inactive, deregistered…) |
| `GET /hl-leaderboard` | none | `summary`: totalTraders, fundedTraders, inChallenge, eliminated, totalVolume |
| `GET /challenge-period/<hotkey>`, `GET /miner-hotkeys` | key | Evaluation state per account; joins to statistics |

**Metrics to add (Payout Junction parity).**
- Pass rate = passed ÷ (passed + failed), all-time and for the last 7/30/90 days. Running evaluations don't count. On 2026-11-21 Payout Junction showed 14.4% (527 of 3,658).
- Evaluations started / running / finished. Funded and still trading, and funded then eliminated (PJ: 74 and 453).
- How evaluations end: passed, drawdown or daily loss limit, inactive, not recorded, deregistered.
- Pass rate by account size ($5K, $10K, $25K, $50K, $100K).
- Payout Junction counts an account promoted to Pro as a pass of the evaluation it came from, and leaves out direct-Pro and Instant Funded accounts. Match these rules or label the difference.

**Plan (keep it simple, same pattern as the existing fetchers).**
1. ~~Add `VALIDATOR_API_KEY` to `.env`, as a GitHub Actions secret, and to the sync step's `env`~~ (done 2026-11-21). The workflow passes `VALIDATOR_API_KEY: ${{ secrets.VALIDATOR_API_KEY }}`.
2. ~~Probe the API and ship the MVP snapshot (`vanta_network_snapshot`: total traders + 30-day volume)~~ (done 2026-11-21). Optional override: `VALIDATOR_URL`.
3. Probe the pass-rate endpoints and save sample responses to `scratch/` first (field notes can be wrong; the responses win). Then write `fetch_validator_*()` → new tables, e.g. `vanta_validator_snapshot` (1 row of today's aggregates) and `vanta_evaluations` (1 row per account: size, status, start/end time, end reason). The per-account rows give 7/30/90-day windows without needing daily history.
4. Write `dune/pass_rate.sql` etc., then `publish.py <key>` and `publish.py --dashboard none` (be gentle with Dune: about 10 calls a session).
5. Cross-check against Payout Junction, as was done for payouts.

**On hold (decided 2026-11-24):** step 3, pass rate and evaluation tables, isn't needed for now. Current work is the dbt + DuckDB move (`docs/dbt-duckdb-plan.md`).

**Rules.** Publish **aggregates only**: no per-trader positions or P&L, per Vanta's terms (`dune_plan.md`). Account-level status rows are okay only if they hold no positions. **If the validator API fails, returns nothing usable, or is stale, skip only the validator tables** (decided 2026-11-21). Log a warning, append a GitHub Actions job summary when `GITHUB_STEP_SUMMARY` is set, leave those Dune tables untouched (keep the last good data, never clear them), and keep updating payouts, reserve and the SN8 tables as normal. The run exits 0. An empty pool history, burns list, payout ledger, outflow list, or a zero reserve alpha balance still aborts before any Dune clear, as before.

## Planned: dbt + Prefect (dbt in progress, Prefect not started)
The project is moving to **dbt** (modelling) and **Prefect** (orchestration). **Status 2026-11-24:** raw landing to GCS is live, and the dbt Core + DuckDB project in `dbt/` has bronze sources and silver models (steps 1–3 of `docs/dbt-duckdb-plan.md`, which is the detailed, current plan). **Resume here:** step 4, rest of the gold models (payouts, totals, reserve, treasury, outflows, buyback and `kpis_payouts` are done and match production; SN8 + network marts remain). Prefect isn't set up yet. The section below is the original target shape.

**Why.** Today one script does extract, transform and load, and Dune SQL holds the metric logic (`dune/*.sql`). That's fine for 7 tables, but metric definitions (pass rate, 30-day volume, reserve) are spread between Python and SQL, there are no data tests, and scheduling/retries live in a GitHub Actions cron plus hand-written retry loops.

**Target split.**
| Layer | Tool | What moves there |
|---|---|---|
| Extract + load raw | Python tasks in **Prefect** flows | `fetch_*` functions become `@task`s with Prefect retries (replacing the hand-written 429/5xx loops) and the "skip only the validator tables" rule as a separate subflow that may fail without failing the run |
| Raw storage | **DuckDB** first (decided 2026-11-21; `dbt-duckdb`), persisted between runs via Actions cache or object storage. Move to BigQuery only if several consumers need SQL access or the history grows large | Untouched API responses with `ingested_at`, which also gives history (daily trader counts, volume over time) instead of 1-row snapshots |
| Transform + test | **dbt** | `stg_*` models (one per source: taostats, verify.json, validator) → `fct_payouts`, `fct_network_daily`, `kpis`. dbt tests: `not_null`, `unique` on tx_hash+subaccount, freshness on `synced_at`, row-count and accepted-range checks (replace the in-script empty-data check) |
| Publish | Prefect task | Upload the final dbt models to Dune (same `replace_table` upload API), then optionally `publish.py` |
| Schedule + alerts | **Prefect** deployment | Daily schedule, retries, run history, failure notifications; GitHub Actions keeps only the offline tests |

**Constraints to keep.** Dune stays the public dashboard (it doesn't index Bittensor, so we still upload). Free-plan limits stay: Taostats ~5 calls/min, Dune about 10 CLI calls a session, private uploads 402. Publish aggregates only from the validator API. dbt can't run *on* Dune uploads (no dbt adapter for Dune's upload API), so dbt runs on our own store and Dune gets the finished tables.

**Order of work (when started).** 1) Wrap the current fetchers as Prefect tasks without changing behaviour. 2) Land raw JSON + a DuckDB file (single writer, so one run at a time, which the workflow's `concurrency` already enforces). 3) Port the Python transforms to dbt staging models with tests. 4) Move `dune/*.sql` metric logic into dbt marts, keeping the Dune queries as thin `SELECT`s. 5) Replace the GitHub cron with a Prefect deployment.

## Ideas / not done
- CI: `.github/workflows/ci.yml` (added 2026-11-28) runs on every PR and push to `main`: `ruff check .` (errors only, rules in `ruff.toml`), the offline tests and `publish.py --dry-run --viz --dashboard` (0 Dune calls). No secrets, no API calls. Not a required check (branch protection needs GitHub Pro on a private repo).
- Scheduler: GitHub Actions `.github/workflows/sync.yml`. **Primary trigger (added 2026-11-28): Google Cloud Scheduler** job `vanta-sync-daily` (project `vanta-dune-history`, `europe-west1`) POSTs a `workflow_dispatch` on `main` at 06:17 UTC, using a fine-grained PAT (this repo only, Actions read/write) stored in the job's `Authorization` header (Scheduler can't read Secret Manager; renew the PAT before it expires). GitHub's own cron (`17 6 * * *`) stays as a backup, because it started 9–12 h late on every run 2026-11-23..28 (15:33–18:12 UTC, after Dune's 08:00 refresh). A `guard` job skips a backup cron run if a run already succeeded today (UTC), so it never adds a second history row; dispatches always run. Also runs on manual dispatch (repo `genkisudo/vanta-network-dune-dashboard`, private; secrets `TAOSTATS_API_KEY`, `DUNE_API_KEY`, `VALIDATOR_API_KEY`). It runs the tests, restores `state/` (the burns cache) with `actions/cache` (a new key per run, restored by prefix), then runs `sync_dune.py` incrementally. If the cache is missing it backfills in full. The first run (`--full`, no cache, 2026-11-21) took 424 s with 33 Taostats calls and no 429s. It doesn't touch the Dune queries or dashboard; Dune's scheduled refresh at 08:00 UTC re-runs them.
- Only SN8; generalise `NETUID` / table names to sync other subnets.
- Reserve history: tracked daily since 2026-11-24 in `vanta_daily_history` (not charted yet) and the buyback wallet / EVM collateral contract.

## Metrics for the final dashboard (MVP, all in `dune/kpis.sql`, `top_payouts.sql`, `last_payouts.sql`)
- Top 10 largest single payouts
- Last 10 payouts
- Average payout
- Median payout
- On-chain reserve = SN8 tokens held × SN8's on-chain pool price (TAO/α) × current TAO/USD, + USDC in the Base payout wallet.

Track data since 1 June 2026 (`PAYOUTS_SINCE`).

## Wallets

Buyback wallet: 5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK

https://taostats.io/account/5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK/transactions

Vanta Trading reserve wallet (SN8 held to pay Vanta Trading traders): 5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn

**Roles per the user (2026-11-28):** `5EBzTWPQ…EmuYn` (`RESERVE` in code) is the **Vanta Trading miner wallet**, used for buybacks, burns and alpha transfers related to Vanta Trading activity. `5F6tnxzAAxbhaWRmeUmB63JEM3VXBNSmqb3AwYJVDStQjw8y` (`TREASURY`) is the **SN8 owner / primary address**: in Bittensor subnets the owner address is the project's main treasury/control wallet. The code constants and dashboard labels ("Reserve", "Treasury reserve") stay as they are (decided 2026-11-28: do not rename).

Base USDC payout wallet (pays traders): 0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3 (checked 2026-11-28: it sent all 12 sampled Base payouts from `payouts.csv`; it has EIP-7702 delegation code)

Base USDC eval-payment collection wallet (sweep wallet for evaluation purchases paid in crypto): 0xEd1ef9054A7E3A3F1274F3d5e5445d2fbe8Ef509. **Confirmed on-chain 2026-11-28 from an example the user gave:** the buyer `0xa6d9…3511` paid 21 USDC to a one-off deposit address `0x39ec547b1e7d4096fcb700fff6e36f3127da4232` (tx `0x612ec69a4b657a275c35965ded0ae0cb1bea3881bad267540764c67ad4ffea21`, 2026-11-26 15:55 UTC, block 62,590,900), which was swept to this wallet ~80 min later (tx `0xc4a69849ad5c816e37b5472a73b6ddb31d469f089c616b090461c13ead2e3c09`, block 62,593,298, 21 USDC). Flow: buyer → per-order deposit address → this wallet. It is **not** a payout wallet: it never appears in `payouts.csv` and has no USDC transfers with the payout wallet 0xdfbe…1ab3. **Don't sum its inflows as Vanta's eval sales:** it's a plain wallet (EOA, ~5,548 txs sent), active since 2026-11-12, with 9,629 USDC transfers in from 6,570 addresses (median $13) and 8,331 out to 1,430 addresses, ~$2.75M each way in 16 days (Dune `tokens.transfers`), far more than Vanta's total crypto eval sales ($208,784 since 2026-02-25, `/api/transparency`). So it probably also handles other merchants or flows (e.g. a payment processor's sweep wallet). Not used in any metric. To verify crypto sales on-chain, count only sweeps from deposit addresses that received a buyer payment and compare with `vanta_eval_sales_daily.crypto_usd` (not built).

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
