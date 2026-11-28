-- Runs whose raw files are complete enough for gold. Failed syncs also land raw files in GCS, so a run must have:
-- the last page (next_page null) of the reserve and buyback stake events, both wallet accounts, a TAO price call
-- after each, verify.json with ok=true, and payouts.csv. Only CI runs (`_gh`) count. Every gold mart reads the
-- newest of these runs (latest_run()), so all marts come from the same run.
with stake_last_page as (
    select {{ run_id('filename') }} as run_id, json ->> '$.params.coldkey' as wallet
    from {{ source('bronze', 'taostats_stake_events') }}
    where json -> '$.body.pagination' ->> 'next_page' is null
),
acct as (
    select a.run_id, a.address,
           exists (select 1 from {{ ref('stg_taostats__price') }} p
                   where p.run_id = a.run_id and p.asset = 'tao' and p.call_seq > a.call_seq) as priced
    from {{ ref('stg_taostats__accounts') }} a
)
select r.run_id
from (select distinct run_id from {{ ref('stg_vanta__payouts') }}) r
where r.run_id like '%\_gh%' escape '\'
  and exists (select 1 from stake_last_page s where s.run_id = r.run_id and s.wallet = '{{ var("reserve") }}')
  and exists (select 1 from stake_last_page s where s.run_id = r.run_id and s.wallet = '{{ var("buyback") }}')
  and exists (select 1 from acct a where a.run_id = r.run_id and a.address = '{{ var("reserve") }}' and a.priced)
  and exists (select 1 from acct a where a.run_id = r.run_id and a.address = '{{ var("treasury") }}' and a.priced)
  and exists (select 1 from {{ ref('stg_vanta__payout_totals') }} t where t.run_id = r.run_id and t.ok)
