-- Daily SN8 pool snapshots, all pages of each run (/v1/subnets/pools/history by_day).
-- Deduplicated on (run_id, block_number), like fetch_pool_history().
with rows as (
    select filename, cast(json ->> '$.fetched_at' as timestamp) as fetched_at,
           unnest(cast(json -> '$.body.data' as json[])) as d
    from {{ source('bronze', 'taostats_pools_history') }}
    where {{ not_local('filename') }}
)
select
    {{ run_id('filename') }}                  as run_id,
    {{ run_started_at('filename') }}          as run_started_at,
    {{ to_ts("d ->> 'timestamp'") }}          as ts,
    cast(d ->> 'block_number' as bigint)      as block_number,
    {{ num("d ->> 'price'") }}                as alpha_price_tao,
    {{ rao("d ->> 'market_cap'") }}           as market_cap_tao,
    {{ rao("d ->> 'liquidity'") }}            as liquidity_tao,
    {{ rao("d ->> 'tao_in_pool'") }}          as tao_in_pool,
    {{ rao("d ->> 'alpha_in_pool'") }}        as alpha_in_pool,
    {{ rao("d ->> 'alpha_staked'") }}         as alpha_staked,
    {{ rao("d ->> 'total_alpha'") }}          as total_alpha,
    {{ num("d ->> 'root_prop'") }}            as root_prop,
    fetched_at
from rows
qualify row_number() over (partition by run_id, block_number order by fetched_at desc) = 1
