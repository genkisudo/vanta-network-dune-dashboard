# dbt (medallion models on DuckDB)

Plan and rules: [docs/dbt-duckdb-plan.md](../docs/dbt-duckdb-plan.md). Step 2 (this skeleton) is done; staging models are step 3.

**Engine: dbt Core 1.12 + dbt-duckdb, never dbt Fusion 2.x.** Fusion has no DuckDB adapter, and a `dbt` 2.x may be on
your PATH. Always go through `dbt/dbt.sh`, which calls `.venv/bin/dbt`.

## Setup (once)
```bash
uv venv -p python3.12 .venv && uv pip install -p .venv -r dbt/requirements.txt   # from the repo root
dbt/scripts/pull_bronze.sh   # read-only copy of gs://vanta-dune-history-raw/vanta into dbt/data/bronze/
dbt/dbt.sh debug             # profile + DuckDB connection
```

## Layers
| Layer | Where | Notes |
|---|---|---|
| Bronze | `models/staging/_bronze__sources.yml` → files in `data/bronze/` | One untyped `json` column per raw file (`read_json_objects`), plus `filename` (holds the run folder). The CSV is read as all-VARCHAR |
| Silver | `models/staging/` → schema `silver` | Cleaning only (step 3) |
| Gold | `models/marts/` → schema `gold` | Same names/columns as the Dune tables (step 4) |

## Environments
`dev` (default) builds `dbt/dev.duckdb`; `DBT_TARGET=prod` builds `dbt/prod.duckdb` (CI on `main`, later).
Neither writes to Cloud Storage or Dune: dbt only reads local files. `BRONZE_PATH` overrides the bronze folder.

Never committed (git-ignored): `data/`, `*.duckdb`, `target/`, `logs/`.
