-- Mirrors fetch_vanta_payouts() after without_excluded_payouts(): on-chain ledger rows with a tx hash
-- since payouts_since, newest run only, minus EXCLUDED_PAYOUT_SUBACCOUNTS (sync_dune.py).
-- Silver already dedups on (tx_hash, subaccount_id, amount_usd, ts).
select ts, amount_usd, network, asset, tx_hash, explorer_url, subaccount_id, subaccount_url
from {{ ref('stg_vanta__payouts') }}
where run_id = {{ latest_run() }}
  and status = 'onchain' and tx_hash is not null
  and ts >= cast('{{ var("payouts_since") }}' as timestamp)
  and coalesce(subaccount_id, '') not in (
    {%- for sid in var('excluded_payout_subaccounts') -%}
    '{{ sid }}'{% if not loop.last %}, {% endif %}
    {%- endfor -%}
  )
