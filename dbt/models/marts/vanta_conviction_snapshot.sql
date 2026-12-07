-- Mirrors fetch_conviction(): the treasury (subnet owner) lock only, one row.
-- USD uses treasury_reserve.tao_usd, the price call Python passes in (the one made for that wallet).
select l.ts, l.block_number, l.coldkey, l.hotkey,
       cast(l.alpha_locked as double) as alpha_locked,
       cast(l.tao_locked as double) as tao_locked,
       cast(l.conviction as double) as conviction,
       l.perpetual, l.is_owner_hotkey, l.is_owner_coldkey,
       t.tao_usd,
       cast(l.tao_locked as double) * t.tao_usd as locked_usd,
       date_trunc('second', l.fetched_at) as synced_at
from {{ ref('stg_taostats__conviction') }} l
cross join {{ ref('treasury_reserve') }} t
where l.run_id = {{ latest_run() }}
  and l.coldkey = '{{ var("treasury") }}'
qualify row_number() over (partition by l.coldkey order by l.call_seq desc) = 1
