-- Hyperliquid vault: Vanta Net Exposure Vault 0x5580ac4f…57b1, 1-row snapshot from Hyperliquid's public
-- info API (vaultDetails) synced by sync_dune.py (table hl_vault_snapshot).
-- leader_commission = share of depositor profits the vault leader takes (0.1 = 10%).
-- The depositor count is not shown.
SELECT round(account_value_usd) AS vault_value_usd,
       round(pnl_all_time_usd, 2) AS pnl_all_time_usd,
       round(pnl_30d_usd, 2) AS pnl_30d_usd,
       round(pnl_24h_usd, 2) AS pnl_24h_usd,
       round(leader_commission * 100, 1) AS leader_commission_pct,
       round(volume_all_time_usd) AS volume_all_time_usd,
       as_of
FROM dune.blockchain_explorators.hl_vault_snapshot
