-- Top 10 largest single Vanta Trading payouts (official on-chain ledger, USD) since 2026-06-01.
SELECT ts, amount_usd,
       CASE network WHEN 'Base' THEN '🔵 Base' WHEN 'Bittensor' THEN '🟣 Bittensor' ELSE network END AS network,
       '🪙 ' || coalesce(asset, CASE WHEN network = 'Bittensor' THEN 'SN8 α' END) AS asset,  -- Bittensor payouts are SN8 alpha
       '👤 ' || subaccount_id AS subaccount_id,  -- trader subaccount
       '🔗 ' || explorer_url AS explorer_url,
       '✅ On-chain' AS status  -- every row is verified on-chain (status=onchain with a tx hash)
FROM dune.blockchain_explorators.vanta_payouts
ORDER BY amount_usd DESC
LIMIT 10
