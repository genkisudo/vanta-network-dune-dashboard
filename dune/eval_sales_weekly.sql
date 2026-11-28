-- Weekly evaluation sales (USD), as self-reported by Vanta on its transparency page (/api/transparency),
-- synced daily by sync_dune.py into vanta_eval_sales_daily. Gold/mart for the "Evaluation sales per week" bar chart:
-- stacked columns = card + crypto, line = cumulative (right axis). The current week is partial.
SELECT date_trunc('week', day) AS week,
       round(sum(card_usd)) AS card_usd,
       round(sum(crypto_usd)) AS crypto_usd,
       round(sum(usd)) AS sales_usd,
       sum(sales) AS sales,
       round(sum(sum(usd)) OVER (ORDER BY date_trunc('week', day))) AS cumulative_usd
FROM dune.blockchain_explorators.vanta_eval_sales_daily
GROUP BY 1
ORDER BY 1
