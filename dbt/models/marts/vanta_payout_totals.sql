-- Mirrors fetch_payout_totals(): verify.json lifetime totals (all rails), newest run. synced_at = fetch time.
select paid_to_date_usd, rewards, verifiable_rewards, crypto_rewards, bank_rewards, traders_paid,
       paying_since, generated_at, date_trunc('second', fetched_at) as synced_at
from {{ ref('stg_vanta__payout_totals') }}
where run_id = {{ latest_run(ref('stg_vanta__payout_totals')) }} and ok
