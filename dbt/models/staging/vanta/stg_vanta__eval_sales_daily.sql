-- Evaluation sales per day (sales.daily[]), every run. Rows without a date are dropped, like fetch_eval_sales().
select run_id, run_started_at,
       cast(left(d ->> 'date', 10) as timestamp) as day,
       {{ num("d ->> 'usd'") }}                  as usd,
       {{ num("d ->> 'cardUsd'") }}              as card_usd,
       {{ num("d ->> 'cryptoUsd'") }}            as crypto_usd,
       cast(d ->> 'count' as bigint)             as sales
from (select run_id, run_started_at, unnest(cast(data -> '$.sales.daily' as json[])) as d
      from {{ ref('stg_vanta__transparency') }} where ok)
where d ->> 'date' is not null
