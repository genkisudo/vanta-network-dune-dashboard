# Conviction lock

On Bittensor, a conviction lock is alpha you lock to one hotkey on a subnet. The lock builds a score that grows the longer that alpha stays locked, and the hotkey with the most conviction can take over a subnet after its first year.

For Vanta this is a Subnet 8 lock read from Taostats (`/v1/subnets/conviction`), not a fee on the transparency dashboard or the Vanta API. The blog figure (about 40,000 alpha, roughly $300,000, no date) is not the live lock. Probed 2026-12-06: the owner wallet `5F6tnxzA…jw8y` has one perpetual lock of 990,000 alpha on its own hotkey. SN8 had five locks in total; the other four are other coldkeys and are not Vanta's.

The live number is on the Dune dashboard as `vanta_conviction_snapshot` (tile "Locked in conviction"). `sync_dune.py` `fetch_conviction()` keeps only that owner-wallet row.

## 1. Definition, in the indexed source's words

Taostats concept page, linked from `/Users/genkisudo/Documents/vanta_grok_dune/llms.txt` line 638 (`https://taostats.io/docs/concepts/chain-runtime/conviction-v2.md`, last reviewed 2026-10-28):

> Conviction measures how long alpha has been locked to a hotkey. It decides who can take over a subnet after its first year.

> When you lock alpha to a hotkey on a subnet, the lock builds conviction: a score that grows the longer the alpha stays locked.

Local OpenAPI, `/Users/genkisudo/Documents/vanta_grok_dune/openapi.json`, schema `ConvictionResponse`:

> One conviction-lock row. `amount_locked` / `amount_tao` / `conviction` are `u64` base units rendered as strings.

The only Vanta-specific sentence is in the OnchainProps post `/Users/genkisudo/Documents/onchainprops/posts/what-is-vanta-trading.md` (updated 2026-12-02). The post says the figures come from CEO Arrash Yasavolian, not from a query:

> Vanta Trading has locked its share of miner emissions in conviction: about 40,000 alpha, worth roughly $300,000 at the time (transaction on Taostats). It keeps only what it needs to pay traders and cover operations.

## 2. Data source

| What | Where |
|---|---|
| Field schema | `/Users/genkisudo/Documents/vanta_grok_dune/openapi.json` (`Taostats API` 0.1.0). Paths `GET /v1/subnets/conviction` ("current conviction-lock snapshot") and `GET /v1/subnets/conviction/history` ("conviction data over time"). |
| Live URL, documented by that spec and by `llms.txt` | `https://api.taostats.io/v1/subnets/conviction` and `https://api.taostats.io/v1/subnets/conviction/history`. Query filters: `coldkey`, `hotkey`, `netuid`, block or timestamp range on history. Default order is `amount_locked` desc. Requires a Taostats API key. Not called from this machine's sync. |
| Formula | `https://taostats.io/docs/concepts/chain-runtime/conviction-v2.md` |
| Pipeline | `sync_dune.py` `fetch_conviction()` calls `GET /v1/subnets/conviction?netuid=8` and uploads the owner-wallet row to `vanta_conviction_snapshot`. USD uses the TAO price already fetched for the treasury. |

Not the source:

- The Dune query is `dune/conviction.sql` (tile `tile_conviction`). It reads `vanta_conviction_snapshot`, not Taostats directly.
- Vanta transparency API `https://www.vantatrading.io/api/transparency` is evaluation sales only (`sales`, `evaluations.bySize`). `verify.json` and `verify/payouts.csv` are payouts. Validator API `https://validator.mainnet.vantatrading.io` is traders and volume.

`llms.txt` also indexes an older Conviction group (`get-conviction-latest`, `get-conviction-history`). The checked-in OpenAPI is the `/v1/subnets/conviction` pair above.

## 3. Calculation

Inputs are on-chain `LockState`: `locked_mass` (alpha), `conviction` (U64F64 score), `last_update` (block). One lock per coldkey per subnet, aimed at one hotkey, created with `lock_stake(hotkey, netuid, amount)`. The lock does not move the stake. Alpha already staked must cover the lock (`InsufficientStakeForLock`).

On every read, the lock rolls forward `dt` blocks. `tau_x` = `UnlockRate` = 934,866 blocks (~130-day time constant, ~90-day half-life; code default). `tau_z` = `MaturityRate` = 311,622 blocks on chain (~43-day time constant, ~30-day half-life; code default is 934,866). 7,200 blocks ≈ 1 day.

- `d_x = e^(-dt / tau_x)`, `d_z = e^(-dt / tau_z)`
- Perpetual (`set_perpetual_lock(netuid, true)`): `locked_mass` stays put. `conviction_new = d_z * conviction_old + locked_mass_old * (1 - d_z)`. About 50% of locked mass at 30 days, 87.5% at 90 days. None of it can be unstaked.
- Decaying (default): `locked_mass_new = locked_mass_old * d_x`. `conviction_new = d_z * conviction_old + gamma * locked_mass_old`, where `gamma = tau_x * (d_x - d_z) / (tau_x - tau_z)` when the rates differ, and `gamma = (dt / tau_z) * d_z` when they are equal. Locked mass is about half at 90 days. Conviction peaks around day 71, then falls. Unlocked alpha is unstakable again with no claim. Unstakable = subnet alpha held − current `locked_mass`.
- Lock on the subnet owner hotkey: after the roll, `conviction = locked_mass` immediately.

API row units:

- `amount_locked`: rolled-forward locked alpha, u64 base units as a string. `fetch_conviction()` divides it by 1e9 with `rao()`, same as other Taostats balances. `990000000000000` → 990,000 alpha.
- `conviction`: rolled-forward score, same base units. Equal to `amount_locked` only for an owner-hotkey lock.
- `amount_tao`: TAO value of the locked alpha, in RAO (the schema's word), as a string.
- `perpetual`, `is_owner_hotkey`, `is_owner_coldkey`, `block_number`, `timestamp`.

Included: alpha locked with `lock_stake`, topped up to the same hotkey, including a decaying or perpetual lock. Owner-cut auto-lock (`OwnerCutAutoLockEnabled`) can also lock the owner emission cut, and it is off by default.

Excluded: stake that is not locked (you can stake the same alpha to a different hotkey; only `locked_mass` is unstakable); miner registration collateral, which is held back on top of the lock; locks on a different subnet; a second hotkey from the same coldkey. Moving a lock with `move_lock` keeps conviction only when both hotkeys share an owning coldkey; otherwise conviction resets to zero.

Subnet king (not the lock size): after 365.25 days, the hotkey with the highest rolled conviction takes ownership only if that hotkey's own conviction exceeds 18% of eligible alpha. Eligible alpha = `SubnetAlphaOut − SubnetProtocolAlpha − AlphaBurned`, exposed as `alpha_staked` on `GET /v1/subnets/pools?netuid=`. Other keys' locks do not count toward a challenger's 18%.

## 4. Local total or daily series

The synced total is one row: the owner wallet's current lock (`vanta_conviction_snapshot`), not a sum of every SN8 lock and not a daily series. The lock is already inside the treasury. A failed fetch, a missing lock, zero locked alpha, or a day-on-day move over ±60% leaves that Dune table as it was and the rest of the sync continues. dbt mart `vanta_conviction_snapshot` mirrors that row. `vanta_daily_history` stores `conviction_alpha` and `locked_usd` for the lock this run accepted (NULL when it was skipped, and on rows from before 2026-12-07).

The blog claim (about 40,000 alpha, roughly $300,000, plus "buybacks covered 76% of miner emissions for the month") has no date window, wallet, or formula. Post file date is 2026-10-31, updated 2026-12-02. It does not match the 990,000 alpha owner lock read on 2026-12-06.

## Where this was checked

`vanta_grok_dune` (SQL, `dashboard.json`, `sync_dune.py`, `docs/metrics.md`, dbt, `openapi.json`, `llms.txt`), `vanta_defillama`, `vanta` / `vanta-network` (position locks there are thread locks, not this), `sn-8`, `sn8-data`, `defillama_index` Vanta notes, `onchainprops` posts.

Closest live dashboard metrics: SN8 alpha in the reserve wallet, buyback received/deployed (`dune/buyback.sql`, query 9171038), and registration burns (`/v1/subnets/burns`). Those are stake and burn flows, not conviction.
