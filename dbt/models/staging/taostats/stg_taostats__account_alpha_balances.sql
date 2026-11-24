-- Alpha balances inside each account response: one row per run, wallet, subnet and hotkey.
with rows as (
    select filename, json ->> '$.body.data[0].address' as address,
           unnest(cast(coalesce(json -> '$.body.data[0].alpha_balances', '[]') as json[])) as b
    from {{ source('bronze', 'taostats_accounts') }}
    where {{ not_local('filename') }}
)
select
    {{ run_id('filename') }}                as run_id,
    {{ call_seq('filename') }}              as call_seq,
    address,
    cast(b ->> 'netuid' as integer)         as netuid,
    b ->> 'hotkey'                          as hotkey,
    {{ rao("b ->> 'balance'") }}            as alpha,
    {{ rao("b ->> 'balance_as_tao'") }}     as alpha_as_tao
from rows
