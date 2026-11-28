-- Mirrors fetch_outflows(): reserve SN8 alpha transfers out (unstake + transfer) since payouts_since,
-- internal wallets excluded, deduplicated on extrinsic_id + hotkey, newest run.
with ev as (
    select * from {{ ref('stg_taostats__stake_events') }}
    where queried_wallet = '{{ var("reserve") }}'
      and run_id = {{ latest_run(ref('stg_taostats__stake_events')) }}
)
select ts, block_number, extrinsic_id, transfer_address as recipient, hotkey,
       cast(alpha as double) as alpha, cast(tao_value as double) as tao_value, usd_value, alpha_price_tao
from ev
where action = 'unstake' and is_transfer and transfer_address is not null
  and transfer_address not in ('{{ var("internal_wallets") | join("', '") }}')
  and ts >= cast('{{ var("payouts_since") }}' as timestamp)
qualify row_number() over (partition by extrinsic_id, hotkey order by fetched_at desc, event_id desc) = 1
