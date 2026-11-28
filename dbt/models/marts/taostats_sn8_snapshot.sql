-- Mirrors fetch_snapshot(): latest SN8 pool state + 24h market aggregates, 1 row, newest complete run.
select p.ts, p.block_number,
       cast({{ var("netuid") }} as integer) as netuid, 'Vanta' as name,
       cast(p.alpha_price_tao as double) as alpha_price_tao, cast(p.market_cap_tao as double) as market_cap_tao,
       cast(p.liquidity_tao as double) as liquidity_tao, cast(p.tao_in_pool as double) as tao_in_pool,
       cast(p.alpha_in_pool as double) as alpha_in_pool, cast(p.alpha_staked as double) as alpha_staked,
       cast(p.total_alpha as double) as total_alpha, cast(p.root_prop as double) as root_prop,
       cast(a.tao_volume_24h as double) as tao_volume_24h, cast(a.tao_buy_volume_24h as double) as tao_buy_volume_24h,
       cast(a.tao_sell_volume_24h as double) as tao_sell_volume_24h, cast(a.alpha_volume_24h as double) as alpha_volume_24h,
       a.buys_24h, a.sells_24h, a.buyers_24h, a.sellers_24h,
       cast(a.high_24h_tao as double) as high_24h_tao, cast(a.low_24h_tao as double) as low_24h_tao,
       cast(a.price_chg_1h_pct as double) as price_chg_1h_pct, cast(a.price_chg_1d_pct as double) as price_chg_1d_pct,
       cast(a.price_chg_1w_pct as double) as price_chg_1w_pct, cast(a.price_chg_1m_pct as double) as price_chg_1m_pct,
       date_trunc('second', p.fetched_at) as synced_at
from {{ ref('stg_taostats__pools') }} p
left join {{ ref('stg_taostats__pools_aggregate') }} a on a.run_id = p.run_id
where p.run_id = {{ latest_run() }}
