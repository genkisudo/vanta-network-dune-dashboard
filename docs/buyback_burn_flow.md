# Buyback → collateral → burn flow (checked 2026-12-11)

**Arrash's stated flow:** Buyback TAO → buy SN8 alpha → lock as collateral → burn collateral.

> [!IMPORTANT]
> **Result:** the on-chain data and Vanta's own code describe the **same path**. The "lock" is a stake transfer into the validator's collateral vault, and the burns come out of that vault:
>
> **Buyback TAO → buy SN8 alpha (buyback wallet) → move it to Vanta's miner wallet ("reserve") → stake transfer into the collateral vault `5EjfvkK5…` (the lock) → slashed collateral is burned from the vault.**
>
> - The EVM contract `0xdb2e…d072` keeps the collateral **records**. The alpha itself sits as SN8 stake in the vault wallet, which is why the contract's own Bittensor address holds nothing.
> - **Not proven:** that the burned alpha is the *bought* alpha. The vault pools the reserve's deposits with 41 other depositors, and the reserve also receives mining emissions.
> - **Inferred, not stated by Vanta:** that `5EjfvkK5…` is the vault. It matches the vault's behaviour (deposits, withdrawals, every SN8 burn), the reserve's deposits are made on Vanta's entity/miner hotkey `5EPeU7Y8…` (as a collateral deposit would be), and every burn comes from one hotkey, `5FeNwZ5o…` ("Glitch Financial" on Taostats), as the code's burn from the vault's own hotkey would. No Vanta source names the address, so ask Vanta to confirm it.

## What Vanta's code says
Source: `github.com/taoshidev/vanta-network` at commit `95b0c0f`.

| Point | Where |
|---|---|
| Slashed collateral is burned, 100% of it (`SLASH_BURN_PROPORTION = 1.0`, "Share of slashed theta that is burned") | [`vali_objects/vali_config.py#L951`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/vali_objects/vali_config.py#L951) |
| Slashing debits the miner and burns from the **vault stake** | [`validator_contract_manager.py#L1502`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/vali_objects/contract/validator_contract_manager.py#L1502), burn call [`#L1593`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/vali_objects/contract/validator_contract_manager.py#L1593); test docstring [`test_validator_contract_manager.py#L440`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/tests/vali_tests/test_validator_contract_manager.py#L440) |
| The vault is a normal Bittensor wallet (coldkey + hotkey) whose SN8 stake is the collateral | [`runnable/burn_excess_slashed_collateral.py#L107`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/runnable/burn_excess_slashed_collateral.py#L107) |
| A deposit is a stake transfer whose extrinsic names the miner's hotkey ("The extrinsic hash and the coldkey identify the stake transfer on chain"); the admin "force deposit" is one "without a stake transfer" | [`validator_contract_manager.py#L650-L658`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/vali_objects/contract/validator_contract_manager.py#L650-L658), [`vanta_api/validator_rest_server.py#L2465`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/vanta_api/validator_rest_server.py#L2465) |
| The burn uses the vault's own hotkey as `vault_stake`; "the remainder stays in the vault stake" | [`validator_contract_manager.py#L1587-L1597`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/vali_objects/contract/validator_contract_manager.py#L1587-L1597) |
| `5EPeU7Y8…` is an entity hotkey with subaccounts (`5EPeU7Y8…_87`) | [`entity_management/entity_manager.py#L2679`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/entity_management/entity_manager.py#L2679) |
| "Forfeited and slashed collateral is burned"; elimination slashes in proportion to drawdown | [`README.md#L171`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/README.md#L171) |
| TradeWithGlitch (`x.com/TradeWithGlitch`) is linked in Vanta's README under "Auto Trade with Vanta data" | [`README.md#L192`](https://github.com/taoshidev/vanta-network/blob/95b0c0f22bf7e8e94d3e02c23e5cb2d577dd4aab/README.md#L192) |

## Wallets (full addresses)

| Role | Address | Chain | Check it |
|---|---|---|---|
| Buyback wallet (`BUYBACK`) | `5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK` | Bittensor | https://taostats.io/account/5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK |
| Buyback funder | `5FqLi5EG1XJSjWRJrwGDkAFKHKcKPoaibdTSCm8ECCozM2T6` | Bittensor | https://taostats.io/account/5FqLi5EG1XJSjWRJrwGDkAFKHKcKPoaibdTSCm8ECCozM2T6 |
| Relay (forwards TAO to the funder) | `5Dit66PhxRPocT4d5Du8M1wn9DFVpFSjsjPdBEBFMV4Hr9Hh` | Bittensor | https://taostats.io/account/5Dit66PhxRPocT4d5Du8M1wn9DFVpFSjsjPdBEBFMV4Hr9Hh |
| Vanta miner wallet, "reserve" on the dashboard (`RESERVE`); posts collateral | `5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn` | Bittensor | https://taostats.io/account/5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn |
| Collateral vault (inferred); does every SN8 `burn_alpha` | `5EjfvkK5NzwDegKAub73rXDrgwUxnEuo26Dsi4mGJ6FV7jc5` | Bittensor | https://taostats.io/account/5EjfvkK5NzwDegKAub73rXDrgwUxnEuo26Dsi4mGJ6FV7jc5 |
| Vault hotkey, named "Glitch Financial" on Taostats; every SN8 burn since June uses it | `5FeNwZ5oAqcJMitNqGx71vxGRWJhsdTqxFGVwPRfg8h2UZmo` | Bittensor | https://taostats.io/hotkey/5FeNwZ5oAqcJMitNqGx71vxGRWJhsdTqxFGVwPRfg8h2UZmo |
| Largest other depositor into the vault (24.2k α in, 15.3k α back) | `5GKkRyYqkMRMzNSoCufTtQVWBSx1oj7rxNzMq8pdL9Bs3PCk` | Bittensor | https://taostats.io/account/5GKkRyYqkMRMzNSoCufTtQVWBSx1oj7rxNzMq8pdL9Bs3PCk |
| Alpha distribution wallet (`DISTRIBUTION`) | `5FX6TJDEeJ2yYfC7uhaVDE6tBo6aAGNhfpHkeCJHFH5oEhk2` | Bittensor | https://taostats.io/account/5FX6TJDEeJ2yYfC7uhaVDE6tBo6aAGNhfpHkeCJHFH5oEhk2 |
| SN8 owner / treasury (`TREASURY`, holds the 990k α conviction lock) | `5F6tnxzAAxbhaWRmeUmB63JEM3VXBNSmqb3AwYJVDStQjw8y` | Bittensor | https://taostats.io/account/5F6tnxzAAxbhaWRmeUmB63JEM3VXBNSmqb3AwYJVDStQjw8y |
| Unlabelled sender of `transfer_in` to the buyback | `5EUkfavMvLF5vCnpB1NFQz3UXjJj5YcZnRiTmrWQafYpgeE1` | Bittensor | https://taostats.io/account/5EUkfavMvLF5vCnpB1NFQz3UXjJj5YcZnRiTmrWQafYpgeE1 |
| Collateral contract (records) | `0xdb2e064f877b27Fcc83fb0DE98e718785aEdd072` | Bittensor EVM | https://evm.taostats.io/address/0xdb2e064f877b27Fcc83fb0DE98e718785aEdd072 |
| Contract's own Substrate address (derived, see below) | `5Dtfjzq7hMQvC1wz9WDyNCgBdsLovcVKYWhnGuMwv66Wq66w` | Bittensor | https://taostats.io/account/5Dtfjzq7hMQvC1wz9WDyNCgBdsLovcVKYWhnGuMwv66Wq66w |
| Base USDC payout wallet (primary) | `0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3` | Base | https://basescan.org/address/0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3 |
| Base USDC payout wallet (secondary) | `0x68F1E7e4f72fBB32b66E74A6f123a5ACbA2dbfA2` | Base | https://basescan.org/address/0x68F1E7e4f72fBB32b66E74A6f123a5ACbA2dbfA2 |

## Flow

```mermaid
flowchart LR
    RELAY["Relay<br/>5Dit66Ph…"] -->|"TAO, ~27% of funder inflows"| FUND["Funder<br/>5FqLi5EG…"]
    FUND -->|TAO| BB["Buyback<br/>5CXSLbyK…"]
    BB -->|"TAO → SN8 pool:<br/>170 buys, 55.3k α"| BB
    BB -->|"11 transfers, 56.0k α"| RES["Miner wallet / reserve<br/>5EBzTWPQ…"]
    EMI["SN8 mining emissions<br/>~3,100 α/day"] --> RES
    RES -->|"collateral deposits<br/>108.4k α since June"| VAULT["Collateral vault (inferred)<br/>5EjfvkK5…"]
    OTHERS["41 other depositors"] -->|"35.9k α"| VAULT
    VAULT -->|"withdrawals 26.7k α<br/>(6.1k back to reserve)"| OTHERS
    VAULT -->|"slashed collateral:<br/>138.1k α burned since June"| GONE["Burned"]
    CONTRACT["EVM contract 0xdb2e…d072<br/>(records only)"] -.- VAULT
    RES -->|"85 transfers, 80.4k α"| DIST["Distribution<br/>5FX6TJDE…"]
    DIST -->|"sells α, TAO"| RELAY
```

## Evidence

| Step | Data | Source to recheck |
|---|---|---|
| Buyback buys alpha | 170 `buy` events, 55,339 α (2026-09-25 → 2026-12-04) | Dune `vanta_buyback_events`; Taostats `/v1/subnets/stake-events?coldkey=5CXSLbyK…&netuid=8` |
| Buyback sends all its alpha to the miner wallet | 11 `transfer_out`, 56,026 α, all to `5EBzTWPQ…` | `vanta_buyback_events` (`direction='transfer_out'`, `counterparty`) |
| Miner wallet deposits into the vault | 57 transfers, 108,387 α since 2026-06-01, all on Vanta's entity/miner hotkey `5EPeU7Y8bqokEVf31ZWPZkP3F7Kv1v3ALuhnpp5T5Fvfjp85` (66,736 α between 2026-09-25 and 2026-11-26) | Taostats `/v1/subnets/stake-events?coldkey=5EBzTWPQ…&is_transfer=true`, `transfer_address=5EjfvkK5…` (excluded from `vanta_reserve_outflows` because it's in `INTERNAL`) |
| Other depositors | 41 addresses, 35,885 α in; 26,666 α sent back to senders (likely withdrawals), incl. 15.3k to `5GKkRy…` and 6.1k to the reserve | Taostats `/v1/subnets/stake-events?coldkey=5EjfvkK5…&netuid=8&timestamp_start=1780272000` (3,917 events, 2026-06-04 → 2026-12-11) |
| Vault burns | Every SN8 `burn_alpha` comes from `5EjfvkK5…`: 5,205 burns, 167,518 α since 2026-01-31; 4,915 burns, 138,129 α since 2026-06-01, all on hotkey `5FeNwZ5o…` | Dune `taostats_sn8_alpha_burns` (`coldkey`); Taostats `/v1/subnets/burns?netuid=8` |
| Vault hotkey moves | 1,104 `validator_swap` events (stake moved between its own hotkeys, net zero) | Same stake-events call, `validator_swap=true` |
| Contract address holds no SN8 alpha | `5Dtfjzq7…` (created 2025-08-12): 0 free TAO, no alpha, 0 SN8 stake events | Taostats `/v1/accounts/5Dtfjzq7…`, `/v1/subnets/stake-events?coldkey=5Dtfjzq7…&netuid=8` |
| Taostats `registration_collateral` flag | `false` on all 3,917 vault events and 810 reserve/buyback events, so Taostats doesn't label these as collateral | Field on every stake event |
| Conviction lock is separate | 990,000 α on the owner wallet `5F6tnxzA…`, perpetual, not fed by buybacks, not burned | Dune `vanta_conviction_snapshot`; `docs/conviction-lock.md` |

Buyback and burn rows come from the latest local `--no-dune` run (2026-12-09, `shadow_out/` and `raw_out/`, the same rows the sync uploads). The vault events and the contract address were read live from Taostats on 2026-12-11 (22 calls).

**How the contract's Substrate address was derived:** Bittensor maps an EVM address to a Substrate account as `blake2b-256("evm:" + 20-byte address)`, encoded as SS58 with prefix 42 (the standard Frontier mapping).

## Claims checked

| Claim | Verdict |
|---|---|
| Buyback TAO buys SN8 alpha | **Confirmed** |
| Bought alpha is locked as collateral | **Consistent:** it goes to the miner wallet, which deposits into the vault. Not provable for the exact coins, because the miner wallet also holds emissions |
| Collateral is burned | **Confirmed by code** (100% of slashed collateral); every SN8 burn comes from the vault |
| "The contract holds the alpha, not SS58 wallets" | **Wrong:** the contract keeps records, the alpha is SN8 stake in the vault wallet |
| "Not via a reserve wallet that sends to a burn wallet" | **Wrong on the route, right on the meaning:** the "reserve" is the miner wallet posting collateral, and the "burn wallet" is the collateral vault |
| `5EjfvkK5…` is a Glitch Financial key, not the collateral account | **Both can be true:** "Glitch Financial" is the name of the hotkey the vault burns from, and TradeWithGlitch is linked in Vanta's own README |

## Open questions for Vanta
1. Is `5EjfvkK5NzwDegKAub73rXDrgwUxnEuo26Dsi4mGJ6FV7jc5` the collateral vault wallet used by the validator's `collateral_manager`?
2. Does the miner wallet `5EBzTWPQ…` post the bought alpha as its own collateral, and is any of it later withdrawn rather than slashed?
3. Are all SN8 burns slashed collateral, or does the vault also burn alpha that never was collateral (e.g. owner burns)?
