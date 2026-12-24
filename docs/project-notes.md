# Project Notes, Probes & History

Detailed probe notes, historical run logs, and background context moved out of `AGENTS.md` to keep `AGENTS.md` concise and untruncated.

## Historical Sync & Verification Logs

### Early runs (2026-11-03 – 2026-11-28)
- **2026-11-03:** snapshot 1 row, pool_history 625 rows (2025-02-14 → 2026-11-02), alpha_burns 3,556 rows (2026-01-31 → 2026-11-02), 7 Taostats calls, 89 s.
- **2026-11-21:** first run with payouts/reserve tables, OK in 150 s (12 Taostats calls: 381 payouts, 1 reserve row). Later that day: first run with `vanta_network_snapshot`, OK in 251 s (5,729 traders, \$2.46B 30-day volume, 2026-10-21 → 2026-11-20, lag 24.1 h; verified via `dune query run 9168488`).
- **2026-11-21 (`kpis` cross-check vs Payout Junction):** `dune query run 9168090` (ledger definition): 325 payouts, \$954,656 total, avg \$2,937, median \$624, largest \$100,111, last 30 d \$175,775, 157 subaccounts. Reserve \$207,151 = SN8 28,999.5 α (\$205,809) + \$1,342.10 USDC. Matched `verify.json` exactly. Payout Junction (same on-chain scope) showed 320 / \$949,704 / median \$604 / same top 10, 30 d \$175,288, reserve \$204,654 incl. \$1,342 USDC. The old `vanta_reserve_payouts` table was deleted on 2026-11-21.
- **2026-11-22:** first CI run with validator step (manual dispatch), OK in 525 s (5,740 traders, \$2.42B; full burns backfill, 33 Taostats calls). Buyback tiles checked against Vanta's figures: deployed 38,180.01 α exact match; received \$298,826 vs Vanta's \$298,415 (+0.14%; purchases alone \$293,666); wallet held 0 SN8 α (38,180 out vs 38,096 in, likely staking yield).
- **2026-11-23:** first run with `treasury_reserve`, OK in 304 s (15 Taostats calls): 39,287 TAO ≈ \$7.72M (query 9178327), 5,807 traders, \$2.27B 30d volume.
- **2026-11-24:** first run reading `payouts.csv` + `vanta_payout_totals` (switched from `verify.json` payouts list after a brief 10:08–10:24 UTC outage where the list was missing): 352 on-chain payouts \$998,547; all rails \$1,216,168 (492 payouts, 136 bank, since 2026-04-07); reserve \$178,444; 5,828 traders, \$2.29B 30d volume. Daily append-only history (`vanta_daily_history`) and raw landing to GCS added.
- **2026-11-28:**
  - Evaluation sales (`/api/transparency`) added: \$596,512.74 net from 2,462 sales since 2026-02-25 (daily rows summed exactly; one untagged `sizeUsd: null` bucket had 20 sales / \$15,648). Confirmed `/data/transparency.json` is a stale fallback copy (2026-11-18: \$514,717 / 2,218 sales).
  - Hyperliquid vault (`hl_vault_snapshot`) probed: \$85,260, PnL −\$42, 10% commission.
  - Base USDC proof query (`verify_payouts` 9207337) first run: 329/329 Base payouts, \$954,219 (within \$10 tolerance; 2 txs differed by \$8.88 and \$0.40).
  - `traders_daily.sql` (query 9207145) removed from dashboard layout (file deleted 2026-12-24).
  - Two fetch threads + `state/dune_tables.json` hash skip + `sanity_check()` + "Sync alert" issue + `ci.yml` + Cloud Scheduler primary trigger added.
  - Prefect dropped: Cloud Scheduler + guarded GitHub cron, 429/5xx retry loops, job summary + GitHub alerts, and dbt + `sanity_check()` cover all needs without extra infrastructure.

### Later milestones (2026-12-06 – 2026-12-16)
- **2026-12-06 – 2026-12-08:** `vanta_conviction_snapshot` added (probed 990,000 α perpetual). `DBT_TABLES` first enabled for `treasury_reserve` on 2026-12-07 after 14/14 daily shadow matches (Nov 29–Dec 7). `vanta_daily_history` rebuilt on 2026-12-08 (19 rows) after adding `conviction_alpha` and `locked_usd` columns.
- **2026-12-12:** `vanta_sn8_payout_verification` and `dune/sn8_payouts.sql` (9293122) added (first run: 25/26 verified, \$94,163). `sanity_override` manual dispatch input added after Vanta's `verify.json` `traders_paid` dropped 200 → 199.
- **2026-12-14:**
  - `vanta_conviction_history` added (first run: 146 rows, 2026-07-21 → 2026-12-13, 600k → 990k α) feeding the top hero "SN8 Token Locks & Burns" section.
  - Subaccount 2753 excluded (`EXCLUDED_PAYOUT_SUBACCOUNTS`): its 4 SN8 ledger payouts (\$3,861; 2026-09-28, 10-06, 10-19, 11-09) were funded by `RESERVE` but forwarded by `5EUkfavM…` back to buyback `5CXSLbyK…`. Shown as `to_vanta_wallet` in `vanta_sn8_payout_verification`, omitted from `vanta_payouts` and payout KPIs.
  - `followers` column removed from `hl_vault_snapshot` (do not re-add `followers`, `external_depositor`, or `leader_share`).
- **2026-12-15:** 17/17 gold marts completed, `dbt/scripts/check_schemas.py` added to CI, `DBT_TABLES` expanded to 6 snapshot tables.
- **2026-12-16:** Cloud Scheduler moved `06:17` → `06:45 UTC` so `/api/transparency` (~06:00 UTC refresh) is fresh; `guard` job changed from `>= today UTC` to a 22-hour lookback; `DBT_TABLES` expanded to all 17 tables; dbt tests added for `vanta_eval_sales_by_size` (17/17 marts tested, 147 dbt data tests total).

## Dashboard IDs Reference

Full source of truth is `dune/ids.json` and `dune/dashboard.json`. Key IDs:
- Dashboard: `223302` (`https://dune.com/blockchain_explorators/vanta-trading-payouts-reserve`)
- `locks_burns`: query `9303795` / viz `13363426`, tiles `tile_locked_burned` `13363436`, `tile_locked_burned_30d` `13363437`, `tile_pct_max_supply` `13363439`
- `locks_burns_monthly`: query `9303801` / viz `13363430`; `burns_monthly`: query `9303802` / viz `13363432`
- `kpis`: query `9168090` / viz `13221006`, tiles `tile_total_paid` `13223426`, `tile_total_paid_all` `13235667`, `tile_reserve` `13223427`
- `network`: query `9168488` / viz `13221476`, tiles `tile_traders` `13223428`, `tile_volume` `13224062`
- `top_payouts`: `9168092` / `13221008`; `last_payouts`: `9168094` / `13221011`
- `buyback`: `9171038` / `13224020`, tiles `tile_buyback_received` `13224022`, `tile_buyback_deployed_usd` `13224025`
- `treasury`: `9178327` / `13231042`, tile `tile_treasury` `13231045`
- `eval_sales`: `9207255` / `13261703`, tile `tile_eval_sales` `13261707`; `eval_sales_weekly`: `9207257` / `13261706`
- `verify_payouts`: `9207337` / `13261790`, tile `tile_verified` `13261791`
- `sn8_payouts`: `9293122` / `13352448`, tile `tile_sn8_verified` `13352449`

## Wallet & Flow Investigation Notes

### SN8 two-hop trader payouts (checked 2026-12-12; full trace in `docs/sn8_payouts_trace.md`)
- `RESERVE` (`5EBzTWPQ…`) sends alpha to a per-trader coldkey (`transfer_stake`, vault hotkey `5FeNwZ5o…`), then ~1 h later that coldkey forwards the same amount to the trader. The ledger `tx_hash` is the **2nd hop**.
- 15 of 16 non-`RESERVE` ledger signers were funded by `RESERVE`; the other (`5DtMT4mv…`) was funded by other ledger signers.
- Therefore "sent by `RESERVE` to an outside address" includes both 1st-hop trader payouts and affiliates. Affiliate example from project owner: `0xf3318212…738f` (2026-11-11, 257.1 α from `RESERVE` to `5GEgy8BX…`, signed by `RESERVE`, not in `payouts.csv`).
- Working rule (unconfirmed by Vanta): `RESERVE` → coldkey that later signs a ledger tx = trader payout; `RESERVE` → anything else outside `INTERNAL`/`DISTRIBUTION` = affiliate or unknown.

### Base USDC eval-payment sweep wallet (checked 2026-11-28)
- `0xEd1ef9054A7E3A3F1274F3d5e5445d2fbe8Ef509`: confirmed on-chain from a user example (buyer `0xa6d9…3511` paid 21 USDC to deposit address `0x39ec547b…4232`, tx `0x612ec69a…`, swept ~80 min later via tx `0xc4a69849…`).
- **Do not sum its inflows as Vanta eval sales:** it is an EOA with ~5,548 txs sent and ~\$2.75M each way in 16 days (~9,629 transfers in, median \$13), far exceeding Vanta's total crypto eval sales (~\$209k since 2026-02-25). Likely a shared payment-processor sweep wallet. Not used in any metric.

### Unused `/api/transparency` fields
In the feed but not synced yet: `evaluations.dailyBySize`, `passed` / `failed` / `inProgress` / `instant` / `passRatePct` (17.4% on 2026-11-18) + daily passed/failed series, `lifespan` (median/avg days, days to pass/fail), `activeAccounts` by stage (`evaluation`/`funded`/`grow`/`pro` + daily history), `traders` (signups, paid, new paid, daily), `funnel` (signups → paid → passed), `simulatedFunded`.

## Planned / On-Hold Work

### Validator pass-rate & evaluation tables (on hold since 2026-11-24)
Source: `https://validator.mainnet.vantatrading.io` (`Authorization: Bearer <key>`, tier 0 = 24 h delay on positions; aggregates unaffected). Reference: `docs/validator_api.md`.
- Endpoints: `GET /statistics?checkpoints=false`, `GET /eliminations`, `GET /hl-leaderboard` (no auth), `GET /challenge-period/<hotkey>`, `GET /miner-hotkeys`.
- Target Payout Junction parity metrics: pass rate (`passed / (passed + failed)`, all-time + 7/30/90d, excluding running evals), evals started/running/finished, funded active vs funded eliminated, end reasons (passed, drawdown/daily loss, inactive, not recorded, deregistered), pass rate by account size (\$5K–\$100K). Count Pro promotions as passes of their originating eval; exclude direct-Pro and Instant Funded (or label the difference).
- Next steps if resumed: probe endpoints and save sample responses to `scratch/`, build `fetch_validator_*()` → `vanta_validator_snapshot` + `vanta_evaluations` (no positions/P&L), add Dune SQL + `publish.py`, cross-check against Payout Junction.

### Other ideas
- Dashboard charts for already-synced data: Evaluation Sales vs. Payouts & Buybacks (monthly cashflow), `vanta_eval_sales_by_size`, `taostats_sn8_pool_history`, `vanta_daily_history` (`dune/history.sql` is written, not yet on dashboard).
- Generalise `NETUID` / table names to support other Bittensor subnets.
- Deleting Python transforms after dbt cutover: separate project (history row, sanity baseline, eval-sales rule, shadow files, and fallback still depend on Python rows; see `docs/dbt-duckdb-plan.md`, step 6).
