-- Mirrors fetch_hl_vault(): 1 row for the newest complete run, or none when Python would skip the table
-- (no vaultDetails file = API failed, or no account value).
select vault_address, name, leader,
       cast(account_value_usd as double) as account_value_usd, cast(pnl_all_time_usd as double) as pnl_all_time_usd,
       cast(pnl_30d_usd as double) as pnl_30d_usd, cast(pnl_7d_usd as double) as pnl_7d_usd,
       cast(pnl_24h_usd as double) as pnl_24h_usd, cast(volume_all_time_usd as double) as volume_all_time_usd,
       cast(leader_commission as double) as leader_commission, cast(leader_fraction as double) as leader_fraction,
       cast(apr as double) as apr, cast(followers as bigint) as followers, is_closed, as_of,
       date_trunc('second', fetched_at) as synced_at
from {{ ref('stg_hyperliquid__vault') }}
where run_id = {{ latest_run() }} and coalesce(account_value_usd, 0) <> 0
