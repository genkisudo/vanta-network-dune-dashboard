-- SN8 token locks + burns headline KPIs (alpha, rolling 30-day increase, % of 21M max supply).
-- Locked = Vanta owner wallet (5F6tnxzA…jw8y) perpetual conviction lock (vanta_conviction_snapshot / history).
-- Burned = all SN8 burn_alpha calls (taostats_sn8_alpha_burns; 100% from Vanta's burn coldkey 5EjfvkK5…7jc5).
-- Feeds the 3 hero tiles (Total Locked + Burned, 30-Day Increase, % of 21M Max Supply) and the summary table.
-- Uses scalar subqueries (like dune/kpis.sql) so an empty optional table yields NULL columns instead of 0 rows.
WITH cur_lock AS (
    SELECT ts, alpha_locked, locked_usd, tao_usd
    FROM dune.blockchain_explorators.vanta_conviction_snapshot
),
snap AS (
    SELECT ts, alpha_price_tao, total_alpha
    FROM dune.blockchain_explorators.taostats_sn8_snapshot
),
anchor AS (
    SELECT coalesce(
        (SELECT ts FROM cur_lock),
        (SELECT ts FROM snap),
        (SELECT max(ts) FROM dune.blockchain_explorators.taostats_sn8_alpha_burns)
    ) AS as_of
),
burns AS (
    SELECT coalesce(sum(b.alpha_burned), 0.0) AS total_burned,
           coalesce(sum(CASE WHEN b.ts <= a.as_of - interval '30' day THEN b.alpha_burned ELSE 0 END), 0.0) AS burned_30d_ago,
           coalesce(sum(CASE WHEN b.ts > a.as_of - interval '30' day THEN b.alpha_burned ELSE 0 END), 0.0) AS burned_30d
    FROM anchor a
    LEFT JOIN dune.blockchain_explorators.taostats_sn8_alpha_burns b ON true
),
prev_lock AS (
    SELECT coalesce(max_by(h.alpha_locked, h.block_number), 0.0) AS alpha_locked_30d_ago
    FROM anchor a
    LEFT JOIN dune.blockchain_explorators.vanta_conviction_history h
           ON h.ts <= a.as_of - interval '30' day
),
vals AS (
    SELECT (SELECT alpha_locked FROM cur_lock) AS alpha_locked,
           (SELECT locked_usd FROM cur_lock) AS locked_usd,
           (SELECT tao_usd FROM cur_lock) AS tao_usd,
           (SELECT alpha_price_tao FROM snap) AS alpha_price_tao,
           (SELECT total_alpha FROM snap) AS total_alpha,
           (SELECT total_burned FROM burns) AS total_burned,
           (SELECT burned_30d_ago FROM burns) AS burned_30d_ago,
           (SELECT burned_30d FROM burns) AS burned_30d,
           (SELECT alpha_locked_30d_ago FROM prev_lock) AS alpha_locked_30d_ago,
           (SELECT as_of FROM anchor) AS as_of
)
SELECT round(alpha_locked + total_burned) AS locked_and_burned_alpha,
       round((alpha_locked - alpha_locked_30d_ago) + burned_30d) AS increase_30d_alpha,
       round(100.0 * ((alpha_locked - alpha_locked_30d_ago) + burned_30d)
             / nullif(alpha_locked_30d_ago + burned_30d_ago, 0), 2) AS increase_30d_pct,
       round(100.0 * (alpha_locked + total_burned) / 21000000.0, 2) AS pct_of_max_supply,
       round(100.0 * (alpha_locked + total_burned) / nullif(total_alpha, 0), 2) AS pct_of_total_alpha,
       round(alpha_locked) AS alpha_locked,
       round(total_burned) AS alpha_burned,
       round(alpha_locked - alpha_locked_30d_ago) AS locked_30d_delta,
       round(burned_30d) AS burned_30d,
       round(locked_usd + total_burned * alpha_price_tao * tao_usd) AS locked_and_burned_usd,
       round(((alpha_locked - alpha_locked_30d_ago) + burned_30d) * alpha_price_tao * tao_usd) AS increase_30d_usd,
       as_of
FROM vals
