-- Last 10 Vanta Trading payouts (official on-chain ledger, USD).
SELECT ts, amount_usd, network, asset, subaccount_id, explorer_url
FROM dune.blockchain_explorators.vanta_payouts
ORDER BY ts DESC
LIMIT 10
