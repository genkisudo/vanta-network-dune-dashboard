-- Top 10 largest single Vanta Trading payouts (on-chain ledger, USD). First on-chain payout: 2026-06-30.
-- EXCLUDED_PAYOUT_SUBACCOUNTS (sync_dune.py): subaccount 2753 went back to Vanta's buyback wallet.
SELECT ts, amount_usd,
       CASE network WHEN 'Base' THEN '🔵 Base' WHEN 'Bittensor' THEN '🟣 Bittensor' ELSE coalesce(network, 'Unknown') END AS network,
       '🪙 ' || coalesce(asset, CASE WHEN network = 'Bittensor' THEN 'SN8 α' ELSE 'Unknown' END) AS asset,  -- Bittensor payouts are SN8 alpha
       '👤 ' || coalesce(subaccount_id, '—') AS subaccount_id,  -- ledger subaccount, not a trader count
       CASE WHEN explorer_url IS NOT NULL THEN '🔗 ' || explorer_url ELSE '' END AS explorer_url,
       '✅ On-chain' AS status  -- every row is on-chain (status=onchain with a tx hash)
FROM dune.blockchain_explorators.vanta_payouts
WHERE coalesce(subaccount_id, '') NOT IN ('2753')  -- EXCLUDED_PAYOUT_SUBACCOUNTS
ORDER BY amount_usd DESC, ts DESC, tx_hash, subaccount_id
LIMIT 10
