-- vanta_daily_history rows from Cloud Storage (vanta/daily/), one per daily run on main.
-- is_latest_of_day: the rule for reruns (newest row per UTC day wins), same as dune/history.sql.
select
    {{ to_ts("json ->> 'synced_at'") }}               as synced_at,
    cast({{ to_ts("json ->> 'synced_at'") }} as date) as synced_date,
    {% for c in ['alpha_price_tao','market_cap_tao','tao_usd','reserve_alpha','reserve_sn8_usd','treasury_tao','treasury_usd',
                 'onchain_paid_usd','paid_all_rails_usd','volume_30d_usd'] -%}
    {{ num("json ->> '" ~ c ~ "'") }} as {{ c }},
    {% endfor -%}
    cast(json ->> 'onchain_payouts' as bigint)        as onchain_payouts,
    cast(json ->> 'payouts_all_rails' as bigint)      as payouts_all_rails,
    cast(json ->> 'total_traders' as bigint)          as total_traders,
    cast(json ->> 'funded_traders' as bigint)         as funded_traders,  -- null before 2026-11-25
    {{ num("json ->> 'conviction_alpha'") }}          as conviction_alpha,  -- null before 2026-12-07
    {{ num("json ->> 'locked_usd'") }}                as locked_usd,
    row_number() over (partition by cast({{ to_ts("json ->> 'synced_at'") }} as date)
                       order by {{ to_ts("json ->> 'synced_at'") }} desc) = 1 as is_latest_of_day
from {{ source('bronze', 'daily_history') }}
