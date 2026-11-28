-- The eval-sales run the marts use: the newest complete run, only if Python would upload it (ok, a positive total,
-- daily rows that add up to it within $1: fetch_eval_sales() + eval_sales_check()). No row = the tables are skipped.
-- Not mirrored: the day-on-day "total went down" check, which needs the sync's baseline file.
select t.run_id
from {{ ref('stg_vanta__transparency') }} t
where t.run_id = {{ latest_run() }} and t.ok and t.net_usd > 0
  and abs((select sum(coalesce(d.usd, 0)) from {{ ref('stg_vanta__eval_sales_daily') }} d where d.run_id = t.run_id)
          - t.net_usd) <= 1
