-- Total traders, funded traders + 30-day volume, computed in Python from the validator API (positions are never stored),
-- landed as a derived file. One row per run; missing when the validator step was skipped.
with src as (
    select filename, unnest(cast(json -> '$.body' as json[])) as d
    from {{ source('bronze', 'derived_network_snapshot') }}
    where {{ not_local('filename') }}
)
select
    {{ run_id('filename') }}                  as run_id,
    {{ run_started_at('filename') }}          as run_started_at,
    cast(d ->> 'total_traders' as bigint)     as total_traders,
    cast(d ->> 'funded_traders' as bigint)    as funded_traders,  -- null in runs before 2026-11-24
    {{ num("d ->> 'volume_30d_usd'") }}       as volume_30d_usd,
    {{ to_ts("d ->> 'volume_window_start'") }} as volume_window_start,
    {{ to_ts("d ->> 'volume_window_end'") }}  as volume_window_end,
    {{ num("d ->> 'data_lag_hours'") }}       as data_lag_hours,
    {{ to_ts("d ->> 'synced_at'") }}          as synced_at
from src
