-- 24h SN8 market aggregates, one row per run (/v1/subnets/pools/aggregate). Mirrors fetch_snapshot().
with src as (
    select filename, json -> '$.body.data[0]' as d, cast(json ->> '$.fetched_at' as timestamp) as fetched_at
    from {{ source('bronze', 'taostats_pools_aggregate') }}
    where {{ not_local('filename') }}
)
select
    {{ run_id('filename') }}                         as run_id,
    {{ run_started_at('filename') }}                 as run_started_at,
    {{ rao("d ->> 'tao_volume_24_hr'") }}            as tao_volume_24h,
    {{ rao("d ->> 'tao_buy_volume_24_hr'") }}        as tao_buy_volume_24h,
    {{ rao("d ->> 'tao_sell_volume_24_hr'") }}       as tao_sell_volume_24h,
    {{ rao("d ->> 'alpha_volume_24_hr'") }}          as alpha_volume_24h,
    cast(d ->> 'buys_24_hr' as bigint)               as buys_24h,
    cast(d ->> 'sells_24_hr' as bigint)              as sells_24h,
    cast(d ->> 'buyers_24_hr' as bigint)             as buyers_24h,
    cast(d ->> 'sellers_24_hr' as bigint)            as sellers_24h,
    {{ num("d ->> 'highest_price_24_hr'") }}         as high_24h_tao,
    {{ num("d ->> 'lowest_price_24_hr'") }}          as low_24h_tao,
    {{ num("d ->> 'price_change_1_hour'") }}         as price_chg_1h_pct,
    {{ num("d ->> 'price_change_1_day'") }}          as price_chg_1d_pct,
    {{ num("d ->> 'price_change_1_week'") }}         as price_chg_1w_pct,
    {{ num("d ->> 'price_change_1_month'") }}        as price_chg_1m_pct,
    fetched_at
from src
