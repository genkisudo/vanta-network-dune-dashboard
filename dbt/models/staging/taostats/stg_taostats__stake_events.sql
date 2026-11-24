-- SN8 stake events of the reserve and buyback wallets (/v1/subnets/stake-events), all pages of each run.
-- queried_wallet = the coldkey the sync asked for (params). Deduplicated on (run_id, event_id).
-- Business rules (unstake + transfer = outflow, INTERNAL wallets, buy/sell direction) belong in gold.
with rows as (
    select filename, json -> '$.params' as params, cast(json ->> '$.fetched_at' as timestamp) as fetched_at,
           unnest(cast(json -> '$.body.data' as json[])) as d
    from {{ source('bronze', 'taostats_stake_events') }}
    where {{ not_local('filename') }}
)
select
    {{ run_id('filename') }}                     as run_id,
    {{ run_started_at('filename') }}             as run_started_at,
    params ->> 'coldkey'                         as queried_wallet,
    d ->> 'id'                                   as event_id,
    {{ to_ts("d ->> 'timestamp'") }}             as ts,
    cast(d ->> 'block_number' as bigint)         as block_number,
    d ->> 'extrinsic_id'                         as extrinsic_id,
    d ->> 'action'                               as action,
    d ->> 'coldkey'                              as coldkey,
    d ->> 'hotkey'                               as hotkey,
    cast(d ->> 'is_transfer' as boolean)         as is_transfer,
    nullif(d ->> 'transfer_address', '')         as transfer_address,
    {{ rao("d ->> 'alpha'") }}                   as alpha,
    {{ rao("d ->> 'amount'") }}                  as tao_value,
    {{ num("d ->> 'usd'") }}                     as usd_value,
    {{ num("d ->> 'alpha_price_in_tao'") }}      as alpha_price_tao,
    fetched_at
from rows
qualify row_number() over (partition by run_id, event_id order by fetched_at desc) = 1
