-- Mirrors fetch_eval_sales() totals row: 1 row, or none when the tables are skipped.
select cast(net_usd as double) as net_usd, cast(card_net_usd as double) as card_net_usd,
       cast(crypto_usd as double) as crypto_usd, sales, cast(last_30d_usd as double) as last_30d_usd,
       since, as_of, date_trunc('second', fetched_at) as synced_at
from {{ ref('stg_vanta__transparency') }}
where run_id = (select run_id from {{ ref('int_eval_sales_run') }})
