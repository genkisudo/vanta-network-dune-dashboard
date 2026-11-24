# Append snapshot history, keep ledger replaces

Status: implemented 2026-11-24 as one combined table, `vanta_daily_history`, with a Cloud Storage copy (see the "Daily history" section in AGENTS.md). The notes below are the original plan.

A second successful sync already replaces each table, so payouts, burns, outflows, and pool history do not accumulate duplicates. That replace is the idempotent design. Dune's upload API can insert, and the only delete is a full clear (`replace_table` in `sync_dune.py`). There is no per-row delete. Inserting the same ledger row twice leaves it twice, and a payout or burn that Taostats or `verify.json` later corrects would stay wrong forever.

Append is the right tool for the two tables that are a single current row. `vanta_network_snapshot` and `vanta_reserve_snapshot` are overwritten every run, and neither API can return yesterday's value. Those past rows are what should be appended.

```mermaid
flowchart LR
  fetch[Fetch] --> ledgers[Payouts burns outflows pool history]
  fetch --> current[Current network and reserve row]
  ledgers --> replace[Clear then insert]
  current --> replace
  current --> append[Insert one history row no clear]
```

## What stays a full replace

Leave these on `replace_table`: `taostats_sn8_snapshot`, `taostats_sn8_pool_history`, `taostats_sn8_alpha_burns`, `vanta_payouts`, `vanta_reserve_outflows`, `vanta_reserve_snapshot`, `vanta_network_snapshot`. The current one-row tables stay the source for the existing dashboard queries.

## What gets appended

Add two tables, same columns as the current snapshots:

- `vanta_reserve_snapshot_history` uses `RESERVE_SCHEMA`
- `vanta_network_snapshot_history` uses `NETWORK_SCHEMA`

New helper next to `replace_table`: ensure the table exists (`POST /uploads`, which is a no-op when `already_existed`), then `insert` the single new row. Do not call `clear`.

Call it only after the existing empty-data check and after the current tables have been replaced. A history insert that fails is logged and does not fail the run, so a 429 on the extra call cannot drop the burns cache or look like a failed sync. A skipped validator fetch inserts no network history row.

## Same-day reruns

Dune will not reject a duplicate insert. Record the UTC date last appended in `state/snapshot_history.json` (the workflow already caches `state/`). Write that file only after `rows_written` is 1. A second run the same day inserts nothing.

If that file is missing (Actions cache miss), still insert today's row and do not clear the table. The cost is at most one extra row for that day. Do not rebuild the history table from the local file: a one-row file would wipe Dune history that cannot be fetched again.

## Tests and docs

Offline tests in `test_sync_dune.py`: insert is called without clear; a second run the same UTC day does not insert; a missing watermark still inserts once and does not clear; validator skip inserts no network row; a failed history insert leaves `main()` at 0 when the other tables succeeded.

Update `AGENTS.md` and `README.md` with the two tables and the rule that history is append-only.

No `publish.py` call in this change. The rows start accumulating on the next sync. A chart query can be added later, and it should keep the latest row per UTC day so a cache-miss duplicate does not double-count.
