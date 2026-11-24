-- Every SN8 burn_alpha call (/v1/subnets/burns). Raw runs only hold the last ~2 h, so this is the NEWEST burns
-- seed (full cache) plus every raw burn page, deduplicated on burn_key (same key as sync_dune.burn_key()).
with seed_file as (
    select json, filename from {{ source('bronze', 'burns_seed') }}
    qualify row_number() over (order by filename desc) = 1          -- newest seed only
),
seed as (
    select unnest(map_values(cast(json as map(varchar, json)))) as d, timestamp '1970-01-01' as fetched_at
    from seed_file
),
pages as (
    select unnest(cast(json -> '$.body.data' as json[])) as d, cast(json ->> '$.fetched_at' as timestamp) as fetched_at
    from {{ source('bronze', 'taostats_burns') }}
    where {{ not_local('filename') }}
),
all_rows as (select * from seed union all select * from pages)
select
    concat_ws('|', d ->> 'block_number', coalesce(d ->> 'extrinsic_id', 'None'), d ->> 'hotkey', d ->> 'coldkey', d ->> 'amount') as burn_key,
    {{ to_ts("d ->> 'timestamp'") }}          as ts,
    cast(d ->> 'block_number' as bigint)      as block_number,
    d ->> 'extrinsic_id'                      as extrinsic_id,
    d ->> 'hotkey'                            as hotkey,
    d ->> 'coldkey'                           as coldkey,
    {{ rao("d ->> 'amount'") }}               as alpha_burned,
    {{ rao("d ->> 'tao_value'") }}            as tao_value,
    fetched_at                                                      -- 1970-01-01 = came from the seed only
from all_rows
qualify row_number() over (partition by burn_key order by fetched_at desc) = 1
