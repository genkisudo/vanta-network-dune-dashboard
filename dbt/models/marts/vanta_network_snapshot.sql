-- Mirrors fetch_network_snapshot(): the aggregate row Python landed for the newest complete run, with the same
-- skip rules (empty values or validator data older than max_validator_lag_h -> no row, the Dune table is left as is).
select total_traders, funded_traders, cast(volume_30d_usd as double) as volume_30d_usd,
       volume_window_start, volume_window_end, cast(data_lag_hours as double) as data_lag_hours, synced_at
from {{ ref('stg_validator__network_snapshot') }}
where run_id = {{ latest_run() }}
  and total_traders > 0 and funded_traders > 0 and volume_30d_usd > 0
  and data_lag_hours <= {{ var("max_validator_lag_h") }}
