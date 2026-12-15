"""Dune upload table schemas and descriptions shared by sync_dune.py and dbt/scripts/upload_marts.py."""

T, D, V, I, B = "timestamp", "double", "varchar", "bigint", "integer"


def col(n, t, nullable=True):
    return {"name": n, "type": t, "nullable": nullable}


POOL_SCHEMA = [col("ts", T, False), col("block_number", I, False)] + [col(c, D) for c in (
    "alpha_price_tao", "market_cap_tao", "liquidity_tao", "tao_in_pool", "alpha_in_pool", "alpha_staked",
    "total_alpha", "root_prop")]
SNAP_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("netuid", B), col("name", V)] + [col(c, D) for c in (
    "alpha_price_tao", "market_cap_tao", "liquidity_tao", "tao_in_pool", "alpha_in_pool", "alpha_staked", "total_alpha",
    "root_prop", "tao_volume_24h", "tao_buy_volume_24h", "tao_sell_volume_24h", "alpha_volume_24h")] + [
    col(c, I) for c in ("buys_24h", "sells_24h", "buyers_24h", "sellers_24h")] + [col(c, D) for c in (
    "high_24h_tao", "low_24h_tao", "price_chg_1h_pct", "price_chg_1d_pct", "price_chg_1w_pct", "price_chg_1m_pct")] + [
    col("synced_at", T)]
BURN_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("extrinsic_id", V), col("hotkey", V, False),
               col("coldkey", V, False), col("alpha_burned", D, False), col("tao_value", D)]
PAYOUT_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("extrinsic_id", V), col("recipient", V, False),
                 col("hotkey", V), col("alpha", D, False), col("tao_value", D), col("usd_value", D), col("alpha_price_tao", D)]
VPAYOUT_SCHEMA = [col("ts", T, False), col("amount_usd", D, False), col("network", V), col("asset", V),
                  col("tx_hash", V, False), col("explorer_url", V), col("subaccount_id", V), col("subaccount_url", V)]
TOTALS_SCHEMA = [col("paid_to_date_usd", D, False), col("rewards", I), col("verifiable_rewards", I), col("crypto_rewards", I),
                 col("bank_rewards", I), col("traders_paid", I), col("paying_since", T), col("generated_at", T),
                 col("synced_at", T, False)]
HISTORY_SCHEMA = [col("synced_at", T, False)] + [col(c, D) for c in (
    "alpha_price_tao", "market_cap_tao", "tao_usd", "reserve_alpha", "reserve_sn8_usd", "treasury_tao", "treasury_usd")] + [
    col("onchain_payouts", I), col("onchain_paid_usd", D), col("paid_all_rails_usd", D), col("payouts_all_rails", I),
    col("total_traders", I), col("volume_30d_usd", D), col("funded_traders", I),
    col("conviction_alpha", D), col("locked_usd", D)]
HISTORY_DESC = ("Vanta daily history, append-only: one row per daily sync (SN8 price, reserve, treasury, conviction lock, "
                "payouts, traders, funded traders, volume). conviction_alpha and locked_usd are NULL when the lock was skipped "
                "and on rows from before 2026-12-07. Several rows on one day are possible: read the latest per day. "
                "Rebuild: sync_dune.py --rebuild-history DIR.")
NETWORK_SCHEMA = [col("total_traders", I, False), col("funded_traders", I, False), col("volume_30d_usd", D, False), col("volume_window_start", T),
                  col("volume_window_end", T), col("data_lag_hours", D), col("synced_at", T, False)]
BUYBACK_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("extrinsic_id", V), col("direction", V, False),
                  col("counterparty", V), col("hotkey", V), col("alpha", D, False), col("tao_value", D), col("usd_value", D),
                  col("alpha_price_tao", D)]
RESERVE_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("wallet", V)] + [col(c, D) for c in (
    "alpha_balance", "alpha_value_tao", "alpha_price_tao", "free_tao", "total_tao", "tao_usd", "total_usd")] + [col("synced_at", T)]
TREASURY_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("wallet", V)] + [col(c, D) for c in (
    "free_tao", "sn8_alpha_tao", "other_alpha_tao", "total_tao", "tao_usd", "total_usd")] + [col("synced_at", T)]
CONVICTION_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("coldkey", V, False), col("hotkey", V),
                     col("alpha_locked", D, False), col("tao_locked", D), col("conviction", D),
                     col("perpetual", B), col("is_owner_hotkey", B), col("is_owner_coldkey", B),
                     col("tao_usd", D), col("locked_usd", D), col("synced_at", T)]
CONVICTION_HISTORY_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("coldkey", V, False), col("hotkey", V),
                             col("alpha_locked", D, False), col("tao_locked", D), col("conviction", D),
                             col("perpetual", B), col("is_owner_hotkey", B), col("is_owner_coldkey", B)]
HL_VAULT_SCHEMA = [col("vault_address", V, False), col("name", V), col("leader", V)] + [col(c, D) for c in (
    "account_value_usd", "pnl_all_time_usd", "pnl_30d_usd", "pnl_7d_usd", "pnl_24h_usd", "volume_all_time_usd",
    "leader_commission", "leader_fraction", "apr")] + [col("is_closed", B), col("as_of", T), col("synced_at", T)]
EVAL_DAILY_SCHEMA = [col("day", T, False), col("usd", D, False), col("card_usd", D), col("crypto_usd", D), col("sales", I)]
EVAL_SIZE_SCHEMA = [col("size_usd", D), col("sales", I), col("usd", D)]
EVAL_TOTALS_SCHEMA = [col("net_usd", D, False), col("card_net_usd", D), col("crypto_usd", D), col("sales", I),
                      col("last_30d_usd", D), col("since", T), col("as_of", T), col("synced_at", T, False)]
SN8_VERIFY_SCHEMA = [col("ts", T, False), col("amount_usd", D, False), col("subaccount_id", V), col("tx_hash", V, False),
                     col("tx_ts", T), col("block_number", I), col("extrinsic_id", V), col("signer", V), col("recipient", V),
                     col("alpha", D), col("reserve_funded_alpha", D), col("funding_extrinsic_id", V), col("funding_ts", T),
                     col("status", V, False)]


def build_tables(*, payouts_csv_url, payouts_since, verify_url, reserve, buyback, treasury, hl_vault, transparency_url):
    """Build the TABLES mapping (name -> (description, schema)) for every fully-replaced Dune table."""
    eval_src = f"Self-reported by Vanta, from {transparency_url}"
    return {
        "taostats_sn8_snapshot": ("SN8 Vanta latest pool + 24h market (Taostats). TAO units.", SNAP_SCHEMA),
        "taostats_sn8_pool_history": ("SN8 Vanta daily alpha pool snapshots (Taostats). TAO/alpha units.", POOL_SCHEMA),
        "taostats_sn8_alpha_burns": ("SN8 Vanta burn_alpha calls (Taostats /v1/subnets/burns). alpha units.", BURN_SCHEMA),
        "vanta_payouts": (f"Vanta Trading on-chain trader payouts in USD (USDC on Base + SN8 on Bittensor) from {payouts_csv_url}, rows on or after {payouts_since} (first on-chain row 2026-06-30). Subaccounts in EXCLUDED_PAYOUT_SUBACCOUNTS are omitted.", VPAYOUT_SCHEMA),
        "vanta_payout_totals": (f"Vanta Trading official lifetime payout totals, all rails: on-chain crypto + bank (Stripe, not chain-verifiable), from {verify_url}.", TOTALS_SCHEMA),
        "vanta_reserve_outflows": (f"SN8 alpha transfers out of Vanta Trading reserve {reserve} since {payouts_since}, internal wallets excluded (Taostats stake-events). Treasury movements, not trader payouts.", PAYOUT_SCHEMA),
        "vanta_buyback_events": (f"SN8 stake events of the Vanta buyback wallet {buyback} (Taostats stake-events): buys, transfers in/out. usd_value at settlement.", BUYBACK_SCHEMA),
        "vanta_reserve_snapshot": ("Current Vanta Trading reserve balance: SN8 alpha, free TAO, USD (Taostats).", RESERVE_SCHEMA),
        "treasury_reserve": (f"Total balance of Vanta wallet {treasury} in TAO and USD (Taostats): free TAO + alpha on all subnets.", TREASURY_SCHEMA),
        "vanta_conviction_snapshot": (f"SN8 conviction lock of the subnet owner wallet {treasury} (Taostats /v1/subnets/conviction): alpha that cannot be unstaked, its TAO and USD value, and the conviction score. The lock is already inside the treasury balance. One lock per coldkey; this row is Vanta's.", CONVICTION_SCHEMA),
        "vanta_conviction_history": (f"Daily SN8 conviction lock history of the subnet owner wallet {treasury} (Taostats /v1/subnets/conviction/history): alpha locked, TAO value, conviction score and perpetual flag over time.", CONVICTION_HISTORY_SCHEMA),
        "vanta_network_snapshot": ("Vanta network totals from the validator API: total trader accounts (entity subaccounts incl. eliminated), funded traders (ever funded, incl. eliminated) and 30-day trading volume in USD (tier-0 data, 24h lag).", NETWORK_SCHEMA),
        "hl_vault_snapshot": (f"Vanta Net Exposure Vault {hl_vault} on Hyperliquid (vaultDetails): account value, PnL (all time/30d/7d/24h, USD), leader commission (share of depositor profits). Depositor count is not stored.", HL_VAULT_SCHEMA),
        "vanta_sn8_payout_verification": (f"Vanta SN8 (Bittensor) ledger payouts checked on-chain (Taostats): each ledger tx (2nd hop: per-trader coldkey -> trader) matched to the transfer from the miner wallet {reserve} that funded it (1st hop). status: verified, funded_elsewhere, signed_by_reserve, to_vanta_wallet, tx_not_found. See docs/sn8_payouts_trace.md.", SN8_VERIFY_SCHEMA),
        "vanta_eval_sales_daily": (f"Vanta evaluation sales per day (USD, card + crypto, count). {eval_src}.", EVAL_DAILY_SCHEMA),
        "vanta_eval_sales_by_size": (f"Vanta evaluation sales by account size, lifetime (size_usd NULL = no size given by Vanta). {eval_src}.", EVAL_SIZE_SCHEMA),
        "vanta_eval_sales_totals": (f"Vanta evaluation sales lifetime totals (net USD). {eval_src}.", EVAL_TOTALS_SCHEMA),
    }
