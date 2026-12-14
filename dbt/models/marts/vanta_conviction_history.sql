-- Mirrors fetch_conviction_history(): daily SN8 conviction lock history of the treasury (subnet owner) wallet,
-- deduplicated by block_number, sorted ascending. 0 rows when bronze has no conviction history file yet.
select
    ts,
    block_number,
    coldkey,
    hotkey,
    cast(alpha_locked as double) as alpha_locked,
    cast(tao_locked as double) as tao_locked,
    cast(conviction as double) as conviction,
    perpetual,
    is_owner_hotkey,
    is_owner_coldkey
from {{ ref('stg_taostats__conviction_history') }}
where run_id = {{ latest_run() }}
  and coldkey = '{{ var("treasury") }}'
  and alpha_locked is not null
qualify row_number() over (partition by block_number order by call_seq desc) = 1
order by block_number
