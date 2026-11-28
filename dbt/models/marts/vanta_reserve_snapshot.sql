-- Mirrors fetch_reserve(): reserve SN8 alpha (summed over hotkeys) + free TAO, priced with the TAO/USD call
-- made right after the account call (next call_seq), newest run.
with acct as (
    select * from {{ ref('stg_taostats__accounts') }}
    where address = '{{ var("reserve") }}' and run_id = {{ latest_run(ref('stg_taostats__accounts')) }}
),
alpha as (
    select b.run_id, sum(b.alpha) as alpha, sum(b.alpha_as_tao) as alpha_tao
    from {{ ref('stg_taostats__account_alpha_balances') }} b
    join acct a on a.run_id = b.run_id and a.call_seq = b.call_seq
    where b.netuid = {{ var("netuid") }}
    group by 1
),
price as (
    select p.price_usd from {{ ref('stg_taostats__price') }} p join acct a on a.run_id = p.run_id
    where p.asset = 'tao' and p.call_seq > a.call_seq
    order by p.call_seq limit 1
)
select a.ts, a.block_number, a.address as wallet,
       cast(coalesce(al.alpha, 0) as double) as alpha_balance,
       cast(coalesce(al.alpha_tao, 0) as double) as alpha_value_tao,
       cast(al.alpha_tao / nullif(al.alpha, 0) as double) as alpha_price_tao,
       cast(a.free_tao as double) as free_tao,
       cast(coalesce(al.alpha_tao, 0) + a.free_tao as double) as total_tao,
       (select price_usd from price) as tao_usd,
       cast(coalesce(al.alpha_tao, 0) + a.free_tao as double) * (select price_usd from price) as total_usd,
       date_trunc('second', a.fetched_at) as synced_at
from acct a left join alpha al on al.run_id = a.run_id
