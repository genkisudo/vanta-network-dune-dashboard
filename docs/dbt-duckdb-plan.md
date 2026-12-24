# Architecture & Cutover Record: dbt + DuckDB Medallion Pipeline

Status: **live in production** (17/17 Dune-backed gold marts enabled in `DBT_TABLES` as of 2026-12-16, with 147 dbt data tests and automatic Python fallback).

## Goal
Today `sync_dune.py` fetches, cleans (rao→TAO, timestamps, filters, dedup) and loads in one pass, and the metric logic
is spread over Python (`network_snapshot`, `history_row`, the reserve sums) and Dune SQL (`dune/*.sql`). There are no data tests.
Target: **raw files → dbt staging (cleaning) → dbt marts (metrics) → the same Dune tables**, with dbt tests, run on DuckDB.

## Architecture: medallion layers in dbt
| Layer | dbt name | Where | What it holds |
|---|---|---|---|
| **Bronze** | `sources` | GCS `vanta/raw/…`, `vanta/daily/…`, `vanta/seed/…` | Untouched API responses, never edited (create-only bucket) |
| **Silver** | `staging` (`stg_<source>__<entity>`) | DuckDB | Cleaning only: types, rao→TAO, timestamps, dedup, choosing the right run. No business logic |
| *(optional)* | `intermediate` (`int_*`) | DuckDB | Shared logic reused by 2+ gold models (e.g. stake events joined with prices). Add only when needed |
| **Gold** | `marts` | DuckDB → uploaded to Dune | Metrics and the final tables, same names/columns as today's Dune tables |

Folders: `dbt/models/staging/<source>/`, `dbt/models/intermediate/`, `dbt/models/marts/`. Dune queries stay thin
`SELECT`s over gold tables (plus the Base USDC part that only Dune has).

## Environments: dev and prod
| | dev | prod |
|---|---|---|
| Who runs it | You / agents, locally or on PR branches | GitHub Actions on `main` only (started by Cloud Scheduler) |
| dbt target | `dev`: `dbt/dev.duckdb` | `prod`: `dbt/prod.duckdb` built in CI |
| Bronze input | Local copy of the GCS raw prefix (read-only) | GCS raw prefix |
| Writes to GCS | Never | Raw landing + history (create-only service account) |
| Writes to Dune | **Never** | Yes, after step 6, only from gold models |
| API calls | None (reads saved files) | The daily sync's usual calls |

This keeps experiments free: dev costs no Dune calls or Taostats calls. A separate Dune "dev" namespace is not
needed (uploads cost calls and the free plan has no private tables). Add a `staging` environment only if a second
person or a pre-prod Dune check is ever needed. Settings come from `profiles.yml` targets + env vars, never from code edits.

## Engineering practices
- **Version control:** everything in git (dbt models, tests, `profiles.yml` without secrets, the plan). Work on a branch,
  merge by PR, `main` is what runs in prod. No direct pushes to `main`.
- **CI on every PR:** offline Python tests + `dbt build --target dev` on a small fixture copy of the raw files
  (checked into `dbt/fixtures/`, no PII, no positions). A failing test blocks the merge.
- **Documentation:** every model and column described in `schema.yml`; `dbt docs generate` gives the lineage
  (bronze → silver → gold → Dune table). AGENTS.md stays the entry point and links here; update both when behaviour changes.
- **Pinned dependencies:** uv, `pyproject.toml` + `uv.lock` (since 2026-11-28; exact versions of `requests`, `dbt-core`, `dbt-duckdb`, `duckdb` and everything they pull in).
- **Data contracts:** dbt model contracts (`contract: enforced`) on gold models so a renamed or retyped column fails the
  build before it reaches Dune.
- **Secrets:** only in `.env` / GitHub secrets, never in dbt files or logs.

## Ground rules (apply to every step)
- **Dune is not touched until step 6.** Steps 1–5 make 0 Dune calls and 0 extra Taostats/validator calls.
- **The current sync stays the only writer to Dune** until a table is switched, one table at a time, each revertible.
- **Same table names, columns and types** as today (`*_SCHEMA` in `sync_dune.py`), or the saved Dune queries break.
- **Portable SQL** (no DuckDB-only functions in marts) so BigQuery can read the same GCS files later.
- Aggregates only from the validator API; per-trader positions are never stored.

## Double-check: what the raw files can and cannot rebuild
Checked against the code on 2026-11-24. These gaps shape the plan:

| Table | Rebuildable from raw? | Why / fix |
|---|---|---|
| `taostats_sn8_snapshot`, `pool_history`, `reserve_snapshot`, `treasury_reserve`, `buyback_events`, `reserve_outflows` | Yes, from the **latest run** | Each run re-fetches the full set. Use the newest run only, never a union of runs |
| `vanta_payouts`, `vanta_payout_totals` | Yes, latest run | **But** the CSV is stored as a text string inside the JSON envelope; DuckDB can't easily `read_csv` a string. **Fix in step 1b:** write non-JSON bodies as their own `.csv.gz` file |
| `taostats_sn8_alpha_burns` | **No, not alone** | Runs are incremental (last ~2 h of blocks), so raw holds only recent pages. **Fix:** upload `state/sn8_burns.json` once as a seed, then union seed + all raw burn pages, dedup on `burn_key` |
| `vanta_network_snapshot` | **No** | Needs `/miner-positions`, which is deliberately not stored. **Keep the aggregation in Python** and land its output row as a raw `derived` file; dbt only reads it |
| `vanta_daily_history` | Yes | Already in GCS (`vanta/daily/`); dbt reads those files |
| Reserve USDC on Base (in `kpis.sql`) | **No** | Comes from Dune's own Base data. **Stays in Dune SQL**; marts provide the SN8 part |

Other things to keep in mind:
- `synced_at` is set in Python today; in dbt use the envelope's `fetched_at` (same meaning).
- Amounts are JSON strings in rao. Cast to `DECIMAL(38,9)` before dividing, never to float, to match `rao()`.
- Raw history starts at the first run with step 1 merged; there is no backfill of older raw responses.

## Idempotency rules (rebuilding from the same bronze files always gives the same tables)
Bronze is append-only: every run, retry and re-run adds a new folder `<UTC start>_gh<run_id>-<attempt>` and never
overwrites (`--no-clobber`, create-only account). Silver and gold make the result idempotent:
- **Silver keeps every run** (column `run_id`), deduplicated *within* a run, so bronze's daily history stays usable.
- **Gold picks the newest run** for snapshot-style sources (pools, pool history, accounts, price, stake events,
  payouts.csv, verify.json, derived network row): max `run_id` (the folder name starts with the UTC start time);
  per day for daily marts. Never union runs.
- **Burns:** newest seed ∪ all raw burn pages, `qualify row_number() over (partition by burn_key order by fetched_at desc) = 1`.
- **Payouts:** dedup on (tx_hash, subaccount_id, amount_usd, ts), as `fetch_vanta_payouts()` does today.
- **Daily history:** newest row per UTC day (as `dune/history.sql`).
- Ignore run folders tagged `local` if any ever appear in GCS; only `gh*` runs count.
- Tests: running `dbt build` twice on the same files must give identical marts (add this as a CI check in step 5).

## Steps

### 1. Raw landing (done)
Every response saved to `raw_out/<run>/` and copied to `gs://<GCS_BUCKET>/vanta/raw/YYYY/MM/DD/<run>/` on `main`.
**1b (before merge):** store CSV/text bodies as `.csv.gz` next to the envelope; land the `network_snapshot` output as a
`derived` file; one-time upload of the burns cache as `vanta/seed/sn8_burns.json`. Then merge and do one manual run to
check the GCS copy and the size per day.

### 2. dbt project skeleton (done 2026-11-24, see `dbt/README.md`)
dbt Core 1.12.7 + dbt-duckdb 1.11.1 + duckdb 2.0.1 (not dbt Fusion: no DuckDB adapter). Bronze sources use
`read_json_objects` (one untyped `json` column per file), because a typed `columns={...}` clashes with dbt-duckdb's
`{name}` placeholders in `external_location`. Original plan:
`dbt/` folder with `dbt-duckdb`, pinned (now in `uv.lock`). Sources = local copy of the raw
prefix (`gcloud storage cp -r` or DuckDB's `httpfs` with the CI login). DuckDB file is a build artefact, not committed:
it can always be rebuilt from GCS.

### 3. Staging models (done 2026-11-24 with 12 models + 30 tests; 17 models by 2026-12-08, `dbt/models/staging/`)
Built and checked against run `20261124T122251Z`: every number matches what the sync uploaded (352 payouts /
$998,546.69, 4,409 burns, 418 outflows, 174 buyback events, reserve 25,181.3 α, TAO $183.7367, 647 pool-history
rows, $1,216,168.24 all rails, 5,830 traders). Shared conversions are macros in `dbt/macros/bronze.sql`. Ported
Python unit-test cases as dbt unit tests are still to do. Original plan:
`stg_taostats__pool_history`, `stg_taostats__pool_snapshot`, `stg_taostats__burns`, `stg_taostats__stake_events`
(reserve + buyback), `stg_taostats__accounts`, `stg_taostats__price`, `stg_vanta__payouts`, `stg_vanta__totals`,
`stg_validator__network`. Each: pick the right run(s), unit conversion, timestamp normalisation, dedup.
Port the Python unit tests' cases as dbt unit tests (`dbt:adding-dbt-unit-test`).

### 4. Marts (metrics) + data tests (first part done 2026-11-28)
**Done:** `dbt/models/marts/`: `vanta_payouts`, `vanta_payout_totals`, `vanta_reserve_snapshot`, `treasury_reserve`,
`vanta_reserve_outflows`, `vanta_buyback_events` (enforced contracts; all read the newest *complete* CI run from `int_complete_runs`, since failed syncs also land raw files; wallets in
`vars`) + `kpis_payouts`. Tests: row counts (`row_count_between`), `positive`, `not_null`, `unique`, `accepted_values`.
Checked against run `gh46035702130` (2026-11-27): payouts 353 / $1,002,961, reserve 27,706.7 α / $196,926,
treasury 39,389 TAO / $7,277,352, outflows 426, buyback 177 rows, all exact.
**Done 2026-11-28:** marts for the SN8 tables (snapshot, pool_history, burns), the network snapshot, the HL vault and the three eval-sales tables; all 14 matched a live run row by row.
**Freshness (done 2026-11-28):** `dbt/dbt.sh source freshness` (offline) checks every bronze source on `fetched_at`
(`daily_history` on `synced_at`): warn after 30 h, error after 54 h (one / two missed daily runs; looser than the 36 h first planned,
so a single late cron only warns). `payouts_csv` and `burns_seed` have no timestamp and aren't checked. A stale local pull also trips it.
One mart per Dune table, same columns: `vanta_payouts`, `vanta_reserve_outflows` (INTERNAL filter), `vanta_buyback_events`
(direction), `vanta_reserve_snapshot`, `treasury_reserve`, etc. Move the payout KPIs that don't need Base data
(count, total, avg, exact median, largest, last 30 d) into a `kpis_payouts` mart.
Data tests replace the in-script empty check: `not_null`, `unique` on (tx_hash, subaccount_id, amount_usd, ts),
`accepted_values` on direction, row count > 0, freshness on `fetched_at` < 36 h, reserve alpha > 0.

### 5. Shadow comparison (1–2 weeks) — live in CI since 2026-11-28 (`dbt/scripts/shadow_compare.py`)
CI job after the sync: build dbt, then compare each mart with the rows the script uploaded in the same run
(written locally as NDJSON, no Dune read). Check row counts, sums of USD/alpha, max ts. Differences warn in the job
summary; they never fail the sync. Exit criterion: 7 consecutive daily runs with exact matches.

### 6. Switch over, in a few groups — mechanism built 2026-11-28 (repo variable `DBT_TABLES`, `dbt/scripts/upload_marts.py`), **on for `treasury_reserve` since 2026-12-07**
Upload a table from its mart with the existing `replace_table()` (same calls, same credits). Start with a low-risk
1-row table (`treasury_reserve`), then the other snapshot tables, and end with `vanta_payouts` and burns.
Revert = remove the table from `DBT_TABLES`.
**Sanity gate (2026-11-29, PR #50):** before each upload, `gate()` runs `sanity_check()` on the mart's headline
numbers against this run's Python rows (10 tables since the conviction mart, 2026-12-06; network, HL vault and eval sales only get the non-empty check).
A failure, or a failed `dbt build` (marker `dbt_build_failed`), uploads the Python rows instead and raises an alert.
It only catches big errors; small differences show only in the shadow comparison, after the upload.
**Deleting the Python transforms is a separate later project:** the daily history row, the sanity baseline, the
eval-sales day-on-day rule, the shadow files and the fallback all use the Python rows, so they must be rebuilt on
the marts first.
Then thin out `dune/kpis.sql` to read the `kpis_payouts` mart plus the Base USDC part: `publish.py kpis` (1 call) +
`dune query run 9168090` (1 call).

### 7. Later (not part of this plan)
BigQuery external tables over the same GCS prefix. Prefect was dropped on 2026-11-28 (Cloud Scheduler + GitHub Actions cover scheduling; see AGENTS.md).

## Cost
| Step | Dune calls | Extra source API calls |
|---|---|---|
| 1–5 | 0 | 0 |
| 6 | same as today per table; +2 for the `kpis.sql` update | 0 |

## Risks
- **A mart computes a number differently** → caught by the shadow comparison before any switch; after a switch, big errors are blocked by the sanity gate (Python rows uploaded instead), small ones only alert.
- **Column renamed or retyped** → breaks saved Dune queries. A schema test compares mart columns with `*_SCHEMA`.
- **Burns gap** if the seed upload is skipped → burns table would shrink to ~2 h. The row-count test (≥ the last uploaded count) blocks it.
- **Raw files grow** with full backfills (~30 burn pages). Measure after the first week; add a GCS lifecycle rule if needed.
