-- Top 10 largest single Vanta Trading payouts (SN8 alpha) since 2026-06-01.
SELECT ts, recipient, alpha, tao_value, usd_value AS usd_at_payout, extrinsic_id
FROM dune.blockchain_explorators.vanta_reserve_payouts
ORDER BY alpha DESC
LIMIT 10
