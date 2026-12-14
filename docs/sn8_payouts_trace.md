# SN8 (Bittensor) payouts: what the ledger's tx hashes show

Checked 2026-12-12. Source: the 30 `status=onchain`, `network=Bittensor` rows of `payouts.csv` (download of 2026-12-09, 2026-09-14 → 2026-12-09, $98,448.67), each `tx_hash` looked up with Taostats `/v1/extrinsics?hash=…&include_args=true` (31 calls incl. the affiliate example). Raw results: `scratch/sn8_payout_txs.jsonl` (git-ignored).

## Findings
- **Every SN8 ledger tx is a `transfer_stake` on SN8 hotkey `5FeNwZ5o…`** ("Glitch Financial", the collateral vault's hotkey, see `buyback_burn_flow.md`).
- **None is signed by a known Vanta wallet.** 17 different signers. Each signer is stable per subaccount (e.g. subaccount 3692 → signer `5FpiXdAR…` → recipient `5H3PYuNd…`, 5 times; 2745 → `5FPJ9psC…` → `5GP1g6n6…`, 3 times). So the signer looks like a **per-trader coldkey holding vault-hotkey stake**, and the ledger tx is the move from that coldkey to the trader's chosen address, not a transfer out of a Vanta wallet.
- **Subaccount 2753 always sends to the buyback wallet `5CXSLbyK…`** (4 rows, $3,861) via signer `5EUkfavM…` (the "unlabelled `transfer_in` sender" in `buyback_burn_flow.md`). These "payouts" end up back in Vanta's own wallet. Unexplained: ask Vanta.
- **Timestamps:** the chain tx is 0–7 days *before* `date_paid` (e.g. 2026-11-02 tx for a 2026-11-09 row). Two rows have a `date_paid` of `12:00:00` that is ~12 h *before* the tx, so some `date_paid` values look like placeholders.
- **One tx hash is shared by two rows** (`5EjhGHZY…`, 40.3 α, subaccounts 3583 and 3768, $1,110.67 + $259.97), so 31 rows map to 30 txs.
- USD vs alpha is roughly consistent (e.g. 5,648.9 α for $37,558 ≈ $6.65/α); not priced per block yet.

## Where the per-trader coldkeys get their alpha (2026-12-12)
Taostats `/v1/subnets/stake-events?coldkey=<signer>&netuid=8` for `5DrERnLW…` and `5FpiXdAR…`: every ledger tx is preceded, ~1 h earlier, by a `transfer_stake` **from the miner wallet `5EBzTWPQ…` (`RESERVE`) for the same alpha** (e.g. 2026-12-08 23:04 RESERVE → `5DrERnLW…` 645.1 α; 2026-12-09 00:16 `5DrERnLW…` → `5GP1g6n6…` 645.1 α = the ledger row). Against our `vanta_reserve_outflows` (shadow_out of 2026-12-09): 15 of the 16 non-`RESERVE` ledger signers received alpha from `RESERVE`; the 16th, `5DtMT4mv…`, is fed by other ledger signers.

So a trader payout on SN8 = **RESERVE → per-trader coldkey → trader address**, and the ledger links the last hop. The whole path is on-chain and starts at Vanta's miner wallet.

Since 2026-09-01, `RESERVE` outflows split as: 56 to ledger signers ($177,015), 85 to `DISTRIBUTION` ($567,014), 399 to 214 other addresses ($586,887). The ledger signers received more than the SN8 ledger total ($98,449), because some of their alpha went to addresses that don't appear in the ledger (e.g. `5DtMT4mv…`). The "other" bucket mixes affiliates and anything else; it can't be split without Vanta.

## SQD portal test (2026-12-12)
`portal.sqd.dev/datasets/bittensor` (public, no key) returns the same transfer (`SubtensorModule.StakeTransferred` + `StakeRemoved`/`StakeAdded`, hex keys, alpha and TAO value). But it returned ~1,000 blocks per page and many 529s: 15k blocks (2 days) took over 6 min and then failed after 8 retries. Too slow and unreliable to be the main source; Taostats does the same check in 1 call per coldkey or tx.

## Affiliate payouts look different
Example from the project owner: `0xf3318212…738f` (taostats.io/extrinsic/9479567-0004, 2026-11-11): `transfer_stake` of 257.1 α on the same hotkey, **signed by the miner wallet `5EBzTWPQ…` (`RESERVE`)**, to `5GEgy8BX…`. It is not in `payouts.csv`.

**Corrected working rule (2026-12-12, not confirmed by Vanta):** `RESERVE` → a coldkey that later signs a ledger tx = trader payout (first hop); `RESERVE` → any other outside address (not `INTERNAL`, not `DISTRIBUTION`) = affiliate or unknown. The earlier rule "sent by `RESERVE` = affiliate" was wrong: `RESERVE` also sends the first hop of every trader payout. Those reserve transfers are already in `vanta_reserve_outflows` (mixed with the distribution wallet and others).

## Open
1. Where does the per-trader coldkey's stake come from? Expected: a credit from the vault `5EjfvkK5…` or `RESERVE` shortly before each tx. Checking that (stake events of each signer, ~17 Taostats calls) would close the chain "Vanta wallet → trader coldkey → trader address".
2. Ask Vanta: who controls the signer coldkeys (trader or Vanta custody), why subaccount 2753 pays the buyback wallet, and which `RESERVE` recipients are affiliates.
3. Trader payouts are weekly (per the project owner); the ledger dates cluster on a few days per month.

## Automated check (2026-12-12, `vanta_sn8_payout_verification`)
`sync_dune.py` now looks up each SN8 ledger tx once (`/v1/extrinsics`, cached in `state/sn8_payout_txs.json`) and matches it to `vanta_reserve_outflows`. First run (`--no-dune`, 30 ledger payouts, $98,449):

| status | payouts | USD |
|---|---|---|
| `verified` (RESERVE funded the signer with ≥ 99% of the paid alpha in the 7 days before) | 25 | $94,163 |
| `to_vanta_wallet` (subaccount 2753 → buyback wallet, funded by RESERVE) | 4 | $3,861 |
| `funded_elsewhere` (subaccount 4669, 2026-10-27, signer `5DtMT4mv…` funded by other trader coldkeys) | 1 | $425 |

Next: a dashboard query + tile under "Proof of Payments", next to the Base USDC check.

## Subaccount 2753: excluded from payouts (decided 2026-12-14)
Its 4 SN8 payouts ($3,861) go back to Vanta's buyback wallet (status `to_vanta_wallet`). Left out of the SN8 verified totals. They are also the entry in `EXCLUDED_PAYOUT_SUBACCOUNTS` (`sync_dune.py`, mirrored by dbt var `excluded_payout_subaccounts`), so they are left out of `vanta_payouts` and of every payout query (`kpis`, weekly, top, last, Base proof). The verification table still has the rows. The all-rails total in `verify.json` still includes them.
