-- Payout KPIs that need no Base data (the on-chain part of dune/kpis.sql), 1 row. Exact median.
-- last_30d is relative to the newest ledger fetch, not the build time, so rebuilding gives the same result.
with p as (select * from {{ ref('vanta_payouts') }}),
ledger_as_of as (select max(synced_at) as t from {{ ref('vanta_payout_totals') }})
select count(*) as payouts,
       count(distinct subaccount_id) as subaccounts_paid,
       sum(amount_usd) as total_usd,
       avg(amount_usd) as avg_usd,
       percentile_cont(0.5) within group (order by amount_usd) as median_usd,  -- exact, same as kpis.sql
       max(amount_usd) as largest_usd,
       sum(amount_usd) filter (where ts >= (select t from ledger_as_of) - interval 30 day) as last_30d_usd,
       min(ts) as first_payout,
       max(ts) as last_payout
from p
