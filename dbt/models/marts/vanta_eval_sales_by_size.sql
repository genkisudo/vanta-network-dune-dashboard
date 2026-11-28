-- Mirrors fetch_eval_sales() by-size rows (lifetime; size_usd NULL = no size given by Vanta).
select cast(size_usd as double) as size_usd, sales, cast(usd as double) as usd
from {{ ref('stg_vanta__eval_sales_by_size') }}
where run_id = (select run_id from {{ ref('int_eval_sales_run') }})
