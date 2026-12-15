-- Monthly analytical mart (local DuckDB / dbt gold): SN8 Token Locks & Burns over time.
-- Mirrors dune/locks_burns_monthly.sql + dune/burns_monthly.sql with MoM increase and % of 21M max supply.
-- Locked = Vanta owner-wallet perpetual conviction lock; Burned = all SN8 burn_alpha calls.
with months as (
    select distinct date_trunc('month', ts) as month
    from (
        select ts from {{ ref('taostats_sn8_alpha_burns') }}
        union all
        select ts from {{ ref('vanta_conviction_history') }}
        union all
        select ts from {{ ref('vanta_conviction_snapshot') }}
    )
),
burns_m as (
    select date_trunc('month', ts) as month,
           cast(sum(alpha_burned) as double) as burned_alpha,
           cast(count(*) as bigint) as burns_count
    from {{ ref('taostats_sn8_alpha_burns') }}
    group by 1
),
lock_points as (
    select ts, block_number, alpha_locked from {{ ref('vanta_conviction_history') }}
    union all
    select ts, block_number, alpha_locked from {{ ref('vanta_conviction_snapshot') }}
),
locks_m as (
    select date_trunc('month', ts) as month,
           cast(arg_max(alpha_locked, block_number) as double) as alpha_locked
    from lock_points
    group by 1
),
joined as (
    select m.month,
           coalesce(b.burned_alpha, 0.0) as burned_alpha,
           coalesce(b.burns_count, 0) as burns_count,
           l.alpha_locked as month_lock
    from months m
    left join burns_m b on b.month = m.month
    left join locks_m l on l.month = m.month
),
filled as (
    select month,
           coalesce(last_value(month_lock ignore nulls) over (order by month rows between unbounded preceding and current row), 0.0) as locked_alpha,
           burned_alpha,
           burns_count,
           sum(burned_alpha) over (order by month rows between unbounded preceding and current row) as cumulative_burned_alpha
    from joined
),
totals as (
    select month,
           locked_alpha,
           burned_alpha,
           burns_count,
           cumulative_burned_alpha,
           locked_alpha + cumulative_burned_alpha as total_locked_and_burned_alpha
    from filled
)
select month,
       locked_alpha,
       burned_alpha,
       burns_count,
       cumulative_burned_alpha,
       total_locked_and_burned_alpha,
       total_locked_and_burned_alpha - coalesce(lag(total_locked_and_burned_alpha) over (order by month), 0.0) as mom_increase_alpha,
       100.0 * total_locked_and_burned_alpha / 21000000.0 as pct_of_max_supply
from totals
order by month
