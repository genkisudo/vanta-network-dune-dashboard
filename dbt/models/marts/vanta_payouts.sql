-- Mirrors fetch_vanta_payouts(): on-chain ledger rows with a tx hash since payouts_since, newest run only.
-- Silver already dedups on (tx_hash, subaccount_id, amount_usd, ts).
select ts, amount_usd, network, asset, tx_hash, explorer_url, subaccount_id, subaccount_url
from {{ ref('stg_vanta__payouts') }}
where run_id = {{ latest_run(ref('stg_vanta__payouts')) }}
  and status = 'onchain' and tx_hash is not null
  and ts >= cast('{{ var("payouts_since") }}' as timestamp)
