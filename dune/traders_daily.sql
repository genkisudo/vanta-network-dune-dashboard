-- Total traders per day (entity subaccounts incl. eliminated), from the append-only vanta_daily_history.
-- Rows start 2026-11-24 (first daily-history run); days the validator step was skipped have no value and are left out.
-- A day can have several rows (reruns), so keep only the latest sync of each day, like history.sql.
SELECT day, total_traders
FROM (
  SELECT date(synced_at) AS day, total_traders,
         row_number() OVER (PARTITION BY date(synced_at) ORDER BY synced_at DESC) AS rn
  FROM dune.blockchain_explorators.vanta_daily_history
  WHERE total_traders IS NOT NULL
)
WHERE rn = 1
ORDER BY day
