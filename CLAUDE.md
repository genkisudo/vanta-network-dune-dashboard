# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

`AGENTS.md` above is the main project context: what the sync does, how to run it, the output tables, units, rate limits, and the dashboard metrics still to build. Keep it updated when behavior changes, and don't copy its content into this file.

## Notes beyond AGENTS.md

- **Code:** `sync_dune.py` is the sync entrypoint backed by `vanta_sync/` modules (`schemas.py`, `sanity.py`, `dune.py`, `taostats.py`, `storage.py`, `transforms.py`, `units.py`). Dependencies are managed with **uv** (`pyproject.toml` + `uv.lock`; `uv sync`, then `uv run python …`; never `pip install`). Lint with `uv run ruff check .` (errors only, `ruff.toml`; CI runs it too). `dune/publish.py` publishes the dashboard. Tests are in `test_sync_dune.py`, `test_publish.py`, and `test_upload_marts.py`. Run them all with `uv run python -m unittest -v test_sync_dune test_publish test_upload_marts`. They are offline: mock `paged`/`taostats`/`dune`, never the network. To test a full run without touching Dune: `uv run python sync_dune.py --no-dune` (writes `shadow_out/`, no history row, no baseline).
- **A run changes live public data.** Each run clears and re-inserts this project's Dune tables under `blockchain_explorators`. That namespace also holds other projects' tables (`dm_*`, `raw_node_fills_*`): never clear or delete them. Confirm before running a live sync, and never set `DUNE_PRIVATE=1` (it returns HTTP 402 on this plan).
- **Adding a table:** write a `fetch_*` function and pure parser in `vanta_sync/transforms.py`, define its schema in `vanta_sync/schemas.py`, add a `publish(...)` call in `sync_dune.py` (with any emptiness/sanity checks *before* the first Dune write), and add the corresponding silver/gold dbt models and schema tests.
- **Looking up Taostats endpoints:** consult `taostats.md` or append `.md` to any `https://taostats.io/docs/...` URL (index: `https://taostats.io/llms.txt`). Don't scrape HTML, and never treat example doc values as live data.
- **Credentials & rate limits:** keys are read from `TAOSTATS_API_KEY`, `DUNE_API_KEY`, and optional `VALIDATOR_API_KEY` (without it `vanta_network_snapshot` is skipped); `.env` overrides the shell env (see `.env.example`). Never print, log, or commit any key. The free Taostats tier allows ~5 calls/min (`MIN_GAP = 13s`).
- **Dune budget:** every `dune` CLI call and `publish.py` step counts against Dune's API rate limit. Always run `publish.py --dry-run` first, update single queries (`publish.py kpis`), and keep to ~10 Dune calls per session.
- **dbt:** always run via `dbt/dbt.sh ...` (dbt Core 1.12 in `.venv`, installed by `uv sync`); a bare `dbt` on PATH may be dbt Fusion 2.x, which has no DuckDB adapter. `dbt/dbt.sh build` is offline (reads `dbt/data/bronze/` or `dbt/fixtures/`), costing 0 Dune or API calls. Query results with `duckdb -readonly dev.duckdb` from `dbt/`.
- **Validator data:** aggregates only (`total_traders`, `funded_traders`, `volume_30d_usd`); never store or publish per-trader positions or P&L. See `docs/validator_api.md`.
