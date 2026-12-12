-- Vanta daily history: one row per day from the append-only table vanta_daily_history (filled by the daily sync).
-- A day can have several rows (manual reruns, retries), so keep the latest sync of each day and preserve the
-- latest non-null value for optional fields (validator, conviction lock) if a later same-day rerun skipped them.
-- Not on the dashboard yet: add it to QUERIES in publish.py once a few days of rows exist.
SELECT date(synced_at) AS day,
       round(max_by(reserve_sn8_usd, synced_at)) AS reserve_sn8_usd,
       round(max_by(reserve_alpha, synced_at), 1) AS reserve_alpha,
       round(max_by(treasury_usd, synced_at)) AS treasury_usd,
       round(max_by(treasury_tao, synced_at), 1) AS treasury_tao,
       round(max_by(paid_all_rails_usd, synced_at)) AS paid_all_rails_usd,
       round(max_by(onchain_paid_usd, synced_at)) AS onchain_paid_usd,
       max_by(total_traders, CASE WHEN total_traders IS NOT NULL THEN synced_at END) AS total_traders,
       max_by(funded_traders, CASE WHEN funded_traders IS NOT NULL THEN synced_at END) AS funded_traders,  -- NULL before 2026-11-25
       round(max_by(conviction_alpha, CASE WHEN conviction_alpha IS NOT NULL THEN synced_at END)) AS conviction_alpha,  -- NULL before 2026-12-07, and when that day's lock was skipped
       round(max_by(locked_usd, CASE WHEN locked_usd IS NOT NULL THEN synced_at END)) AS locked_usd,
       round(max_by(volume_30d_usd, CASE WHEN volume_30d_usd IS NOT NULL THEN synced_at END) / 1e9, 2) AS volume_30d_usd_bn,
       max_by(alpha_price_tao, synced_at) AS alpha_price_tao,
       round(max_by(tao_usd, synced_at), 2) AS tao_usd
FROM dune.blockchain_explorators.vanta_daily_history
GROUP BY 1
ORDER BY day
