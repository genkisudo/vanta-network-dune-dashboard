-- Mirrors fetch_pool_history(): daily SN8 pool snapshots of the newest complete run, one row per block_number
-- (silver already dedups within a run).
select ts, block_number,
       cast(alpha_price_tao as double) as alpha_price_tao, cast(market_cap_tao as double) as market_cap_tao,
       cast(liquidity_tao as double) as liquidity_tao, cast(tao_in_pool as double) as tao_in_pool,
       cast(alpha_in_pool as double) as alpha_in_pool, cast(alpha_staked as double) as alpha_staked,
       cast(total_alpha as double) as total_alpha, cast(root_prop as double) as root_prop
from {{ ref('stg_taostats__pool_history') }}
where run_id = {{ latest_run() }}
order by block_number
