# SPEC: evaluate SQD as an on-chain source for Vanta's Bittensor flows

Status: draft, 2026-11-29. Evaluation only. **Nothing in the current pipeline changes.** That means `sync_dune.py`, the workflows, dbt, and the Dune tables and dashboard.

## 1. Goal
Today every Bittensor number (reserve outflows, buyback events, burns, balances) comes from the Taostats API. This has two problems: Taostats allows only about 5 calls a minute, and we depend on a single vendor. The question is whether SQD's raw chain data can independently rebuild the **buyback** (`5CXSLbyK…NmKfK`) and **reserve** (`5EBzTWPQ…EmuYn`) stake events since 2026-06-01, matching the Taostats-based tables closely enough to be worth adopting.

**Non-goals:** no new Dune tables, no workflow or CI changes, no edits to `sync_dune.py`, burns and the EVM collateral contract (possible later), and no USD pricing (SQD has no prices).

## 2. Source (probed 2026-11-29)
- Portal: `https://portal.sqd.dev/datasets/bittensor` → `{"real_time":false,"start_block":0}`. Head: `GET …/finalized-head` (9,611,049 at probe time, ahead of our last cached burn 9,603,381). EVM: `bittensor-mainnet-evm`.
- Query: `POST …/bittensor/stream`, body `{"type":"substrate","fromBlock":N,"toBlock":M,"fields":{"block":{"timestamp":true},"event":{"name":true,"args":true,"extrinsicIndex":true}},"events":[{"name":[…]}]}`. The response is NDJSON, one block per line. Continue from the last block returned.
- Events seen in 300 blocks: `SubtensorModule.StakeAdded`, `StakeRemoved`, `StakeMoved`, `StakeTransferred`, `StakeSwapped`, `AutoStakeAdded`, `StakeAndHotkeyTransferred`. Collect these.
- Limits: the public tier allows 20 req / 10 s on shared capacity. One probe returned `{"code":"overloaded"}`, so retrying with backoff is required. Paid plans start at $99/mo.
- **Risk:** SQD's docs list `bittensor` among the datasets retiring on 2026-08-20. It is still served, but its future is unconfirmed. Ask SQD before relying on it.
- Only raw finalized data is served, so we decode `args` ourselves. Accounts are probably hex public keys and need SS58 encoding (prefix 42). Filters match event names only, not args, so wallet filtering happens on the client.

## 3. Probe script (`scratch/sqd_probe.py`, not committed to the pipeline)
- Plain functions, `requests`, run with `uv run python -I scratch/sqd_probe.py --since 2026-06-01`.
- Find the start block from the timestamp of the first Taostats row in `shadow_out/` (or a small binary search on `timestamp`), then stream to the head in chunks.
- Retry `overloaded`/429/5xx with 10/30/60 s waits, and space calls at least 0.6 s apart.
- Save the raw responses to `scratch/sqd_raw/NNN.ndjson.gz`, **not** `raw_out/`, so the GCS upload and dbt bronze are never touched.
- Decode each event to `ts, block, extrinsic_index, event, coldkey, dest_coldkey, hotkey, netuid, alpha, tao`. Keep netuid 8 and rows where the reserve or buyback is a party. Convert amounts in rao with the same `Decimal`/1e9 rule as `rao()`.

## 4. Mapping to the existing tables
| SQD event (wallet = W) | Taostats equivalent |
|---|---|
| `StakeAdded` by W | buyback `buy` |
| `StakeRemoved` by W | buyback `sell` |
| `StakeTransferred` from W | `transfer_out` / reserve outflow (drop `INTERNAL` recipients) |
| `StakeTransferred` to W | `transfer_in` |
| `StakeMoved` / `StakeSwapped` | to be checked: may be hotkey/subnet moves, not flows |

## 5. Comparison
- Read-only inputs: `shadow_out/vanta_buyback_events.ndjson` and `vanta_reserve_outflows.ndjson` from the latest `--no-dune` or CI run.
- Join on `(block, extrinsic_index, direction)`. Report the matched, SQD-only and Taostats-only rows, the alpha sum per table, and the max per-row alpha difference.
- Output: `scratch/sqd_report.md`. The reference counts are 177 buyback events and 428 outflows (2026-11-28).

## 6. Decision criteria
Adopt SQD as a second raw source (later: bronze `sqd/` landing, dbt `stg_sqd__stake_events`, a shadow check in CI) only if **all** of these hold:
1. ≥ 99.9% of rows match, and the alpha sums agree to 1e-6.
2. A full backfill since 2026-06-01 finishes on the free tier in under 10 minutes.
3. SQD confirms that the `bittensor` dataset is supported going forward.
4. Arg decoding is stable across runtime upgrades (`specVersion`) in that range.

Otherwise, record the verdict in this file and stop. Taostats stays the source either way, because SQD has no prices or balances.

## 8. Result (sample run, 2026-11-29)
- Window: blocks 9,460,000–9,474,849, about 2 days and the densest stretch of Taostats rows. The run stopped there, before the planned end of 9,479,999. Scripts: `scratch/sqd_probe.py`, `scratch/sqd_compare.py`.
- SQD found 105 events touching the two wallets: 45 `StakeRemoved`, 41 `StakeTransferred`, 14 `StakeAdded`, 5 `StakeMoved`.
- **Buyback: 9/9 extrinsics matched**, with the alpha in rao exactly equal.
- **Reserve outflows: 38/38 matched, alpha exactly equal.** SQD had 7 extras, all explained: 5 `StakeMoved` (hotkey moves, not flows), 1 transfer buyback → reserve, and 1 transfer reserve → burn coldkey `5EjfvkK5…`, which is in `INTERNAL` and excluded on purpose.
- Args decode as `StakeAdded/Removed = [coldkey, hotkey, tao_rao, alpha_rao, netuid, fee]` and `StakeTransferred = [from_coldkey, to_coldkey, hotkey, from_netuid, to_netuid, alpha_rao]`. Keys are hex and encode to SS58 (prefix 42) with blake2b. This was checked against the buyback address.
- **Speed is the problem.** Each page returned about 1,000–1,450 blocks, and the shared public tier often returned `529 overloaded`. The run covered roughly 15k blocks in tens of minutes, so a backfill from June 1 (about 1.3M blocks) would take hours on the free tier. The cause is that SQD can only filter by event name: every SN stake event on the chain gets downloaded.

**Verdict:** the data is correct. It matched Taostats exactly in the sample and it's fully independent. It's **not worth adding to the daily pipeline now**, for three reasons: the free tier is too slow and overloaded, the dataset is listed for retirement, and Taostats already matches. Use it as an **occasional audit tool**: run the probe on a chosen window to spot-check Taostats, at no cost. Revisit if Taostats data is ever disputed, if the Taostats limits block us, or if SQD confirms Bittensor support and a paid tier ($99/mo) is acceptable.

## 7. Open questions
- How hotkey/coldkey are encoded in `args` (hex vs SS58), and whether call `origin` gives the signer directly.
- What `StakeMoved` / `StakeSwapped` / `AutoStakeAdded` mean for these wallets.
- Whether the EVM collateral contract `0xdb2e…d072` on `bittensor-mainnet-evm` is worth a second evaluation.
