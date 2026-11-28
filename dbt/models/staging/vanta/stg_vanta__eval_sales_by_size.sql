-- Lifetime evaluation sales by account size (evaluations.bySize[]), every run. size_usd NULL = a bucket Vanta gives no size.
select run_id, run_started_at,
       {{ num("d ->> 'sizeUsd'") }}   as size_usd,
       cast(d ->> 'count' as bigint)  as sales,
       {{ num("d ->> 'usd'") }}       as usd
from (select run_id, run_started_at, unnest(cast(coalesce(data -> '$.evaluations.bySize', '[]') as json[])) as d
      from {{ ref('stg_vanta__transparency') }} where ok)
