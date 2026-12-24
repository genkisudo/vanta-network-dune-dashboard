# Vanta Trading Payouts & Reserve: Dune Dashboard

Tracks **Vanta Trading** (Bittensor subnet 8) trader payouts and the on-chain reserve, and publishes them to a public Dune dashboard:
**https://dune.com/blockchain_explorators/vanta-trading-payouts-reserve**

Dune doesn't index Bittensor, so a small Python sync pulls the data from APIs and uploads it to Dune as tables.

## How it works today

```mermaid
flowchart LR
  V[vantatrading.io<br/>payouts.csv, verify.json,<br/>api/transparency] --> S
  T[Taostats API<br/>SN8 pool, burns, reserve,<br/>conviction, extrinsics] --> S
  VA[Vanta validator API<br/>traders, 30-day volume] --> S
  HL[Hyperliquid API<br/>vaultDetails] --> S
  S[sync_dune.py<br/>GitHub Actions, daily 06:45 UTC<br/>via Cloud Scheduler] -->|Python-sourced tables| D[(Dune uploaded tables<br/>blockchain_explorators.*)]
  S -->|raw_out + seed| DBT[dbt Core + DuckDB in CI<br/>bronze → silver → gold<br/>shadow compare + upload_marts.py]
  DBT -->|DBT_TABLES<br/>with Python fallback| D
  B[(Dune native Base data<br/>USDC payout wallet)] --> Q
  D --> Q[dune/*.sql saved queries]
  Q --> DB[Dune dashboard]
  P[dune/publish.py] -.creates / updates.-> Q
  S -->|raw API responses,<br/>seeds, history row| G[(Cloud Storage<br/>vanta-dune-history-raw)]
```

17 fully-replaced tables plus 1 append-only history table (**18 tables total**):

| Dune table | Contents | Source |
|---|---|---|
| `vanta_payouts` | On-chain trader payouts in USD (first on-chain row 2026-06-30; subaccount 2753 excluded) | `verify/payouts.csv` |
| `vanta_payout_totals` | Vanta's lifetime payout total, on-chain + bank (Stripe), with payout counts per rail | `verify.json` |
| `vanta_sn8_payout_verification` | Per-row on-chain verification of SN8 (Bittensor) ledger payouts (2-hop trace from reserve) | Taostats `/v1/extrinsics` + outflows |
| `vanta_reserve_snapshot` | Current reserve: SN8 alpha, free TAO, USD value | Taostats `/v1/accounts`, `/v1/price` |
| `vanta_reserve_outflows` | SN8 alpha transfers out of the reserve, internal wallets excluded (treasury movements, not payouts) | Taostats `/v1/subnets/stake-events` |
| `treasury_reserve` | Total balance of Vanta wallet `5F6tnxzA…jw8y`: free TAO, SN8 and other alpha in TAO, USD value | Taostats `/v1/accounts`, `/v1/price` |
| `vanta_conviction_snapshot` | Owner wallet SN8 conviction lock (perpetual alpha locked, TAO and USD value; already inside treasury) | Taostats `/v1/subnets/conviction` |
| `vanta_conviction_history` | Daily SN8 conviction lock history of the owner wallet (feeds the SN8 Token Locks & Burns hero section) | Taostats `/v1/subnets/conviction/history` |
| `taostats_sn8_snapshot` | Latest pool state and 24h market stats | Taostats `/v1/subnets/pools*` |
| `taostats_sn8_pool_history` | Daily pool snapshots | Taostats `/v1/subnets/pools/history` |
| `taostats_sn8_alpha_burns` | Every SN8 `burn_alpha` call | Taostats `/v1/subnets/burns` |
| `vanta_buyback_events` | Every SN8 stake event of the buyback wallet (buys, transfers in/out) | Taostats `/v1/subnets/stake-events` |
| `vanta_network_snapshot` | Total traders, funded traders (eliminated included), and 30-day trading volume (USD) | Validator `/collateral/`, `/eliminations`, `/miner-positions?tier=0` |
| `hl_vault_snapshot` | Vanta Net Exposure Vault on Hyperliquid: account value, PnL, volume, leader commission | Hyperliquid `POST /info` (`vaultDetails`) |
| `vanta_eval_sales_daily` | Daily evaluation sales (USD, card/crypto, count; self-reported by Vanta) | `vantatrading.io/api/transparency` |
| `vanta_eval_sales_by_size` | Lifetime evaluation sales by account size (self-reported) | `vantatrading.io/api/transparency` |
| `vanta_eval_sales_totals` | Lifetime evaluation sales totals (net USD, card/crypto, 30d; self-reported) | `vantatrading.io/api/transparency` |
| `vanta_daily_history` | **Append-only:** one row per day (SN8 price, reserve, treasury, conviction lock, payouts, traders, volume), also copied to GCS | The same run's numbers |

Every run fully replaces each table (skipping unchanged tables via SHA-256 hash), so a rerun never duplicates rows. The exception is `vanta_daily_history`, which only grows; read it with `dune/history.sql` (latest row per day). The run stops before touching Dune if a required fetch comes back empty or fails a sanity check. The dashboard's reserve figure adds the USDC held by the Base payout wallet, read from Dune's native Base data in `dune/kpis.sql`.

## Where each dashboard number comes from

There are five sources. **Taostats** is a Bittensor block explorer API: it covers everything held or moved on Bittensor (SN8 alpha, TAO, conviction locks, burns). The **Vanta validator API** is Vanta's own trading-network API: it covers traders and trading activity. **Hyperliquid** covers the Vanta Net Exposure Vault. Vanta's **payout ledger** (`verify.json` / `payouts.csv`) covers payouts, and Vanta's **transparency feed** has evaluation sales (self-reported).

| Dashboard metric | Source | Endpoint / table | Notes |
|---|---|---|---|
| **SN8 Token Locks & Burns** (hero section: Locked + Burned USD/α, 30-day increase, % of 21M max supply, monthly locked+burned area chart, monthly burns bar chart) | **Taostats API** | `/v1/subnets/conviction/history`, `/v1/subnets/burns`, `/v1/subnets/pools` → `vanta_conviction_history`, `taostats_sn8_alpha_burns`, `taostats_sn8_snapshot` | Combines owner wallet perpetual conviction locks with cumulative `burn_alpha` calls (`dune/locks_burns.sql`, `locks_burns_monthly.sql`, `burns_monthly.sql`) |
| Total Payouts (incl. bank withdrawals) | **Vanta payout ledger** | `vantatrading.io/verify.json` `counters.paid_to_date_usd` → `vanta_payout_totals` | Vanta's official lifetime total since 2026-04-07: on-chain + bank (Stripe). Bank payouts can't be verified on-chain |
| Onchain Payouts (bank withdrawals excluded), payouts, subaccounts paid (subaccounts, not traders), average, median, largest, last 30 days, top 10, last 10 | **Vanta payout ledger** | `vantatrading.io/verify/payouts.csv` → `vanta_payouts` | Public, no key. First ledger row 2026-06-23, first on-chain payout 2026-06-30 (USDC on Base, SN8 on Bittensor); bank withdrawals excluded. Subaccount 2753 (buyback wallet) excluded. The current week on the chart is partial |
| Evaluation sales (tile), evaluations sold, weekly sales chart (card / crypto) | **Vanta transparency feed** | `vantatrading.io/api/transparency` `sales` → `vanta_eval_sales_daily`, `vanta_eval_sales_by_size`, `vanta_eval_sales_totals` | Public, no key. Net USD since 2026-02-25, **self-reported by Vanta, not on-chain**. Not all of Vanta's revenue. Don't use `/data/transparency.json` (stale fallback). See [docs/metrics.md](docs/metrics.md) |
| On-chain reserve: SN8 part (α balance, USD value) | **Taostats API** | `/v1/accounts/{reserve}` (α balance and its TAO value), `/v1/price?asset=tao` (TAO/USD) → `vanta_reserve_snapshot` | (α value in TAO + free TAO) × TAO/USD |
| On-chain reserve: USDC part | **Dune's own Base data** | `tokens.transfers` in `dune/kpis.sql` | USDC held by the Base payout wallet. About $59 on 2026-12-14, so the reserve tile is mostly SN8 alpha |
| Treasury reserve (wallet `5F6tnxzA…jw8y`) | **Taostats API** | `/v1/accounts/{wallet}` (free TAO + alpha on every subnet, valued in TAO), `/v1/price?asset=tao` → `treasury_reserve` | Total TAO × TAO/USD. Separate from the on-chain reserve above |
| Locked in conviction | **Taostats API** | `/v1/subnets/conviction` (netuid 8, owner wallet only) → `vanta_conviction_snapshot` | SN8 alpha that wallet has locked to its own hotkey. The lock is already inside the treasury. Perpetual: it cannot be unstaked. USD = locked TAO × TAO/USD |
| Buyback: lifetime assets received, alpha deployed (USD) | **Taostats API** | `/v1/subnets/stake-events` (buyback wallet) → `vanta_buyback_events` | USD valued when each event settled |
| SN8 market data: pool price, market cap, liquidity, burns, reserve outflows | **Taostats API** | `/v1/subnets/pools*`, `/burns`, `/stake-events` → `taostats_sn8_*`, `vanta_reserve_outflows` | Uploaded for analysis |
| Total traders | **Vanta validator API** | `/collateral/` → `vanta_network_snapshot` | Trader subaccounts with collateral, eliminated included |
| Funded traders | **Vanta validator API** | `/collateral/` + `/eliminations` → `vanta_network_snapshot` | Ever funded (passed an evaluation or bought Instant Funded), eliminated included. See [docs/metrics.md](docs/metrics.md) |
| 30-day trading volume | **Vanta validator API** | `/miner-positions?tier=0` → `vanta_network_snapshot` | USD notional: Σ \|order value\| of every order in the 30 days to *Volume to*. Turnover, not profit. ~24 h data delay (tier-0 key), so it can differ from vantanetwork.io by a few % |

### Network numbers in detail

- **30-day trading volume** is total USD notional traded on Vanta: the sum of the absolute USD value of every order (opening and closing) in the 30 days to *Volume to (UTC)*. It measures turnover, not profit or capital. Source: Vanta validator API `/miner-positions`. Our key is tier 0, so the data is delayed ~24 h and the window ends about a day before the sync. Vanta's metrics page uses a window that ends when you read it, so its figure can differ by a few % (2026-11-22: Vanta $2.26B, ours $2.42B).
- **Total traders** is every trader subaccount with a collateral record, eliminated ones included (validator `/collateral/`, the same definition as Vanta's "Traders Over Time").

Keys: Taostats needs `TAOSTATS_API_KEY`, the validator API needs `VALIDATOR_API_KEY`, and Vanta's `verify.json` / `payouts.csv` / `api/transparency` and Hyperliquid need none.

## Raw data and dbt (live in CI, staged cutover)

Each daily run on `main` also saves every API response it fetched, untouched, to Cloud Storage
(`gs://vanta-dune-history-raw/vanta/raw/YYYY/MM/DD/<run>/`), plus copies of incremental caches (`vanta/seed/`) and the
daily history row (`vanta/daily/`). This costs no extra API or Dune calls. Raw files are only ever added, never
overwritten, so any table can be rebuilt from them.

A **dbt Core + DuckDB** project in [`dbt/`](dbt/README.md) builds on these files in medallion layers: bronze (raw files)
→ silver (`stg_*`, cleaned and typed) → gold (one mart per Dune table). In CI ([`.github/workflows/sync.yml`](.github/workflows/sync.yml)),
every daily run builds the gold marts from that run's `raw_out/`, compares them row by row against the Python output
(`dbt/scripts/shadow_compare.py`), and uploads any tables listed in the `DBT_TABLES` repo variable via
`dbt/scripts/upload_marts.py` (with per-mart sanity gating and automatic fallback to Python rows on any failure).
PR CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs `dbt build` offline against `dbt/fixtures/` and verifies gold mart schemas match `sync_dune.TABLES` (`dbt/scripts/check_schemas.py`).
Plan, rules and cutover status: [docs/dbt-duckdb-plan.md](docs/dbt-duckdb-plan.md).

## Quick start

```bash
uv sync                         # .venv with Python 3.12 + every locked dependency (uv.lock): sync, dbt, ruff
printf 'TAOSTATS_API_KEY=...\nDUNE_API_KEY=...\nVALIDATOR_API_KEY=...\n' > .env   # fill in your keys (validator key optional)
uv run python -m unittest -v test_sync_dune test_publish test_upload_marts   # offline tests
uv run python sync_dune.py --no-dune   # full run without touching Dune
uv run python sync_dune.py      # sync (about 3 min; Taostats free tier allows ~5 calls/min)
uv run python dune/publish.py --dry-run   # preview dashboard query updates (no API calls)

# dbt (local only; dbt Core, never dbt Fusion): see dbt/README.md
dbt/scripts/pull_bronze.sh && dbt/dbt.sh build
```

> A sync overwrites live public Dune tables. `.env` is git-ignored, so never commit keys.

## Project layout

| Path | Purpose |
|---|---|
| `sync_dune.py` | Sync entrypoint (orchestration, fetchers, history, CLI) |
| `vanta_sync/` | Extracted sync modules: `schemas.py` (Dune schemas), `sanity.py` (sanity gates), `dune.py` (Dune client & state), `taostats.py` (Taostats client & pagination), `transforms.py` (pure payload transforms), `units.py` (unit/timestamp helpers), `storage.py` (atomic JSON, raw landing, step summaries) |
| `dune/` | Saved dashboard SQL, `publish.py`, and `ids.json` (Dune IDs; keep it, or reruns create duplicates) |
| `test_*.py` | Offline unit tests |
| `.github/workflows/sync.yml` | Daily scheduled run (secrets: `TAOSTATS_API_KEY`, `DUNE_API_KEY`, `VALIDATOR_API_KEY`) |
| `dbt/` | dbt Core + DuckDB medallion models (17/17 gold marts), shadow comparison, schema parity check (`check_schemas.py`), and `upload_marts.py`; see `dbt/README.md` |
| `docs/dbt-duckdb-plan.md` | Plan and rules for the dbt move: layers, dev/prod, idempotency, status per step |
| `docs/metrics.md` | **Metric definitions** (single source of truth for every dashboard number) |
| `docs/validator_api.md` | Validator API notes: endpoints, errors, sizes, freshness |
| `AGENTS.md`, `CLAUDE.md`, `taostats.md` | Detailed context for contributors and AI agents |

## Validator data (live since 2026-11-21)

`vanta_network_snapshot` holds one row of Vanta network totals from the **Vanta validator REST API** (`https://validator.mainnet.vantatrading.io`):
- **Total traders**: entity trader accounts, eliminated ones included. This is the same definition as "Traders Over Time" on [vantanetwork.io/metrics](https://www.vantanetwork.io/metrics).
- **30-day trading volume** in USD. Our key is tier 0, which delays position data by 24 h, so the window ends about a day before each sync.

Only aggregates are published, never per-trader positions or P&L. If the validator API fails, the sync skips only this table, keeping its last good data, and still updates everything else. The run stays green. On GitHub Actions the job summary says the table was skipped. Pass rate and elimination reasons are on hold: Payout Junction's exact rules need data our tier-0 key can't see. API notes: [docs/validator_api.md](docs/validator_api.md).

## Target architecture on GCP (proposal)

As we add more sources and consumers (the website, other BI tools), we plan to move to a standard ELT setup on GCP. Dune becomes one destination among several.

```mermaid
flowchart LR
  subgraph Extract
    API[Taostats / verify.json / other APIs]
    VAL[Vanta validator API<br/>statistics, eliminations,<br/>hl-leaderboard]
    SCH[Cloud Scheduler] --> RUN[Cloud Run Job<br/>extract + dbt build]
    SM[Secret Manager] -.keys: Taostats, Dune, validator.-> RUN
  end
  API --> RUN
  VAL --> RUN
  RUN -->|raw JSON/Parquet<br/>dt=YYYY-MM-DD| GCS[(Cloud Storage<br/>raw zone)]
  GCS -->|load / external tables| BQR[(BigQuery raw)]
  BQR --> DBT[dbt<br/>staging → intermediate → marts]
  DBT --> BQM[(BigQuery marts)]
  BQM -->|upload API| DUNE[Dune dashboard]
  BQM -->|JSON export + CDN| SITE[Website]
  BQM --> BI[Looker Studio / Metabase / Hex]
```

1. **Extract.** Move the fetchers in `sync_dune.py` into a Cloud Run Job triggered by Cloud Scheduler. Keys (Taostats, Dune, validator) live in Secret Manager. Raw responses land unchanged in GCS, partitioned by date, so you can replay them. Validator data is extracted as its own step. A failure there skips only the validator data, as in the current sync, so payouts still land.
   - **Validator snapshots.** `/statistics` and `/eliminations` are point-in-time snapshots, so save one per day to GCS (`raw/validator/dt=YYYY-MM-DD/`). The stored history then gives pass rate over time and evaluation trends, which the API can't return later. This is the main reason validator data benefits from the GCS raw zone.
2. **Load.** Use BigQuery external tables over GCS (no copying, slower queries), or scheduled load jobs into a `raw` dataset (fast, partitioned, small storage cost).
3. **Transform.** dbt on BigQuery: `staging` (typed, deduplicated), `intermediate` (joins), `marts` (payout KPIs, top and latest payouts, and validator marts such as daily pass rate, pass rate by account size, evaluations and funded traders). Validator marts are aggregates only, with no per-trader positions. Use incremental, date-partitioned models with uniqueness and freshness tests.
4. **Serve.** Dune can't read BigQuery, so push the marts with Dune's upload API (a second copy that lags by one sync). The website reads small JSON exports from a public bucket behind a CDN, or a thin cached API if it needs filters. BI tools connect to the marts directly.

### Trade-offs

| Decision | Simple option (recommended now) | Heavier option (later) |
|---|---|---|
| Orchestration | Cloud Scheduler + Cloud Run Job: a few $/month | Composer (Airflow) or Dagster: retries, lineage, DAGs; Composer costs ≥ ~$300/month |
| Ingestion | Custom Python (Taostats has no managed connector) | Airbyte or Fivetran, only for sources they support |
| Load | External tables: no copying, slower | Loaded and partitioned tables: fast, small storage cost |
| dbt runtime | `dbt build` in the same Cloud Run Job: free, you build the CI | dbt Cloud: easiest, paid |
| Site serving | Static JSON on a CDN: cheapest, no query cost | API on Cloud Run or Vercel: dynamic filters, more to run |
| Dune | Upload marts: one source of truth, small lag | Keep on-chain logic in DuneSQL, upload only off-chain data |

**Storage: DuckDB first, BigQuery later.** For the dbt step, start with **DuckDB** (`dbt-duckdb`). The data is small (a few thousand rows a day), the job runs once a day, and Dune is the only consumer. DuckDB costs nothing, runs inside the same job, and needs no cloud account or credentials. The catch is that it's a single file: persist it between runs yourself (an Actions cache, like the burns cache, or object storage such as GCS, S3 or R2), and only one writer can use it at a time. Move to BigQuery when several people or tools need to query the data, or when the raw history grows large. dbt models carry over with few changes.

**When to switch:** stay on the current GitHub Actions setup while Dune is the only consumer. Move to GCP once a second consumer (website or BI) or a third data source is added, and adopt Composer or Dagster only when there are more than about 5 sources or the dependencies get complex.

## Next steps (small changes, high impact)

1. **Chart the daily history.** Done: `vanta_daily_history` gets one row per daily run since 2026-11-24 (also in Cloud Storage). Still open: put `dune/history.sql` on the dashboard ("traders / volume / reserve over time") once a few days of rows exist.
2. **Make skipped data easier to notice.** Done 2026-11-28: a failed run or any skipped table, sanity abort or shadow mismatch opens or comments on a "Sync alert" GitHub issue (GitHub mails you). A "data as of" tile on the dashboard was considered and dropped (2026-11-29).
3. **Add a monthly payouts bar chart.** The headline counters (total paid, reserve, traders) are already on the dashboard (PR #10). A monthly bar chart from `vanta_payouts` is still open. It's a few `publish.py` calls with no new data.
4. ~~**Pin dependencies.**~~ Done 2026-11-28: uv with `pyproject.toml` + `uv.lock` (every package, incl. dbt and ruff, at an exact version; CI uses `uv sync --locked`).
5. ~~**Make the daily schedule reliable.**~~ Done 2026-11-28: Google Cloud Scheduler starts the workflow (`workflow_dispatch`); GitHub's cron, which ran 9–12 h late, is only a backup and skips itself if a run already succeeded that day. Aligned to 06:45 UTC on 2026-12-16 so `/api/transparency` is not still the previous day. The backup cron in `sync.yml` is `45 6 * * *`; Cloud Scheduler job `vanta-sync-daily` uses the same schedule.
6. **Finish the dbt move.** Gold marts for every Python-built table and a row-by-row shadow comparison in CI are done (2026-11-28; 14/14 tables identical on a live check). Since 2026-11-29 a sanity gate checks each mart against the Python rows before it's uploaded (PR #50). `treasury_reserve` was switched on 2026-12-07 after 7+ matching daily runs. Still open: the other tables in a few groups (snapshot tables next, `vanta_payouts` and burns last) ([plan](docs/dbt-duckdb-plan.md)). Prefect is no longer planned.
7. **Chart already-synced data & expand Validator API metrics (next session).** Add dashboard charts for tables already synced to Dune (Evaluation Sales vs. Payouts & Buybacks, SN8 alpha burns & pool history, Evaluation Sales by Account Size, and `vanta_daily_history` trends), and add more metrics from the Vanta Validator API rather than relying on self-reported pass rates from `/api/transparency`.
