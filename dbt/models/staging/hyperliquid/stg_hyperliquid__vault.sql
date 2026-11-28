-- Vanta Net Exposure Vault on Hyperliquid, one row per run (vaultDetails). Mirrors fetch_hl_vault(): the newest point
-- of each portfolio period's history ("allTime", "month", "week", "day"; portfolio = [[period, {...}], ...]).
with src as (
    select filename, json -> '$.body' as b, cast(json ->> '$.fetched_at' as timestamp) as fetched_at
    from {{ source('bronze', 'hyperliquid_info') }}
    where {{ not_local('filename') }}
),
periods as (
    select filename, p ->> '$[0]' as period, p -> '$[1]' as v
    from (select filename, unnest(cast(b -> '$.portfolio' as json[])) as p from src)
),
pick as (
    select filename,
           max(v -> '$.accountValueHistory[#-1]') filter (where period = 'allTime') as value_pt,
           max(v -> '$.pnlHistory[#-1]' ->> '$[1]') filter (where period = 'allTime') as pnl_all,
           max(v -> '$.pnlHistory[#-1]' ->> '$[1]') filter (where period = 'month') as pnl_30d,
           max(v -> '$.pnlHistory[#-1]' ->> '$[1]') filter (where period = 'week') as pnl_7d,
           max(v -> '$.pnlHistory[#-1]' ->> '$[1]') filter (where period = 'day') as pnl_24h,
           max(v ->> '$.vlm') filter (where period = 'allTime') as vlm
    from periods group by 1
)
select
    {{ run_id('s.filename') }}                          as run_id,
    {{ run_started_at('s.filename') }}                  as run_started_at,
    s.b ->> '$.vaultAddress'                            as vault_address,
    s.b ->> '$.name'                                    as name,
    s.b ->> '$.leader'                                  as leader,
    {{ num("p.value_pt ->> '$[1]'") }}                  as account_value_usd,
    {{ num("p.pnl_all") }}                              as pnl_all_time_usd,
    {{ num("p.pnl_30d") }}                              as pnl_30d_usd,
    {{ num("p.pnl_7d") }}                               as pnl_7d_usd,
    {{ num("p.pnl_24h") }}                              as pnl_24h_usd,
    {{ num("p.vlm") }}                                  as volume_all_time_usd,
    {{ num("s.b ->> '$.leaderCommission'") }}           as leader_commission,
    {{ num("s.b ->> '$.leaderFraction'") }}             as leader_fraction,
    {{ num("s.b ->> '$.apr'") }}                        as apr,
    coalesce(json_array_length(s.b -> '$.followers'), 0) as followers,
    cast(coalesce(cast(s.b ->> '$.isClosed' as boolean), false) as integer) as is_closed,
    -- epoch ms -> UTC timestamp, truncated to the second like time.gmtime()
    make_timestamp(cast(p.value_pt ->> '$[0]' as bigint) // 1000 * 1000000) as as_of,
    s.fetched_at
from src s left join pick p on p.filename = s.filename
