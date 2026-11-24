-- Vanta's payout ledger (verify/payouts.csv), every row and status, typed. One copy per run.
-- Deduplicated within a run on the same key as fetch_vanta_payouts(). The on-chain / since-date filter is gold.
with src as (
    select * from {{ source('bronze', 'vanta_payouts_csv') }}
    where {{ not_local('filename') }}
)
select
    {{ run_id('filename') }}              as run_id,
    {{ run_started_at('filename') }}      as run_started_at,
    {{ to_ts('date_paid') }}              as ts,
    {{ num('amount_usd') }}               as amount_usd,
    nullif(status, '')                    as status,
    nullif(network, '')                   as network,
    nullif(asset, '')                     as asset,
    nullif(tx_hash, '')                   as tx_hash,
    nullif(explorer_url, '')              as explorer_url,
    nullif(subaccount_id, '')             as subaccount_id,
    nullif(subaccount_url, '')            as subaccount_url
from src
qualify row_number() over (partition by run_id, tx_hash, subaccount_id, amount_usd, ts order by ts) = 1
