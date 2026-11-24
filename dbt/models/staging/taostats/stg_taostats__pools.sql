-- Latest SN8 pool state, one row per run (/v1/subnets/pools). Mirrors the pool part of fetch_snapshot().
select
    {{ run_id('filename') }}                       as run_id,
    {{ run_started_at('filename') }}               as run_started_at,
    {{ to_ts("json ->> '$.body.data[0].timestamp'") }} as ts,
    cast(json ->> '$.body.data[0].block_number' as bigint) as block_number,
    cast(json ->> '$.body.data[0].netuid' as integer)      as netuid,
    {{ num("json ->> '$.body.data[0].price'") }}           as alpha_price_tao,
    {{ rao("json ->> '$.body.data[0].market_cap'") }}      as market_cap_tao,
    {{ rao("json ->> '$.body.data[0].liquidity'") }}       as liquidity_tao,
    {{ rao("json ->> '$.body.data[0].tao_in_pool'") }}     as tao_in_pool,
    {{ rao("json ->> '$.body.data[0].alpha_in_pool'") }}   as alpha_in_pool,
    {{ rao("json ->> '$.body.data[0].alpha_staked'") }}    as alpha_staked,
    {{ rao("json ->> '$.body.data[0].total_alpha'") }}     as total_alpha,
    {{ num("json ->> '$.body.data[0].root_prop'") }}       as root_prop,
    cast(json ->> '$.fetched_at' as timestamp)             as fetched_at
from {{ source('bronze', 'taostats_pools') }}
where {{ not_local('filename') }}
