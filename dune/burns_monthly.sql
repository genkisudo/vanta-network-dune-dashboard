-- Monthly SN8 alpha burns (burn_alpha calls, taostats_sn8_alpha_burns) with running cumulative total.
-- Feeds the "SN8 alpha burned per month" chart: columns = monthly α burned, line = cumulative α (right axis).
-- The current month is partial.
SELECT date_trunc('month', ts) AS month,
       round(sum(alpha_burned)) AS burned_alpha,
       count(*) AS burns,
       round(sum(sum(alpha_burned)) OVER (ORDER BY date_trunc('month', ts))) AS cumulative_burned_alpha
FROM dune.blockchain_explorators.taostats_sn8_alpha_burns
GROUP BY 1
ORDER BY 1
