-- Vanta's lifetime totals over all rails (verify.json counters + rails), one row per run. Mirrors fetch_payout_totals().
select
    {{ run_id('filename') }}                                   as run_id,
    {{ run_started_at('filename') }}                           as run_started_at,
    cast(json ->> '$.body.ok' as boolean)                      as ok,
    {{ num("json ->> '$.body.counters.paid_to_date_usd'") }}   as paid_to_date_usd,
    cast(json ->> '$.body.counters.rewards' as bigint)         as rewards,
    cast(json ->> '$.body.counters.verifiable_rewards' as bigint) as verifiable_rewards,
    (select cast(r ->> 'rewards' as bigint) from (select unnest(cast(json -> '$.body.rails' as json[])) as r) where r ->> 'rail' = 'crypto') as crypto_rewards,
    (select cast(r ->> 'rewards' as bigint) from (select unnest(cast(json -> '$.body.rails' as json[])) as r) where r ->> 'rail' = 'bank')   as bank_rewards,
    cast(json ->> '$.body.counters.traders_paid' as bigint)    as traders_paid,
    {{ to_ts("json ->> '$.body.counters.paying_since'") }}     as paying_since,
    {{ to_ts("json ->> '$.body.generated_at'") }}              as generated_at,
    cast(json ->> '$.fetched_at' as timestamp)                 as fetched_at
from {{ source('bronze', 'vanta_verify_json') }}
where {{ not_local('filename') }}
