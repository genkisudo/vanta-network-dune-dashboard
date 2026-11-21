-- Vanta Trading payout KPIs + current on-chain reserve.
-- Payouts: SN8 alpha transfers out of the reserve since 2026-06-01, internal wallets excluded (see sync_dune.py).
-- USD now = alpha x current pool price (TAO/alpha) x current TAO/USD, from vanta_reserve_snapshot.
WITH r AS (SELECT * FROM dune.blockchain_explorators.vanta_reserve_snapshot),
a AS (SELECT array_sort(array_agg(alpha)) AS v FROM dune.blockchain_explorators.vanta_reserve_payouts),
m AS (  -- exact median (approx_percentile was ~15% off on this small table)
  SELECT (element_at(v, (cardinality(v) + 1) / 2) + element_at(v, cardinality(v) / 2 + 1)) / 2 AS median_alpha FROM a
),
p AS (
  SELECT count(*) AS payouts, count(DISTINCT recipient) AS recipients, sum(alpha) AS total_alpha,
         avg(alpha) AS avg_alpha, sum(usd_value) AS total_usd_at_payout,
         min(ts) AS first_payout, max(ts) AS last_payout
  FROM dune.blockchain_explorators.vanta_reserve_payouts
)
SELECT p.payouts, p.recipients, p.total_alpha, p.avg_alpha, m.median_alpha,
       p.total_alpha  * r.alpha_price_tao * r.tao_usd AS total_usd_now,
       p.avg_alpha    * r.alpha_price_tao * r.tao_usd AS avg_usd_now,
       m.median_alpha * r.alpha_price_tao * r.tao_usd AS median_usd_now,
       p.total_usd_at_payout, p.first_payout, p.last_payout,
       r.alpha_balance AS reserve_alpha, r.free_tao AS reserve_free_tao, r.total_tao AS reserve_total_tao,
       r.total_usd AS reserve_usd, r.alpha_price_tao, r.tao_usd, r.ts AS reserve_as_of
FROM p CROSS JOIN m CROSS JOIN r
