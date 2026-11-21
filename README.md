# Vanta Trading Payouts & Reserve: Dune Dashboard

Tracks **Vanta Trading** (Bittensor subnet 8) trader payouts and the on-chain reserve, and publishes them to a public Dune dashboard:
**https://dune.com/blockchain_explorators/vanta-trading-payouts-reserve**

Dune doesn't index Bittensor, so a small Python sync pulls the data from APIs and uploads it to Dune as tables.

## How it works today

```mermaid
flowchart LR
  V[vantatrading.io/verify.json<br/>official payout ledger] --> S
  T[Taostats API<br/>SN8 pool, burns, reserve] --> S
  S[sync_dune.py<br/>GitHub Actions, daily 06:00 UTC] -->|full replace| D[(Dune uploaded tables<br/>blockchain_explorators.*)]
  B[(Dune native Base data<br/>USDC payout wallet)] --> Q
  D --> Q[dune/*.sql saved queries]
  Q --> DB[Dune dashboard]
  P[dune/publish.py] -.creates / updates.-> Q
```

| Dune table | Contents | Source |
|---|---|---|
| `vanta_payouts` | On-chain trader payouts in USD since 2026-06-01 (USDC on Base and SN8 on Bittensor) | `verify.json` |
| `vanta_reserve_snapshot` | Current reserve: SN8 alpha, free TAO, USD value | Taostats `/v1/accounts`, `/v1/price` |
| `vanta_reserve_outflows` | SN8 alpha transfers out of the reserve, internal wallets excluded (treasury movements, not payouts) | Taostats `/v1/subnets/stake-events` |
| `taostats_sn8_snapshot` | Latest pool state and 24h market stats | Taostats `/v1/subnets/pools*` |
| `taostats_sn8_pool_history` | Daily pool snapshots | Taostats `/v1/subnets/pools/history` |
| `taostats_sn8_alpha_burns` | Every SN8 `burn_alpha` call | Taostats `/v1/subnets/burns` |

Every run fully replaces each table, so a rerun never duplicates rows. The run stops before touching Dune if a fetch comes back empty. The dashboard's reserve figure adds the USDC held by the Base payout wallet, read from Dune's native Base data in `dune/kpis.sql`.

## Quick start

```bash
pip install requests
printf 'TAOSTATS_API_KEY=...\nDUNE_API_KEY=...\n' > .env   # fill in your keys
python3 -m unittest -v test_sync_dune test_publish   # offline tests
python3 sync_dune.py            # sync (about 3 min; Taostats free tier allows ~5 calls/min)
python3 dune/publish.py --dry-run   # preview dashboard query updates (no API calls)
```

> A sync overwrites live public Dune tables. `.env` is git-ignored, so never commit keys.

## Project layout

| Path | Purpose |
|---|---|
| `sync_dune.py` | Sync script (fetch, transform, upload) |
| `dune/` | Saved dashboard SQL, `publish.py`, and `ids.json` (Dune IDs; keep it, or reruns create duplicates) |
| `test_*.py` | Offline unit tests |
| `.github/workflows/sync.yml` | Daily scheduled run (secrets: `TAOSTATS_API_KEY`, `DUNE_API_KEY`; add `VALIDATOR_API_KEY` for the next step) |
| `AGENTS.md`, `CLAUDE.md`, `taostats.md` | Detailed context for contributors and AI agents |

## Next step: Validator data

Add Vanta network metrics from the **Vanta validator REST API** (`https://validator.mainnet.vantatrading.io`) using our validator API key. These are the same kinds of figures [Payout Junction](https://payoutjunction.com/firms/vanta-trading) shows next to payouts:

- Pass rate: all-time and for the last 7/30/90 days, and by account size
- Evaluations started, running and finished; funded traders still trading; funded traders eliminated
- How evaluations end: passed, drawdown or daily loss limit, inactive, deregistered

Sources: `/statistics`, `/eliminations`, `/hl-leaderboard` and `/challenge-period`. The key is tier 0, so positions have a 24 h delay (aggregates are unaffected). We'll publish **aggregates only** and cross-check them against Payout Junction, as we did for payouts. If the validator API fails, the sync skips only the validator tables, keeping their last good data, and still updates payouts and the reserve. Details and plan: [AGENTS.md → Next step: Validator data](AGENTS.md#next-step-validator-data).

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

**When to switch:** stay on the current GitHub Actions setup while Dune is the only consumer. Move to GCP once a second consumer (website or BI) or a third data source is added, and adopt Composer or Dagster only when there are more than about 5 sources or the dependencies get complex.
