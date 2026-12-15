-- Mirrors sn8_verification() in sync_dune.py: one row per SN8 (Bittensor) ledger payout, checked on-chain.
-- Runs on all on-chain Bittensor ledger rows (including EXCLUDED_PAYOUT_SUBACCOUNTS, which get status to_vanta_wallet).
with sn8_payouts as (
    select
        ts,
        amount_usd,
        subaccount_id,
        tx_hash
    from {{ ref('stg_vanta__payouts') }}
    where run_id = {{ latest_run() }}
      and status = 'onchain'
      and tx_hash is not null
      and ts >= cast('{{ var("payouts_since") }}' as timestamp)
      and network = 'Bittensor'
),
joined as (
    select
        p.ts,
        p.amount_usd,
        p.subaccount_id,
        p.tx_hash,
        t.tx_hash is not null as has_tx,
        t.tx_ts,
        t.block_number,
        t.extrinsic_id,
        t.signer,
        t.recipient,
        cast(t.alpha as double) as alpha
    from sn8_payouts p
    left join {{ ref('stg_taostats__sn8_payout_txs') }} t
      on t.tx_hash = p.tx_hash
),
funding_matches as (
    select
        j.ts,
        j.amount_usd,
        j.subaccount_id,
        j.tx_hash,
        o.alpha as outflow_alpha,
        o.extrinsic_id as outflow_extrinsic_id,
        o.ts as outflow_ts,
        row_number() over (
            partition by j.ts, j.amount_usd, coalesce(j.subaccount_id, ''), j.tx_hash
            order by o.ts desc, o.block_number desc, o.extrinsic_id desc
        ) as rn_desc
    from joined j
    join {{ ref('vanta_reserve_outflows') }} o
      on j.has_tx
     and j.signer != '{{ var("reserve") }}'
     and o.recipient = j.signer
     and epoch(j.tx_ts) - epoch(o.ts) between 0 and 604800
),
funding_agg as (
    select
        ts,
        amount_usd,
        subaccount_id,
        tx_hash,
        round(sum(outflow_alpha), 9) as reserve_funded_alpha,
        max(case when rn_desc = 1 then outflow_extrinsic_id end) as funding_extrinsic_id,
        max(case when rn_desc = 1 then outflow_ts end) as funding_ts
    from funding_matches
    group by 1, 2, 3, 4
)
select
    j.ts,
    j.amount_usd,
    j.subaccount_id,
    j.tx_hash,
    j.tx_ts,
    j.block_number,
    j.extrinsic_id,
    j.signer,
    j.recipient,
    j.alpha,
    f.reserve_funded_alpha,
    f.funding_extrinsic_id,
    f.funding_ts,
    case
        when not j.has_tx then 'tx_not_found'
        when j.recipient in (
            {%- for w in var('internal_wallets') -%}
            '{{ w }}'{% if not loop.last %}, {% endif %}
            {%- endfor -%}
        ) then 'to_vanta_wallet'
        when j.signer = '{{ var("reserve") }}' then 'signed_by_reserve'
        when j.alpha is not null and coalesce(f.reserve_funded_alpha, 0) >= j.alpha * 0.99 then 'verified'
        else 'funded_elsewhere'
    end as status
from joined j
left join funding_agg f
  on f.ts = j.ts
 and f.amount_usd = j.amount_usd
 and coalesce(f.subaccount_id, '') = coalesce(j.subaccount_id, '')
 and f.tx_hash = j.tx_hash
order by j.ts, j.tx_hash, coalesce(j.subaccount_id, '')
