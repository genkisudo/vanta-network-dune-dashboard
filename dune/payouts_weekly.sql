-- Weekly on-chain payouts (Vanta's official ledger, USD) since 2026-06-01, with the running total.
-- Feeds the "Payouts per week" chart: columns = weekly USD, line = cumulative USD (right axis).
SELECT date_trunc('week', ts) AS week,
       round(sum(amount_usd)) AS paid_usd,
       count(*) AS payouts,
       round(sum(sum(amount_usd)) OVER (ORDER BY date_trunc('week', ts))) AS cumulative_usd
FROM dune.blockchain_explorators.vanta_payouts
GROUP BY 1
ORDER BY 1
