-- Vanta Trading payout KPIs + current on-chain reserve.
-- Payouts: Vanta's official on-chain ledger (verify.json, status=onchain: USDC on Base + SN8 on Bittensor) since 2026-06-01.
--   Bank (Stripe) payouts are not included. Cross-check: payoutjunction.com/firms/vanta-trading.
-- Reserve: SN8 alpha in reserve wallet 5EBz...uYn (Taostats, alpha x pool price x TAO/USD)
--   + USDC held by Vanta's Base payout wallet 0xdfbe...1ab3 (Dune's native Base data).
WITH a AS (SELECT array_sort(array_agg(amount_usd)) AS v FROM dune.blockchain_explorators.vanta_payouts),
m AS (  -- exact median (approx_percentile was ~15% off on small tables)
  SELECT (element_at(v, (cardinality(v) + 1) / 2) + element_at(v, cardinality(v) / 2 + 1)) / 2 AS median_usd FROM a
),
p AS (
  SELECT count(*) AS payouts, count(DISTINCT subaccount_id) AS subaccounts_paid, sum(amount_usd) AS total_usd,
         avg(amount_usd) AS avg_usd, max(amount_usd) AS largest_usd,
         sum(amount_usd) FILTER (WHERE ts >= now() - INTERVAL '30' DAY) AS last_30d_usd,
         min(ts) AS first_payout, max(ts) AS last_payout
  FROM dune.blockchain_explorators.vanta_payouts
),
usdc AS (
  SELECT coalesce(sum(CASE WHEN "to" = 0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3 THEN amount ELSE -amount END), 0) AS usdc
  FROM tokens.transfers
  WHERE blockchain = 'base'
    AND contract_address = 0x833589fcd6edb6e08f4c7c32d4f71b54bda02913  -- native USDC on Base
    AND (("to" = 0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3) OR ("from" = 0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3))
),
r AS (SELECT * FROM dune.blockchain_explorators.vanta_reserve_snapshot)
SELECT p.payouts, p.subaccounts_paid, p.total_usd, p.avg_usd, m.median_usd, p.largest_usd, p.last_30d_usd,
       p.first_payout, p.last_payout,
       r.total_usd + usdc.usdc AS reserve_usd,
       r.alpha_balance AS reserve_sn8_alpha, r.total_usd AS reserve_sn8_usd, usdc.usdc AS reserve_usdc,
       r.alpha_price_tao, r.tao_usd, r.ts AS reserve_as_of
FROM p CROSS JOIN m CROSS JOIN usdc CROSS JOIN r
