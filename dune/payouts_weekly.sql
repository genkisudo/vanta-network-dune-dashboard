-- Weekly on-chain payouts (Vanta's ledger, USD) from the first on-chain row (2026-06-30), with the running total.
-- Feeds the "Payouts per week" chart: columns = weekly USD, line = cumulative USD (right axis).
-- The current week is partial. EXCLUDED_PAYOUT_SUBACCOUNTS (sync_dune.py): subaccount 2753 is not a trader payout.
SELECT date_trunc('week', ts) AS week,
       round(sum(amount_usd)) AS paid_usd,
       count(*) AS payouts,
       round(sum(sum(amount_usd)) OVER (ORDER BY date_trunc('week', ts))) AS cumulative_usd
FROM dune.blockchain_explorators.vanta_payouts
WHERE coalesce(subaccount_id, '') NOT IN ('2753')  -- EXCLUDED_PAYOUT_SUBACCOUNTS
GROUP BY 1
ORDER BY 1
