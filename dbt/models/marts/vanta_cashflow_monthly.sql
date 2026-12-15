-- Monthly analytical mart (local DuckDB / dbt gold): Evaluation Sales vs. On-Chain Payouts & Buybacks.
-- Eval sales are self-reported by Vanta (/api/transparency, since 2026-02-25); payouts are on-chain ledger
-- rows (first on-chain payout 2026-06-30, excl. subaccount 2753; bank withdrawals have no dated rows);
-- buyback events are valued in USD at settlement. The current month is partial.
with months as (
    select distinct date_trunc('month', ts) as month
    from (
        select day as ts from {{ ref('vanta_eval_sales_daily') }}
        union all
        select ts from {{ ref('vanta_payouts') }}
        union all
        select ts from {{ ref('vanta_buyback_events') }}
    )
),
evals as (
    select date_trunc('month', day) as month,
           cast(sum(usd) as double) as eval_sales_usd,
           cast(sum(coalesce(card_usd, 0.0)) as double) as eval_card_usd,
           cast(sum(coalesce(crypto_usd, 0.0)) as double) as eval_crypto_usd,
           cast(sum(coalesce(sales, 0)) as bigint) as eval_sales_count
    from {{ ref('vanta_eval_sales_daily') }}
    group by 1
),
payouts as (
    select date_trunc('month', ts) as month,
           cast(sum(amount_usd) as double) as onchain_payouts_usd,
           cast(count(*) as bigint) as onchain_payouts_count
    from {{ ref('vanta_payouts') }}
    group by 1
),
buybacks as (
    select date_trunc('month', ts) as month,
           cast(sum(case when direction in ('buy', 'transfer_in') then coalesce(usd_value, 0.0) else 0.0 end) as double) as buyback_received_usd,
           cast(sum(case when direction = 'transfer_out' then coalesce(usd_value, 0.0) else 0.0 end) as double) as buyback_deployed_usd
    from {{ ref('vanta_buyback_events') }}
    group by 1
),
joined as (
    select m.month,
           coalesce(e.eval_sales_usd, 0.0) as eval_sales_usd,
           coalesce(e.eval_card_usd, 0.0) as eval_card_usd,
           coalesce(e.eval_crypto_usd, 0.0) as eval_crypto_usd,
           coalesce(e.eval_sales_count, 0) as eval_sales_count,
           coalesce(p.onchain_payouts_usd, 0.0) as onchain_payouts_usd,
           coalesce(p.onchain_payouts_count, 0) as onchain_payouts_count,
           coalesce(b.buyback_received_usd, 0.0) as buyback_received_usd,
           coalesce(b.buyback_deployed_usd, 0.0) as buyback_deployed_usd
    from months m
    left join evals e on e.month = m.month
    left join payouts p on p.month = m.month
    left join buybacks b on b.month = m.month
)
select month,
       eval_sales_usd,
       eval_card_usd,
       eval_crypto_usd,
       eval_sales_count,
       onchain_payouts_usd,
       onchain_payouts_count,
       buyback_received_usd,
       buyback_deployed_usd,
       eval_sales_usd - onchain_payouts_usd as net_eval_minus_payouts_usd,
       sum(eval_sales_usd) over (order by month rows between unbounded preceding and current row) as cum_eval_sales_usd,
       sum(onchain_payouts_usd) over (order by month rows between unbounded preceding and current row) as cum_onchain_payouts_usd,
       sum(buyback_deployed_usd) over (order by month rows between unbounded preceding and current row) as cum_buyback_deployed_usd,
       sum(eval_sales_usd - onchain_payouts_usd) over (order by month rows between unbounded preceding and current row) as cum_net_eval_minus_payouts_usd
from joined
order by month
