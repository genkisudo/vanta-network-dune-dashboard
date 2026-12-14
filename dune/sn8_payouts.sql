-- SN8 payouts on Bittensor, verified on-chain (vanta_sn8_payout_verification, synced from Taostats).
-- A payout is two hops: Vanta's miner wallet 5EBzTWPQ… -> a per-trader wallet -> the trader's address.
-- The ledger links the 2nd hop; "verified" = the miner wallet sent the trader wallet >= the paid alpha in the 7 days
-- before. Rows that went back to a Vanta wallet (to_vanta_wallet, subaccount 2753) are left out.
-- Those rows are also EXCLUDED_PAYOUT_SUBACCOUNTS in sync_dune.py, so they are not in vanta_payouts.
-- The totals repeat on every row so the counter tile can read row 1.
SELECT ts,
       amount_usd,
       round(alpha, 2) AS alpha,
       CASE status WHEN 'verified' THEN '✅ Verified' WHEN 'funded_elsewhere' THEN '⚠️ Not funded by miner wallet'
                   WHEN 'signed_by_reserve' THEN '✅ Sent by miner wallet' ELSE '❔ ' || status END AS status,
       '👤 ' || subaccount_id AS subaccount_id,
       '🔗 https://taostats.io/extrinsic/' || funding_extrinsic_id AS funding_tx,   -- hop 1: miner wallet -> trader wallet
       '🔗 https://taostats.io/extrinsic/' || tx_hash AS payout_tx,                 -- hop 2: the ledger's tx
       round(sum(CASE WHEN status = 'verified' THEN amount_usd END) OVER ()) AS verified_usd,
       count(CASE WHEN status = 'verified' THEN 1 END) OVER () AS verified_payouts,
       count(*) OVER () AS sn8_payouts
FROM dune.blockchain_explorators.vanta_sn8_payout_verification
WHERE status <> 'to_vanta_wallet'
ORDER BY ts DESC
