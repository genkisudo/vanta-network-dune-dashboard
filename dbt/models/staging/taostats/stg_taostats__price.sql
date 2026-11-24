-- TAO/USD (/v1/price?asset=tao). Two calls per run (after the reserve and after the treasury account).
select
    {{ run_id('filename') }}                      as run_id,
    {{ call_seq('filename') }}                    as call_seq,
    json ->> '$.params.asset'                     as asset,
    {{ num("json ->> '$.body.data[0].price'") }}  as price_usd,
    {{ to_ts("json ->> '$.body.data[0].last_updated'") }} as price_updated_at,
    cast(json ->> '$.fetched_at' as timestamp)    as fetched_at
from {{ source('bronze', 'taostats_price') }}
where {{ not_local('filename') }}
