# Metric definitions

This file is the single source of truth for what each dashboard metric means. Other files (`README.md`, `AGENTS.md`,
`dune/*.sql` comments, the tile labels in `dune/publish.py`, and the dbt gold models' `description:`) should match it
and link here. When a definition changes, update this file first.

Status: **live** = on the Dune dashboard; **planned** = agreed, not built yet.

## SN8 Token Locks & Burns

| Metric | Definition | Source → table | Status |
|---|---|---|---|
| SN8 Locked + Burned | Vanta owner-wallet (`5F6tnxzA…jw8y`) perpetual conviction lock (`alpha_locked`) plus cumulative SN8 `burn_alpha` calls (100% from Vanta's burn coldkey `5EjfvkK5…7jc5`). Other coldkeys' locks are excluded. Hero tile shows USD at current SN8/USD price; table and charts show α | `vanta_conviction_snapshot` + `taostats_sn8_alpha_burns` → `dune/locks_burns.sql` | live |
| 30-Day Increase | Rolling 30-day change in Locked + Burned α: `(current_locked − locked_30d_ago) + burned_in_last_30d`, anchored to `vanta_conviction_snapshot.ts`. Hero tile shows that α increase valued at the current SN8/USD price (so it reflects token accumulation, not price swings) | `vanta_conviction_snapshot`, `vanta_conviction_history`, `taostats_sn8_alpha_burns` → `dune/locks_burns.sql` | live |
| % of 21M Max Supply | `(Locked + Burned α) ÷ 21,000,000 × 100`. Max supply is 21M SN8 α; next halving is approximately December 2029 | `dune/locks_burns.sql` | live |
| SN8 Locked + Burned over time (chart) | Monthly stacked area chart of end-of-month owner conviction lock + cumulative SN8 α burned since Jan 2026 | `vanta_conviction_history`, `vanta_conviction_snapshot`, `taostats_sn8_alpha_burns` → `dune/locks_burns_monthly.sql` | live |
| SN8 Alpha Burned per month (chart) | Monthly SN8 `burn_alpha` total (columns) + cumulative burned α (line, right axis). The current month is partial | `taostats_sn8_alpha_burns` → `dune/burns_monthly.sql` | live |

## Payouts

| Metric | Definition | Source → table | Status |
|---|---|---|---|
| Total Payouts (incl. bank withdrawals) | Vanta's official lifetime total paid to traders over every rail (on-chain + bank/Stripe), since 2026-04-07. Bank payouts can't be verified on-chain | `verify.json` `counters.paid_to_date_usd` → `vanta_payout_totals` | live |
| Onchain Payouts (bank withdrawals excluded) | Sum in USD of Vanta's ledger payouts with `status=onchain` and a `tx_hash` (USDC on Base, SN8 α on Bittensor). `PAYOUTS_SINCE` (2026-06-01) is only a lower bound: the ledger's first row is 2026-06-23 and the first on-chain payout is 2026-06-30. Rows are deduplicated on (tx_hash, subaccount_id, amount_usd, ts). Subaccounts in `EXCLUDED_PAYOUT_SUBACCOUNTS` (`sync_dune.py`; currently 2753) are omitted: those SN8 rows were forwarded to Vanta's buyback wallet (~$3,861). See `docs/sn8_payouts_trace.md` | `verify/payouts.csv` → `vanta_payouts` | live |
| Payouts | Number of on-chain ledger payouts (same scope as above, exclusion list included) | `vanta_payouts` | live |
| Payouts per week | Weekly sum of the same on-chain payouts, plus a cumulative line. The current week is partial | `vanta_payouts` → `dune/payouts_weekly.sql` | live |
| Subaccounts paid | Distinct `subaccount_id`s with at least one on-chain payout in the scope above. A count of subaccounts, not of traders | `vanta_payouts` | live |
| Average / median / largest payout | Mean, exact median (sorted array, not `approx_percentile`) and maximum of on-chain payout amounts in USD | `vanta_payouts` | live |
| Last 30 days | Sum of on-chain payouts with `ts` in the 30 days before the query runs | `vanta_payouts` | live |
| Top 10 / last 10 payouts | The 10 largest and the 10 most recent on-chain payouts | `vanta_payouts` | live |
| Payouts in USDC on Base | Base USDC ledger payouts whose tx sent the same USDC amount (±$10, for rounding/fees; both sides summed per tx_hash) from payout wallet `0xdfbe…1ab3`. Tile = verified USD; table adds count and %. SN8 payouts on Bittensor aren't checked (not indexed by Dune). 329/329, $954,219 on 2026-11-28 | `vanta_payouts` + Dune `tokens.transfers` (Base) in `verify_payouts.sql` | live |

## Evaluation sales (Vanta transparency page, self-reported)

| Metric | Definition | Source → table | Status |
|---|---|---|---|
| Evaluation sales (tile) | Vanta's "Sales of evaluations": net USD of trader evaluations sold since 2026-02-25, card (net) + crypto. Self-reported by Vanta, not verifiable on-chain. "Net" is Vanta's word; presumably net of refunds (unconfirmed) | `/api/transparency` `sales.netUsd` → `vanta_eval_sales_totals.net_usd` | live |
| Evaluations sold | Count of evaluation sales since 2026-02-25 | `sales.count` → `vanta_eval_sales_totals.sales` | live |
| Evaluation sales per week (chart) | Σ daily `usd` per ISO week (Monday start, UTC dates as Vanta gives them), split card / crypto, plus cumulative. Daily rows sum exactly to `netUsd` (checked 2026-11-28). The current week is partial | `sales.daily` → `vanta_eval_sales_daily` → `dune/eval_sales_weekly.sql` | live |

Naming: these are **evaluation sales**, not total revenue. Vanta also earns SN8 emissions and the HL vault leader commission, and may have other income. Don't label any tile "revenue" unless those are added. Crypto sales are paid in USDC on Base to per-order deposit addresses, then swept to the collection wallet `0xEd1e…f509` (AGENTS.md, Wallets). That wallet moves far more than Vanta's crypto sales, so its inflows are **not** a measure of eval sales.

## Reserve, treasury and buyback

| Metric | Definition | Source → table | Status |
|---|---|---|---|
| On-chain reserve | SN8 part + USDC part. Almost all of the total is the SN8 part: (SN8 α held by reserve wallet `5EBzTWPQ…uYn` × pool price in TAO + free TAO) × TAO/USD. USDC part = native USDC held by Base payout wallet `0xdfbe…1ab3` (inflows − outflows, self-transfers ignored). That USDC balance was about $59 on 2026-12-14. The tile label says the reserve is mostly SN8 alpha | Taostats `/v1/accounts`, `/v1/price` → `vanta_reserve_snapshot`; Dune `tokens.transfers` (Base) in `kpis.sql` | live |
| Treasury reserve | Total balance of Vanta wallet `5F6tnxzA…jw8y`: free TAO + alpha on every subnet valued in TAO, × TAO/USD. Separate from the on-chain reserve | Taostats `/v1/accounts`, `/v1/price` → `treasury_reserve` | live |
| Locked in conviction | SN8 alpha the owner wallet `5F6tnxzA…jw8y` has locked to its own hotkey. One lock per coldkey; other wallets' locks are excluded. The lock is already inside the treasury. Perpetual owner-hotkey lock: the alpha cannot be unstaked, and the conviction score equals the locked alpha. USD = locked TAO (`amount_tao` ÷ 1e9) × TAO/USD at sync time. 990,000 α on 2026-12-06. A failed fetch, a missing lock, zero locked alpha, or a move over ±60% leaves the last good row and does not stop the sync. The accepted lock is also one value per day on `vanta_daily_history` (`conviction_alpha`, `locked_usd`; NULL before 2026-12-07 and when that day's lock was skipped) | Taostats `/v1/subnets/conviction` → `vanta_conviction_snapshot` | live |
| Lifetime assets received (buyback) | Σ USD value, at settlement, of SN8 α that came into buyback wallet `5CXSLbyK…NmKfK` (`buy` = bought with TAO, plus `transfer_in`) | Taostats `/v1/subnets/stake-events` → `vanta_buyback_events` | live |
| Alpha deployed (USD) | Σ USD value, at settlement, of SN8 α sent out of the buyback wallet (`transfer_out`) | `vanta_buyback_events` | live |
| Reserve outflows | SN8 α transfers out of the reserve wallet since 2026-06-01, internal wallets excluded. Treasury movements, **not** trader payouts | Taostats stake-events → `vanta_reserve_outflows` | table only |

## Network (Vanta validator API)

| Metric | Definition | Source → table | Status |
|---|---|---|---|
| Total traders | Trader subaccounts (hotkeys containing `_`) with a collateral record, eliminated included. Same definition as "Traders Over Time" on vantanetwork.io/metrics | `/collateral/` → `vanta_network_snapshot` | live |
| 30-day notional volume | USD notional turnover: Σ \|order value\| of every order (opening and closing) in the 30 days ending at the newest order. Not profit or capital. Tier-0 key: data lags ~24 h | `/miner-positions?tier=0` → `vanta_network_snapshot` | live |
| **Funded traders** | Trader subaccounts that have **ever** held a funded account, by passing an evaluation or buying Instant Funded; eliminated ones included. Computed as subaccounts now in a funded validator bucket (`SUBACCOUNT_FUNDED`, `PRO_CHALLENGE_TRANSITION`, `PRO_CHALLENGE_FROM_STANDARD`, `PRO_FUNDED`), plus eliminated subaccounts whose `bucket_at_elimination` is one of those, counting each hotkey once (`FUNDED_BUCKETS`, `funded_traders()` in `sync_dune.py`). 766 on 2026-11-24 (181 funded now + 587 eliminated while funded, 2 in both). Higher than Payout Junction's "passed" count (527), which leaves out Instant Funded accounts. An empty `/eliminations` response skips the table (it would undercount to ~180) | `/collateral/` + `/eliminations` → `vanta_network_snapshot.funded_traders`; one value per day in `vanta_daily_history.funded_traders` (from 2026-11-25) | live |

Notes:
- **The `PRO_*` buckets** are internal names in Vanta's validator code (`vali_objects/enums/miner_bucket_enum.py`) for a
  larger-account track, not a product name traders see. A funded account can move onto it
  (`SUBACCOUNT_FUNDED` → `PRO_CHALLENGE_TRANSITION` → `PRO_CHALLENGE_FROM_STANDARD` → `PRO_FUNDED`), and Instant Funded
  accounts can be created straight into `PRO_CHALLENGE_FROM_STANDARD`. Either way the trader was funded, so these
  buckets count. `PRO_CHALLENGE_DIRECT` comes from `SUBACCOUNT_CHALLENGE` (not funded yet), so it doesn't count.
  On 2026-11-24 only `PRO_CHALLENGE_FROM_STANDARD` (27 now, 60 eliminated) and `PRO_CHALLENGE_TRANSITION`
  (1 eliminated) were in use.
- We can't split passed evaluations from Instant Funded purchases: `initial_bucket` isn't available with a tier-0 key.
- Only aggregates from the validator API are published, never per-trader positions or P&L (Vanta's terms).

## Not built yet (on hold)

Pass rate (passed ÷ (passed + failed), all-time and 7/30/90 days), evaluations started/running/finished, how
evaluations end, and pass rate by account size. Target rules and Payout Junction parity notes: `AGENTS.md`,
"Validator data".

Gross tota lrewards paid / number of funded traders = payout per account. 