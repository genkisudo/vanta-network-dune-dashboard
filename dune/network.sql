-- Vanta network totals from the Vanta validator REST API (validator.mainnet.vantatrading.io), synced daily by sync_dune.py.
-- total_traders: entity trader subaccounts incl. eliminated (/collateral/), same definition as "Traders Over Time"
--   on vantanetwork.io/metrics.
-- funded_traders: subaccounts that ever held a funded account (passed an evaluation, bought Instant Funded or were
--   promoted to Pro), eliminated included (/collateral/ + /eliminations). Definition: docs/metrics.md.
-- volume_30d_usd: sum of |order USD notional| over the 30 days ending at volume_window_end (/miner-positions?tier=0).
--   This key's data lags ~24 h, so the window ends ~1 day before the sync. Vanta's own figure uses fresher data.
SELECT total_traders, funded_traders, round(volume_30d_usd / 1e9, 2) AS volume_30d_usd_bn, round(volume_30d_usd) AS volume_30d_usd,
       volume_window_start, volume_window_end, data_lag_hours, synced_at
FROM dune.blockchain_explorators.vanta_network_snapshot
