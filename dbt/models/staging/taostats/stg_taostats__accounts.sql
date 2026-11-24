-- Wallet balances (/v1/accounts/{address}): one row per run and wallet (reserve, treasury).
-- call_seq pairs each account with the price call made right after it (as fetch_reserve/fetch_treasury do).
select
    {{ run_id('filename') }}                           as run_id,
    {{ run_started_at('filename') }}                   as run_started_at,
    {{ call_seq('filename') }}                         as call_seq,
    json ->> '$.body.data[0].address'                  as address,
    {{ to_ts("json ->> '$.body.data[0].timestamp'") }} as ts,
    cast(json ->> '$.body.data[0].block_number' as bigint) as block_number,
    coalesce({{ rao("json ->> '$.body.data[0].balance_free'") }}, 0) as free_tao,
    cast(json ->> '$.fetched_at' as timestamp)         as fetched_at
from {{ source('bronze', 'taostats_accounts') }}
where {{ not_local('filename') }}
