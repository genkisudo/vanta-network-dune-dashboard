# dbt (medallion models on DuckDB)

Plan and rules: [docs/dbt-duckdb-plan.md](../docs/dbt-duckdb-plan.md). All 17 Dune-backed gold marts are live in CI (`DBT_TABLES` repo variable), with per-mart sanity gating, enforced contracts, and automatic fallback to Python rows on any failure.

**Engine: dbt Core 1.12 + dbt-duckdb, never dbt Fusion 2.x.** Fusion has no DuckDB adapter, and a `dbt` 2.x may be on
your PATH. Always go through `dbt/dbt.sh`, which calls `.venv/bin/dbt` (the uv-built `.venv`; run `uv sync` first).

## Setup (once)
```bash
uv sync                                        # from the repo root: .venv from uv.lock (dbt is in the `dbt` dependency group)
GCS_BUCKET=<your-bucket> dbt/scripts/pull_bronze.sh  # read-only copy of gs://$GCS_BUCKET/vanta into dbt/data/bronze/
dbt/dbt.sh debug                               # profile + DuckDB connection
```

## Layers
| Layer | Where | Notes |
|---|---|---|
| Bronze | `models/staging/_bronze__sources.yml` → files in `data/bronze/` | One untyped `json` column per raw file (`read_json_objects`), plus `filename` (holds the run folder). The CSV is read as all-VARCHAR |
| Silver | `models/staging/` → schema `silver` | 18 `stg_*` views: cleaning only, every run kept (`run_id`), tests in `_silver__models.yml` |
| Gold | `models/marts/` → schema `gold` | 17 Dune-backed marts (matching `sync_dune.TABLES` schemas with `contract: enforced`), plus local analytical marts (`kpis_payouts`, `vanta_cashflow_monthly`, `vanta_locks_burns_monthly`) |

## Build and inspect
```bash
dbt/dbt.sh build                       # silver views + tests in dbt/dev.duckdb
dbt/dbt.sh source freshness            # bronze age: warn > 30 h, error > 54 h (needs a recent pull_bronze.sh)
cd dbt && duckdb -readonly dev.duckdb -c "select * from silver.stg_taostats__price"
```
Run queries from `dbt/`: the views read bronze through relative paths (`data/bronze/...`). The `duckdb` CLI must be
2.x (`brew upgrade duckdb`); 1.x can't open files written by duckdb 2.0.1.

## Documentation
Every source and model has a description in its `.yml` file. Browse them with lineage (bronze → silver → gold):
```bash
dbt/dbt.sh docs generate && dbt/dbt.sh docs serve    # opens http://localhost:8080
```

## Environments
`dev` (default) builds `dbt/dev.duckdb`; `DBT_TARGET=prod` builds `dbt/prod.duckdb` (CI on `main`, later).
Neither writes to Cloud Storage or Dune: dbt only reads local files. `BRONZE_PATH` overrides the bronze folder.

Never committed (git-ignored): `data/`, `*.duckdb`, `target/`, `logs/`.
