-- Last 10 Vanta Trading payouts (SN8 alpha).
SELECT ts, recipient, alpha, tao_value, usd_value AS usd_at_payout, extrinsic_id
FROM dune.blockchain_explorators.vanta_reserve_payouts
ORDER BY block_number DESC, extrinsic_id DESC
LIMIT 10
