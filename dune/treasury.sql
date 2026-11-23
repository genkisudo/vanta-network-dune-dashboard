-- Treasury reserve: total balance in USD of Vanta wallet 5F6tnxzA…jw8y (free TAO + alpha on all subnets),
-- 1-row snapshot from Taostats synced by sync_dune.py (table treasury_reserve).
SELECT round(total_usd) AS treasury_usd,
       round(total_tao, 1) AS total_tao,
       round(sn8_alpha_tao, 1) AS sn8_alpha_tao,
       round(other_alpha_tao, 1) AS other_alpha_tao,
       round(free_tao, 2) AS free_tao,
       round(tao_usd, 2) AS tao_usd,
       ts AS as_of
FROM dune.blockchain_explorators.treasury_reserve
