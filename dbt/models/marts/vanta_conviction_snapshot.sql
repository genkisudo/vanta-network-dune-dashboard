-- Mirrors fetch_conviction() + conviction_rows(): the treasury (subnet owner) lock only, 1 row, or 0 rows
-- if there is not exactly one lock for the treasury wallet or if alpha_locked <= 0.
-- USD uses treasury_reserve.tao_usd, the price call Python passes in (the one made for that wallet).
with own as (
    select *
    from {{ ref('stg_taostats__conviction') }}
    where run_id = {{ latest_run() }}
      and coldkey = '{{ var("treasury") }}'
)
select l.ts, l.block_number, l.coldkey, l.hotkey,
       cast(l.alpha_locked as double) as alpha_locked,
       cast(l.tao_locked as double) as tao_locked,
       cast(l.conviction as double) as conviction,
       l.perpetual, l.is_owner_hotkey, l.is_owner_coldkey,
       t.tao_usd,
       cast(l.tao_locked as double) * t.tao_usd as locked_usd,
       date_trunc('second', l.fetched_at) as synced_at
from own l
cross join {{ ref('treasury_reserve') }} t
where (select count(*) from own) = 1
  and l.alpha_locked > 0
