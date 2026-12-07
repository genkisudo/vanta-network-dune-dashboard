-- SN8 conviction lock of the subnet owner wallet 5F6tnxzA…jw8y (Taostats /v1/subnets/conviction).
-- Alpha locked to its own hotkey. A perpetual owner-hotkey lock cannot be unstaked, and the conviction
-- score equals the locked alpha. USD = locked TAO × TAO/USD at sync time. That alpha is already
-- inside treasury_reserve; this is not a second balance. Other coldkeys' locks are excluded.
SELECT round(alpha_locked) AS alpha_locked,
       round(tao_locked, 1) AS tao_locked,
       round(locked_usd) AS locked_usd,
       round(conviction) AS conviction,
       case when perpetual = 1 then 'yes' else 'no' end AS perpetual,
       ts AS as_of
FROM dune.blockchain_explorators.vanta_conviction_snapshot
