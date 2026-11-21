-- Top 10 largest single Vanta Trading payouts (official on-chain ledger, USD) since 2026-06-01.
SELECT ts, amount_usd, network, asset, subaccount_id, explorer_url
FROM dune.blockchain_explorators.vanta_payouts
ORDER BY amount_usd DESC
LIMIT 10
