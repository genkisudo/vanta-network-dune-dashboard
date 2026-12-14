-- Monthly cumulative SN8 alpha locked (owner wallet conviction lock) + burned (all burn_alpha calls).
-- Stacked area chart: locked alpha + cumulative burned alpha over time. The current month is partial.
WITH months AS (
    SELECT DISTINCT date_trunc('month', ts) AS month
    FROM (
        SELECT ts FROM dune.blockchain_explorators.taostats_sn8_alpha_burns
        UNION ALL
        SELECT ts FROM dune.blockchain_explorators.vanta_conviction_history
        UNION ALL
        SELECT ts FROM dune.blockchain_explorators.vanta_conviction_snapshot
    )
),
burns_m AS (
    SELECT date_trunc('month', ts) AS month,
           sum(alpha_burned) AS burned_alpha
    FROM dune.blockchain_explorators.taostats_sn8_alpha_burns
    GROUP BY 1
),
lock_points AS (
    SELECT ts, block_number, alpha_locked FROM dune.blockchain_explorators.vanta_conviction_history
    UNION ALL
    SELECT ts, block_number, alpha_locked FROM dune.blockchain_explorators.vanta_conviction_snapshot
),
locks_m AS (
    SELECT date_trunc('month', ts) AS month,
           max_by(alpha_locked, block_number) AS alpha_locked
    FROM lock_points
    GROUP BY 1
),
joined AS (
    SELECT m.month,
           coalesce(b.burned_alpha, 0.0) AS burned_alpha,
           l.alpha_locked AS month_lock
    FROM months m
    LEFT JOIN burns_m b ON b.month = m.month
    LEFT JOIN locks_m l ON l.month = m.month
),
filled AS (
    SELECT month,
           coalesce(last_value(month_lock) IGNORE NULLS OVER (ORDER BY month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 0.0) AS locked_alpha,
           sum(burned_alpha) OVER (ORDER BY month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_burned_alpha
    FROM joined
)
SELECT month,
       round(locked_alpha) AS locked_alpha,
       round(cumulative_burned_alpha) AS cumulative_burned_alpha,
       round(locked_alpha + cumulative_burned_alpha) AS total_locked_and_burned_alpha
FROM filled
ORDER BY month
