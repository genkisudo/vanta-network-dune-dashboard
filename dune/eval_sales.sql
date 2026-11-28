-- Evaluation sales lifetime totals, as self-reported by Vanta (/api/transparency), 1 row from vanta_eval_sales_totals.
-- net_usd feeds the "Evaluation sales" counter tile (Vanta's "Sales of evaluations").
SELECT round(net_usd) AS net_usd,
       sales,
       round(card_net_usd) AS card_net_usd,
       round(crypto_usd) AS crypto_usd,
       round(last_30d_usd) AS last_30d_usd,
       round(net_usd / nullif(sales, 0)) AS avg_sale_usd,
       since,
       as_of
FROM dune.blockchain_explorators.vanta_eval_sales_totals
