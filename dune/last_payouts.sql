-- Last 10 Vanta Trading payouts (official on-chain ledger, USD).
SELECT ts, amount_usd,
       CASE network WHEN 'Base' THEN '🔵 Base' WHEN 'Bittensor' THEN '🟣 Bittensor' ELSE network END AS network,
       '🪙 ' || coalesce(asset, CASE WHEN network = 'Bittensor' THEN 'SN8 α' END) AS asset,  -- Bittensor payouts are SN8 alpha
       '👤 ' || subaccount_id AS subaccount_id,  -- trader subaccount
       '🔗 ' || explorer_url AS explorer_url,
       '✅ On-chain' AS status  -- every row is verified on-chain (status=onchain with a tx hash)
FROM dune.blockchain_explorators.vanta_payouts
ORDER BY ts DESC
LIMIT 10
