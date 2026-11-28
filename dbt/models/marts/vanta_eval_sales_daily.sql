-- Mirrors fetch_eval_sales() daily rows (self-reported by Vanta), sorted by day. Empty when the tables are skipped.
select day, cast(usd as double) as usd, cast(card_usd as double) as card_usd, cast(crypto_usd as double) as crypto_usd, sales
from {{ ref('stg_vanta__eval_sales_daily') }}
where run_id = (select run_id from {{ ref('int_eval_sales_run') }})
order by day
