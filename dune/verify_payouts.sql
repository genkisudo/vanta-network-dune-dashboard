-- Payouts in USDC on Base (verified on-chain): Vanta's Base USDC ledger rows matched against Base USDC transfers
-- sent by the payout wallet in the same tx. One tx can pay several subaccounts, so both sides
-- are summed per tx_hash. A tx counts as verified if on-chain USDC is within $10 of the ledger
-- (covers rounding/fees). SN8 payouts on Bittensor aren't indexed by Dune, so they aren't checked here.
WITH ledger AS (
    SELECT try(from_hex(regexp_replace(lower(tx_hash), '^0x', ''))) AS tx_hash,
           count(*) AS ledger_rows,
           sum(amount_usd) AS ledger_usd,
           max(ts) AS ts
    FROM dune.blockchain_explorators.vanta_payouts
    WHERE network = 'Base' AND asset = 'USDC'
      AND coalesce(subaccount_id, '') NOT IN ('2753')  -- EXCLUDED_PAYOUT_SUBACCOUNTS (sync_dune.py)
    GROUP BY 1
),
chain AS (
    SELECT tx_hash, sum(amount) AS onchain_usdc
    FROM tokens.transfers
    WHERE blockchain = 'base'
      AND block_date >= DATE '2026-06-01'
      AND contract_address = 0x833589fcd6edb6e08f4c7c32d4f71b54bda02913  -- USDC on Base
      AND "from" IN (
          0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3,  -- primary payout wallet
          0x68f1e7e4f72fbb32b66e74a6f123a5acba2dbfa2   -- secondary payout wallet
      )
      AND tx_hash IN (SELECT tx_hash FROM ledger)
    GROUP BY 1
),
checked AS (
    SELECT l.*, c.onchain_usdc,
           c.tx_hash IS NOT NULL AND abs(c.onchain_usdc - l.ledger_usd) <= 10 AS verified
    FROM ledger l
    LEFT JOIN chain c ON c.tx_hash = l.tx_hash
)
SELECT coalesce(sum(ledger_rows) FILTER (WHERE verified), 0) AS verified_payouts,
       coalesce(sum(ledger_rows), 0) AS base_payouts,
       round(100.0 * coalesce(sum(ledger_rows) FILTER (WHERE verified), 0) / nullif(sum(ledger_rows), 0), 1) AS verified_pct,
       round(coalesce(sum(onchain_usdc) FILTER (WHERE verified), 0)) AS verified_usd,
       max(ts) AS checked_through
FROM checked
