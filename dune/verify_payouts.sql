-- Payouts in USDC on Base (verified on-chain): Vanta's Base USDC ledger rows matched against Base USDC transfers
-- sent by the payout wallet in the same tx. One tx can pay several subaccounts, so both sides
-- are summed per tx_hash. A tx counts as verified if on-chain USDC is within $10 of the ledger
-- (covers rounding/fees). SN8 payouts on Bittensor aren't indexed by Dune, so they aren't checked here.
WITH ledger AS (
    SELECT from_hex(substr(tx_hash, 3)) AS tx_hash,
           count(*) AS ledger_rows,
           sum(amount_usd) AS ledger_usd,
           max(ts) AS ts
    FROM dune.blockchain_explorators.vanta_payouts
    WHERE network = 'Base' AND asset = 'USDC'
    GROUP BY 1
),
chain AS (
    SELECT tx_hash, sum(amount) AS onchain_usdc
    FROM tokens.transfers
    WHERE blockchain = 'base'
      AND block_date >= DATE '2026-06-01'
      AND contract_address = 0x833589fcd6edb6e08f4c7c32d4f71b54bda02913  -- USDC on Base
      AND "from" = 0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3              -- payout wallet
      AND tx_hash IN (SELECT tx_hash FROM ledger)
    GROUP BY 1
),
checked AS (
    SELECT l.*, c.onchain_usdc,
           c.tx_hash IS NOT NULL AND abs(c.onchain_usdc - l.ledger_usd) <= 10 AS verified
    FROM ledger l
    LEFT JOIN chain c ON c.tx_hash = l.tx_hash
)
SELECT sum(ledger_rows) FILTER (WHERE verified) AS verified_payouts,
       sum(ledger_rows) AS base_payouts,
       round(100.0 * sum(ledger_rows) FILTER (WHERE verified) / sum(ledger_rows), 1) AS verified_pct,
       round(sum(onchain_usdc) FILTER (WHERE verified)) AS verified_usd,
       max(ts) AS checked_through
FROM checked
