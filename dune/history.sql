-- Vanta daily history: one row per day from the append-only table vanta_daily_history (filled by the daily sync).
-- A day can have several rows (manual reruns, retries), so keep only the latest sync of each day.
-- Not on the dashboard yet: add it to QUERIES in publish.py once a few days of rows exist.
SELECT date(synced_at) AS day,
       round(reserve_sn8_usd) AS reserve_sn8_usd,
       round(reserve_alpha, 1) AS reserve_alpha,
       round(treasury_usd) AS treasury_usd,
       round(treasury_tao, 1) AS treasury_tao,
       round(paid_all_rails_usd) AS paid_all_rails_usd,
       round(onchain_paid_usd) AS onchain_paid_usd,
       total_traders,
       funded_traders,  -- NULL before 2026-11-25
       round(conviction_alpha) AS conviction_alpha,  -- NULL before 2026-12-07, and when that day's lock was skipped
       round(locked_usd) AS locked_usd,
       round(volume_30d_usd / 1e9, 2) AS volume_30d_usd_bn,
       alpha_price_tao,
       round(tao_usd, 2) AS tao_usd
FROM (
  SELECT *, row_number() OVER (PARTITION BY date(synced_at) ORDER BY synced_at DESC) AS rn
  FROM dune.blockchain_explorators.vanta_daily_history
)
WHERE rn = 1
ORDER BY day
