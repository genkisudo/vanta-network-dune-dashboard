-- SN8 token locks + burns headline KPIs (alpha, rolling 30-day increase, % of 21M max supply).
-- Locked = Vanta owner wallet (5F6tnxzA…jw8y) perpetual conviction lock (vanta_conviction_snapshot / history).
-- Burned = all SN8 burn_alpha calls (taostats_sn8_alpha_burns; 100% from Vanta's burn coldkey 5EjfvkK5…7jc5).
-- Feeds the 3 hero tiles (Total Locked + Burned, 30-Day Increase, % of 21M Max Supply) and the summary table.
WITH cur_lock AS (
    SELECT ts, alpha_locked, locked_usd, tao_usd
    FROM dune.blockchain_explorators.vanta_conviction_snapshot
),
snap AS (
    SELECT alpha_price_tao, total_alpha
    FROM dune.blockchain_explorators.taostats_sn8_snapshot
),
burns AS (
    SELECT sum(b.alpha_burned) AS total_burned,
           sum(CASE WHEN b.ts <= c.ts - interval '30' day THEN b.alpha_burned ELSE 0 END) AS burned_30d_ago,
           sum(CASE WHEN b.ts > c.ts - interval '30' day THEN b.alpha_burned ELSE 0 END) AS burned_30d,
           max(b.ts) AS last_burn_ts
    FROM dune.blockchain_explorators.taostats_sn8_alpha_burns b
    CROSS JOIN cur_lock c
),
prev_lock AS (
    SELECT coalesce(max_by(h.alpha_locked, h.block_number), 0.0) AS alpha_locked_30d_ago
    FROM cur_lock c
    LEFT JOIN dune.blockchain_explorators.vanta_conviction_history h
           ON h.ts <= c.ts - interval '30' day
)
SELECT round(c.alpha_locked + b.total_burned) AS locked_and_burned_alpha,
       round((c.alpha_locked - p.alpha_locked_30d_ago) + b.burned_30d) AS increase_30d_alpha,
       round(100.0 * ((c.alpha_locked - p.alpha_locked_30d_ago) + b.burned_30d)
             / nullif(p.alpha_locked_30d_ago + b.burned_30d_ago, 0), 2) AS increase_30d_pct,
       round(100.0 * (c.alpha_locked + b.total_burned) / 21000000.0, 2) AS pct_of_max_supply,
       round(100.0 * (c.alpha_locked + b.total_burned) / nullif(s.total_alpha, 0), 2) AS pct_of_total_alpha,
       round(c.alpha_locked) AS alpha_locked,
       round(b.total_burned) AS alpha_burned,
       round(c.alpha_locked - p.alpha_locked_30d_ago) AS locked_30d_delta,
       round(b.burned_30d) AS burned_30d,
       round(c.locked_usd + b.total_burned * s.alpha_price_tao * c.tao_usd) AS locked_and_burned_usd,
       round(((c.alpha_locked - p.alpha_locked_30d_ago) + b.burned_30d) * s.alpha_price_tao * c.tao_usd) AS increase_30d_usd,
       c.ts AS as_of
FROM cur_lock c
CROSS JOIN snap s
CROSS JOIN burns b
CROSS JOIN prev_lock p
