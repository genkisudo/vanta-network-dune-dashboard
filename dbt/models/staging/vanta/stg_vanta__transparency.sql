-- /api/transparency, one row per run: the `data` object plus the sales totals. Daily and by-size rows are in
-- stg_vanta__eval_sales_daily / _by_size. Self-reported by Vanta (not on-chain). Mirrors fetch_eval_sales().
select
    {{ run_id('filename') }}                                  as run_id,
    {{ run_started_at('filename') }}                          as run_started_at,
    coalesce(cast(json ->> '$.body.ok' as boolean), false)    as ok,
    json -> '$.body.data'                                     as data,
    {{ num("json ->> '$.body.data.sales.netUsd'") }}          as net_usd,
    {{ num("json ->> '$.body.data.sales.cardNetUsd'") }}      as card_net_usd,
    {{ num("json ->> '$.body.data.sales.cryptoUsd'") }}       as crypto_usd,
    cast(json ->> '$.body.data.sales.count' as bigint)        as sales,
    {{ num("json ->> '$.body.data.sales.last30dUsd'") }}      as last_30d_usd,
    cast(left(json ->> '$.body.data.sinceIso', 10) as timestamp) as since,
    {{ to_ts("json ->> '$.body.data.asOfIso'") }}             as as_of,
    cast(json ->> '$.fetched_at' as timestamp)                as fetched_at
from {{ source('bronze', 'vanta_transparency') }}
where {{ not_local('filename') }}
