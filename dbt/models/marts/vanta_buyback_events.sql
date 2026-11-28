-- Mirrors fetch_buyback(): every SN8 stake event of the buyback wallet with a direction, newest run,
-- deduplicated on (extrinsic_id, hotkey, direction).
with ev as (
    select *,
           case when is_transfer then case when action = 'stake' then 'transfer_in' else 'transfer_out' end
                else case when action = 'stake' then 'buy' else 'sell' end end as direction
    from {{ ref('stg_taostats__stake_events') }}
    where queried_wallet = '{{ var("buyback") }}'
      and run_id = {{ latest_run(ref('stg_taostats__stake_events')) }}
)
select ts, block_number, extrinsic_id, direction, transfer_address as counterparty, hotkey,
       cast(alpha as double) as alpha, cast(tao_value as double) as tao_value, usd_value, alpha_price_tao
from ev
qualify row_number() over (partition by extrinsic_id, hotkey, direction order by fetched_at desc, event_id desc) = 1
