# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

`AGENTS.md` above is the main project context: what the sync does, how to run it, the output tables, units, rate limits, and the dashboard metrics still to build. Keep it updated when behavior changes, and don't copy its content into this file.

## Notes beyond AGENTS.md

- **Code:** `sync_dune.py` is a single script, with no package or build step. Dependencies are managed with **uv** (`pyproject.toml` + `uv.lock`; `uv sync`, then `uv run python …`; never `pip install`). Lint with `uv run ruff check .` (errors only, `ruff.toml`; CI runs it too). `dune/publish.py` publishes the dashboard. Tests are in `test_sync_dune.py`, `test_publish.py` and `test_upload_marts.py`. Run them all with `uv run python -m unittest -v test_sync_dune test_publish test_upload_marts`, or one with `uv run python -m unittest test_sync_dune.VantaPayouts.test_onchain_since_only`. They are offline: mock `paged`/`taostats`/`dune`, never the network. After the tests, do a real run (it needs both API keys and takes about 3 minutes because of the Taostats rate limit). To test the whole run without touching Dune: `uv run python sync_dune.py --no-dune` (writes `shadow_out/`, no history row, no baseline).
- Old `sync.log` tracebacks mention `/workspace/tao/`, an earlier location. Paths are now resolved relative to the script (`HERE`).
- **A run changes live public data.** Each run clears and re-inserts this project's Dune tables under `blockchain_explorators`. That namespace also holds other projects' tables (`dm_*`, `raw_node_fills_*`): never clear or delete them. Confirm with the user before running it, and never set `DUNE_PRIVATE=1` (it returns HTTP 402 on this plan).
- **Adding a table:** write a `fetch_*` function that returns flat dicts, define a schema with `col(...)` using the type aliases `T/D/V/I/B`, and add a `replace_table(...)` call in `main()`. Put any new emptiness check *before* the first `replace_table` call, so a bad fetch can't wipe existing tables.
- **Looking up Taostats endpoints:** search `openapi.json` and `llms.txt` locally first. For more, append `.md` to any `https://taostats.io/docs/...` URL to get plain markdown (index: `https://taostats.io/llms.txt`; glossary: `https://taostats.io/docs/start-here/glossary.md`). Don't scrape the HTML, and never take a number from the docs as a live value. `taostats.md` is the Taostats guide for agents.
- The `dune` skill/CLI can query the uploaded tables (`dune.blockchain_explorators.taostats_sn8_*`, `vanta_payouts`, `vanta_reserve_*`) when building the dashboard metrics listed in AGENTS.md.
- Keys are read from `TAOSTATS_API_KEY` and `DUNE_API_KEY` plus the optional `VALIDATOR_API_KEY` (without it `vanta_network_snapshot` is skipped) (`.env` overrides the shell env). VS Code's shell does not inherit variables exported in a separate terminal, so use `.env`. Never print, log or commit any key. The free Taostats tier allows about 5 calls a minute, which is why `MIN_GAP` is 13 s.
- **Dune budget:** every `dune` CLI call and `publish.py` step is a Dune API call, and the free plan rate-limits query execution. Use `publish.py --dry-run` first, update single queries (`publish.py kpis`), and keep to about 10 Dune calls per session.
- **dbt:** always `dbt/dbt.sh ...` (dbt Core 1.12 in `.venv`, installed by `uv sync`); a bare `dbt` on PATH is dbt Fusion 2.x, which has no DuckDB adapter. `dbt/dbt.sh build` is offline (reads `dbt/data/bronze/`, refreshed read-only by `dbt/scripts/pull_bronze.sh`), so it costs no Dune or API calls. Query results with `duckdb -readonly dev.duckdb` from `dbt/`.
- **Validator data:** the MVP (total traders + 30-day volume) is live; see AGENTS.md and `docs/validator_api.md`. Publish aggregates only. Next: the dbt switch-over after 7 days of matching CI shadow runs (AGENTS.md, "dbt"); Prefect was dropped.
