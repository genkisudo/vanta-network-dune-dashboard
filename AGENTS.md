# Vanta (Bittensor SN8) → Dune sync

Context file for AI agents working on this project. Read this before changing or running the code.
Historical run logs, probe details, and backlog live in `docs/project-notes.md`.

## Goal & Architecture
Track **Vanta Trading payouts** (Vanta's public ledger), **evaluation sales** (self-reported, `/api/transparency`), **Hyperliquid vault**, **validator network stats**, and **Bittensor SN8** market/reserve/treasury/buyback/conviction/burn data (Taostats `/v1` API, since Dune doesn't index Bittensor) on a public Dune dashboard:
- Dashboard: https://dune.com/blockchain_explorators/vanta-network (id `223302`)
- Repo: `genkisudo/vanta-network-dune-dashboard` (public)
- Pipeline: `sync_dune.py` fetches APIs, lands raw gzipped responses, runs sanity checks, writes `shadow_out/*.ndjson` + `history_out/*.json`. In CI, `dbt` (Core 1.12 + DuckDB) builds all 17 gold marts from the raw landing, compares them with `shadow_out/`, and `dbt/scripts/upload_marts.py` uploads all 17 tables (`DBT_TABLES`) to Dune (falling back to Python rows per table on any dbt error/gate failure).

## Hard Rules & Constraints
- **Rate limits & credits:** Taostats free plan is ~5 calls/min (keep ≥13 s gap, never parallelise). Dune free plan returns 429 on bursts and query runs; keep CLI usage to ~10 calls/session and avoid touching live Dune unless asked. Private Dune uploads return HTTP 402 (`DUNE_PRIVATE=0` always).
- **Never set `HISTORY_APPEND=1` locally** (only daily `main` CI runs append to `vanta_daily_history`).
- **Never use `/data/transparency.json`** (stale fallback); always use `https://www.vantatrading.io/api/transparency`.
- **Validator API:** publish **aggregates only** — never publish per-trader positions or P&L. Never land `/miner-positions` in raw files (`RAW_SKIP`).
- **Hyperliquid vault:** do not store or show `followers`, `external_depositor`, or `leader_share`.
- **Dune namespace safety:** other tables in `blockchain_explorators` (`dm_*`, `raw_node_fills_*`) belong to other projects — never clear or delete them.
- **Naming:** keep `RESERVE` (`5EBzTWPQ…`, miner wallet) and `TREASURY` (`5F6tnxzA…`, SN8 owner wallet) constants and dashboard labels ("Reserve", "Treasury reserve") as-is; do not rename.
- **Excluded payouts:** `EXCLUDED_PAYOUT_SUBACCOUNTS` (`2753`, whose 4 SN8 payouts loop back to buyback) are omitted from `vanta_payouts` and payout KPIs, kept in `vanta_sn8_payout_verification` as `to_vanta_wallet`.
- **Dashboard edits:** if edited on dune.com, run `publish.py --pull-dashboard none` and commit `dune/dashboard.json` before any `--dashboard` update.
- **dbt engine:** use **dbt Core 1.12 + dbt-duckdb** (`dbt/dbt.sh`), never dbt Fusion 2.x.

## Commands
Dependencies are managed with **uv** (`pyproject.toml`, `uv.lock`, `.python-version` = 3.12). Keys live in `.env` (git-ignored, auto-loaded, overrides shell env).
```bash
uv sync                                                                # install all groups (sync + dbt + dev)
uv run python sync_dune.py                                             # incremental burns + full refresh of other tables
uv run python sync_dune.py --extract-only                              # fetch + raw_out/ + state caches only (used with DBT_STANDALONE=true)
uv run python sync_dune.py --full                                      # backfill burns + force re-upload unchanged tables
uv run python sync_dune.py --no-dune                                   # fetch + checks + shadow_out/ only (0 Dune calls)
uv run python -m unittest -v test_sync_dune test_publish test_upload_marts  # offline tests (<2 s)
uv run ruff check .                                                    # lint (F, E9, B in ruff.toml)
uv run python dune/publish.py --dry-run --viz --dashboard              # verify dashboard publish plan (0 Dune calls)
BRONZE_PATH="$PWD/dbt/fixtures" DBT_TARGET=dev dbt/dbt.sh build        # offline dbt build + data & unit tests
uv run python dbt/scripts/check_schemas.py --db dbt/dev.duckdb         # gold-mart vs sync_dune.TABLES parity
uv run python dbt/scripts/upload_marts.py --standalone --no-dune --db dbt/dev.duckdb --target-dir dbt/target
```
Optional env: `DUNE_NAMESPACE` (default `blockchain_explorators`), `DUNE_PRIVATE` (`0`). Exit codes: `0` ok, `1` failed, `2` missing env var.

## Output Tables (Dune, `dune.blockchain_explorators.*`)
Every table except `vanta_daily_history` is **fully replaced** (create-if-missing → clear → insert NDJSON).

| Table | Contents | Source | On failure / empty |
|---|---|---|---|
| `taostats_sn8_snapshot` | 1 row: pool state + 24h market aggregates, `synced_at` | `/v1/subnets/pools`, `/pools/aggregate` | Abort |
| `taostats_sn8_pool_history` | Daily pool snapshots (deduped by `block_number`) | `/v1/subnets/pools/history` (`by_day`) | Abort before clear |
| `taostats_sn8_alpha_burns` | Every SN8 `burn_alpha` call (incremental via `state/sn8_burns.json`, −600 blocks) | `/v1/subnets/burns` | Abort before clear |
| `vanta_payouts` | On-chain trader payouts (`status=onchain`, `tx_hash`, since `PAYOUTS_SINCE`, excl. `2753`, deduped on `tx_hash,subaccount_id,amount_usd,ts`) | `verify/payouts.csv` | Abort before clear |
| `vanta_payout_totals` | 1 row: official lifetime totals across all rails (crypto + bank/Stripe) | `verify.json` (`counters` + `rails`) | Abort before clear |
| `vanta_reserve_outflows` | SN8 alpha transfers out of `RESERVE` since 2026-06-01, `INTERNAL` excluded (treasury movements, not payouts) | `/v1/subnets/stake-events` (`coldkey=reserve`, `is_transfer=true`) | Abort before clear |
| `vanta_reserve_snapshot` | 1 row: `RESERVE` SN8 alpha (summed across hotkeys via `/v1/accounts`), free TAO, TAO/USD, total USD | `/v1/accounts/{addr}`, `/v1/price?asset=tao` | Abort if 0 |
| `vanta_buyback_events` | SN8 stake events of buyback wallet (`buy`, `transfer_in`, `transfer_out`, `sell`) | `/v1/subnets/stake-events` (`coldkey=buyback`) | Abort before clear |
| `treasury_reserve` | 1 row: `TREASURY` free TAO, SN8 & other alpha in TAO, `total_tao`, `tao_usd`, `total_usd` | `/v1/accounts/{addr}`, `/v1/price?asset=tao` | Abort if 0 |
| `vanta_conviction_snapshot` | 1 row: `TREASURY` SN8 conviction lock (already inside treasury); other coldkeys excluded | `/v1/subnets/conviction` (`netuid=8`) | Skip table (also on ±60% move) |
| `vanta_conviction_history` | Daily `TREASURY` SN8 conviction lock history (deduped by `block_number`) | `/v1/subnets/conviction/history` | Skip table |
| `vanta_sn8_payout_verification` | 1 row per SN8 ledger payout checked on-chain (2-hop: `RESERVE` → trader coldkey → trader; cached in `state/sn8_payout_txs.json`) | `/v1/extrinsics?hash=` + outflows | Skip table |
| `vanta_network_snapshot` | 1 row: `total_traders`, `funded_traders`, `volume_30d_usd` (tier-0 lags 24h), `data_lag_hours` | validator `/collateral/`, `/eliminations`, `/miner-positions?tier=0` | Skip table (incl. lag > `MAX_VALIDATOR_LAG_H` 72h) |
| `hl_vault_snapshot` | 1 row: Hyperliquid Net Exposure Vault `0x5580ac4f…57b1` value, PnL, volume, commission, APR | `POST api.hyperliquid.xyz/info` (`vaultDetails`) | Skip table |
| `vanta_eval_sales_daily`, `_by_size`, `_totals` | Self-reported evaluation sales (daily, lifetime by `size_usd` incl. `NULL` bucket, totals). Never label "revenue" | `GET vantatrading.io/api/transparency` | Skip tables (also if daily ≠ net ±\$1 or drops) |
| `vanta_daily_history` | **Append-only (never cleared).** 1 row/day when `HISTORY_APPEND=1`; read latest row/day via `dune/history.sql` | Same run's tables | Log + alert, never fail |

## Pipeline Details
- **Two fetch threads:** Taostats runs serially on the main thread (rate limit); `fetch_other_apis()` (payouts CSV, verify.json, transparency, HL, validator) runs concurrently. `raw_save()` locks sequence numbering `NNN` so Taostats account/price call pairing stays ordered.
- **Upload optimization:** `state/dune_tables.json` stores a sha256 per table (namespace, description, schema, NDJSON). Unchanged tables skip upload (0 calls); known tables skip `create` (clear + insert = 2 calls; 404 on clear recreates). Hash is dropped immediately on clear. If a table is cleared manually on dune.com, delete `state/dune_tables.json` or run `--full`. Insert verifies `rows_written`.
- **Sanity checks (`sanity_check()`):** run before any Dune clear against `state/last_good.json`. Aborts (exit 1, Dune untouched) if on-chain payout rows/`traders_paid` drop, on-chain/all-rails USD drops >\$1, burns/outflows/buyback/pool-history drop >1%, reserve/treasury/price move >±60%, CSV vs `verifiable_rewards` differs >5%, or on-chain USD > all-rails USD. Override once after a real large move: `gh workflow run sync.yml --ref main -f sanity_override=true` (sets `SANITY_OVERRIDE=1`; never set in workflow env).
- **Alerts:** `write_step_summary()` notes (skips, aborts, shadow mismatch, dbt fallback, or backup cron running) append to `ALERTS_FILE` (`alerts.md`). The workflow's last step opens or comments on the open **"Sync alert"** GitHub issue.
- **Daily history & GCS:** private, versioned GCS bucket (`vars.GCS_BUCKET`). Keyless Workload Identity Federation auth on `refs/heads/main` only (`vars.GCP_WIF_PROVIDER`, `vars.GCP_SA_EMAIL`; create/read-only service account, `--no-clobber`). Stores `vanta/daily/YYYY/MM/<ts>.json`, `vanta/raw/YYYY/MM/DD/<run>/`, and `vanta/seed/YYYY/MM/DD/{sn8_burns,sn8_payout_txs}_<run>.json.gz`.
  - Rebuild `vanta_daily_history` after schema change or bad row:
    `gcloud storage cp -r "gs://$GCS_BUCKET/vanta/daily" ./scratch/history && uv run python sync_dune.py --rebuild-history scratch/history`
  - Note: Dune cannot alter columns on existing upload tables. Schema changes require deleting the upload table once (`DELETE /v1/uploads/blockchain_explorators/<table>`) so the next sync recreates it.
- **dbt (`dbt/`):** 18 silver `stg_*` models + 20 gold marts (17 Dune-backed + 3 local analytical; all 20 with `contract.enforced: true`, `check_schemas.py` parity, 150 data tests, and 4 native dbt unit tests). Repo variable `DBT_STANDALONE=true` runs `sync_dune.py --extract-only` → `dbt build` → `upload_marts.py --standalone` (sanity/freshness/uploads/history/baseline directly from gold marts; revertible to legacy shadow+fallback mode via `gh variable delete DBT_STANDALONE`).
- **Scheduling & CI:**
  - `.github/workflows/sync.yml`: primary trigger is GCP Cloud Scheduler (`45 6 * * *` UTC, fine-grained PAT in `Authorization` header — renew before expiry). Backup GitHub cron (`45 6 * * *`) is skipped by `guard` if a `sync.yml` run succeeded in the last 22 hours; if the backup cron does run, it writes a warning to `alerts.md`.
  - `.github/workflows/ci.yml`: offline PR + `main` checks (`ruff`, `unittest`, `publish.py --dry-run`, two-pass `dbt build` idempotency check, `check_schemas.py`, and `upload_marts.py --standalone --no-dune`).

## Dashboard (`dune/`)
- `dune/*.sql` holds one saved query per file; `dune/ids.json` stores query/viz/tile IDs (never delete); `dune/dashboard.json` is the layout + text widget source of truth.
- `uv run python dune/publish.py <key>` updates one query (`--viz` updates column options, `--dashboard` replaces all widgets from `dashboard.json`, `publish.py --dashboard none` updates layout only). Calls are spaced 10 s apart.
- Formatting lives in SQL (`round(...)`, volume in \$B); every column must be listed in `publish.py` `cols(...)`. Exact medians use sorted arrays. No `FILTER` on window functions in DuneSQL (use `CASE`).
- Dune scheduled refresh runs daily at **08:00–08:30 UTC** (after the 06:45 UTC sync). After manual `publish.py`, run changed queries once (`dune query run <id>`) so logged-out visitors see fresh results.
- **Key metric formulas** (full definitions in `docs/metrics.md`):
  - Dashboard reserve (`dune/kpis.sql`) = `vanta_reserve_snapshot.total_usd` + combined Base USDC balance of `0xdfbe…1ab3` and `0x68F1…bfA2` (from Dune `tokens.transfers` with partition filters).
  - Buyback (`dune/buyback.sql`): *Lifetime assets received* = Σ `usd_value` of `buy` + `transfer_in`; *Alpha deployed (USD)* = Σ `usd_value` of `transfer_out`.
  - Base USDC proof (`dune/verify_payouts.sql`): matches `vanta_payouts` Base rows to `tokens.transfers` from `0xdfbe…1ab3` or `0x68F1…bfA2` within \$10.
  - SN8 proof (`dune/sn8_payouts.sql`): reads `vanta_sn8_payout_verification`, excludes `to_vanta_wallet`.

## Wallets
| Role | Constant / Label | Address |
|---|---|---|
| Miner wallet (payouts, burns, alpha) | `RESERVE` ("Reserve") | `5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn` |
| SN8 owner / primary treasury | `TREASURY` ("Treasury reserve") | `5F6tnxzAAxbhaWRmeUmB63JEM3VXBNSmqb3AwYJVDStQjw8y` |
| Buyback wallet | `BUYBACK` (`INTERNAL`) | `5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK` |
| Burn coldkey | `INTERNAL` | `5EjfvkK5…7jc5` (see `vanta_sync/schemas.py` / `sync_dune.py`) |
| Alpha distribution wallet | `DISTRIBUTION` (not in `INTERNAL`) | `5FX6TJDEeJ2yYfC7uhaVDE6tBo6aAGNhfpHkeCJHFH5oEhk2` |
| Buyback funder (sends TAO to buyback) | — | `5FqLi5EG1XJSjWRJrwGDkAFKHKcKPoaibdTSCm8ECCozM2T6` (fed by relay `5Dit66Ph…Hr9Hh`, see `docs/buyback_funding.md`) |
| Base USDC payout wallet (primary) | — | `0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3` |
| Base USDC payout wallet (secondary) | — | `0x68F1E7e4f72fBB32b66E74A6f123a5ACbA2dbfA2` |
| Base USDC eval sweep wallet (shared processor — do NOT sum as eval sales) | — | `0xEd1ef9054A7E3A3F1274F3d5e5445d2fbe8Ef509` |
| Collateral contract (Bittensor EVM) | — | `0xdb2e064f877b27Fcc83fb0DE98e718785aEdd072` |
| Hyperliquid Net Exposure Vault | — | `0x5580ac4f…57b1` |

## Taostats API & Units
- TAO/alpha amounts are decimal strings in **rao** (1 TAO = 1e9 rao; divide via `rao()`).
- `price` / `alpha_price_tao` is already in **TAO per alpha** (`price = tao_in_pool / alpha_in_pool`).
- `market_cap` and `liquidity` are in rao of TAO (`market_cap ≈ price × (alpha_in_pool + alpha_staked)`).
- Timestamps are normalised to `YYYY-MM-DDTHH:MM:SSZ` (UTC).
- Free plan: `/v1/alpha/portfolio` returns 403, so balances come from `/v1/accounts/{address}` `alpha_balances`.
- Conversions: `rao → TAO`: `/ 1e9` · `TAO → USD`: `× tao_usd` (`/v1/price?asset=tao`) · `Alpha → TAO`: `× pool.price` · `Alpha → USD`: `× pool.price × tao_usd`.

## Repo Map
- `sync_dune.py` — sync entrypoint (re-exports from `vanta_sync/`).
- `vanta_sync/` — `schemas.py`, `sanity.py`, `dune.py`, `taostats.py`, `storage.py`, `transforms.py`, `units.py`.
- `dune/` — `*.sql`, `publish.py`, `ids.json`, `dashboard.json`, `howtodune.md`.
- `dbt/` — DuckDB medallion models (`bronze` → `silver` → `marts`), `dbt.sh`, `fixtures/`, `scripts/` (`shadow_bronze.sh`, `shadow_compare.py`, `upload_marts.py`, `check_schemas.py`).
- `test_sync_dune.py`, `test_publish.py`, `test_upload_marts.py` — offline unit tests.
- `docs/` — `metrics.md` (metric definitions SSoT), `dbt-duckdb-plan.md`, `sn8_payouts_trace.md`, `buyback_funding.md`, `buyback_burn_flow.md`, `validator_api.md`, `append-snapshot-history.md`, `project-notes.md` (historical logs, IDs, probes, backlog).
- `state/` — local caches (`sn8_burns.json`, `sn8_payout_txs.json`, `dune_tables.json`, `last_good.json`).
- `CLAUDE.md` — Claude Code instructions (imports `AGENTS.md`).
