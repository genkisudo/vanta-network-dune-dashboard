# Learning plan: raw Bittensor data vs Taostats (SN8 burns and stake flows)

Goal: understand what Taostats does for us by reconciling its rows against raw chain data from SQD. A few hours in total. A learning side project only: it doesn't change the sync.

## What Taostats does for us

Taostats runs a Bittensor node and indexer. It reads raw blocks, extrinsics, calls, events and storage, and turns them into API rows. Example: a real buyback row (`raw_out/20261128T122858Z_local/015_taostats_v1_subnets_stake_events.json.gz`):

| Taostats field | Value | What it is in raw chain data |
|---|---|---|
| `block_number`, `extrinsic_id` | 9148017, `9148017-0006` | the block and the extrinsic's index in it |
| `id` suffix `-170` | 170 | probably the event's index in the block (unverified) |
| `action: "stake"` | | a `StakeAdded` event, renamed |
| `coldkey`, `hotkey` | `5CXSLbyK…`, `5FeNwZ5o…` | hex public keys, encoded to SS58 (prefix 42) |
| `amount`, `alpha` | 10000000, 338982245 | rao from the event args (0.01 TAO in, 0.339 α out) |
| `is_transfer`, `transfer_address` | false, null | Taostats' interpretation, not a raw field |
| `alpha_price_in_tao`, `usd`, `slippage`, `fee` | 0.0295, $3.19, … | computed from pool storage and outside prices, not on chain |
| `hotkey_name` | "Glitch Financial" | off-chain label |

Four jobs: **decoding**, **address encoding**, **interpretation** (stake vs transfer) and **enrichment** (prices, USD, names). In the reconciliation only the decoding is checked against raw chain data. The other three are what we lose when going raw, or have to rebuild.

## Raw Substrate layers (SQD `bittensor` dataset)

| Layer | What it is | SN8 example |
|---|---|---|
| Block | number, hash, timestamp, `specVersion` | 9,419,315 |
| Extrinsic | signed transaction, `block-index` | `9419315-0028` |
| Call | what was requested, with args | `SubtensorModule.burn_alpha(hotkey, amount, netuid)` |
| Event | what actually happened | `AlphaBurned`, `StakeAdded`, `System.ExtrinsicSuccess` |
| Storage | state (balances, stake, pool reserves) | not streamed by SQD: read from RPC or Taostats |

Gotchas: accounts are hex keys; event args can change shape with `specVersion`; a call in a failed extrinsic did nothing; prices aren't a chain field.

## Reconciliation data (0 new API calls)

- **Taostats side:** `shadow_out/taostats_sn8_alpha_burns.ndjson` (4,611 rows), `vanta_buyback_events.ndjson` (176), `vanta_reserve_outflows.ndjson` (427), plus the raw responses in `raw_out/<run>/007_*burns*` and `010–015_*stake_events*`.
- **Raw side:** SQD Portal, `POST https://portal.sqd.dev/datasets/bittensor/stream` (no key; it returned `overloaded` once on 2026-11-29, so use small ranges and retry).
- **Join key:** `block_number` + extrinsic index (`9148017-0006` → block 9148017, extrinsic 6), then compare the amount in rao.

Wallets: buyback `5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK`, reserve `5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn`. SQD Substrate queries filter by event or call name, not by account, so filter to these wallets in our own code, after converting them to hex.

## Safety rules

- Code goes in the scratchpad or a new `learn/` folder, on its own branch. No edits to `sync_dune.py`, `dbt/` models, `state/` or the workflows.
- No Dune calls, no Taostats calls (read the local files), no `sync_dune.py` run.
- DuckDB in memory only, never `dbt/dev.duckdb`.

## Steps

| # | Time | Do | Learn |
|---|---|---|---|
| 1 | 15 min | Read the field table, then open one burn and one reserve-outflow row in `shadow_out/` | raw vs interpreted vs enriched |
| 2 | 45 min | Python: fetch block 9148017 (buyback) and 9419315 (burn) from SQD; convert the hex keys to SS58; match the amounts | the four raw layers, SS58, rao |
| 3 | 60 min | Python + DuckDB: stream one day of `burn_alpha` calls and stake events, filter to the reserve and buyback wallets, join with `shadow_out/*.ndjson` | reconciliation: matched, missing, mismatched |
| 4 | 15 min | Pipes SDK (TypeScript) quickstart with AI help: the same one-day burn stream, printed to the console | how an indexer SDK does what we wrote by hand |
| 5 | 15 min | Write down what didn't match and why (failed extrinsics, `specVersion`, transfer handling) | where indexers make judgment calls |

Optional later: a dbt `stg_sqd__*` model on the learning branch.

Step 2 query:

```bash
curl --compressed -X POST https://portal.sqd.dev/datasets/bittensor/stream \
 -H 'Content-Type: application/json' -d '{"type":"substrate","fromBlock":9419315,"toBlock":9419315,
 "fields":{"block":{"number":true,"timestamp":true,"specVersion":true},
 "call":{"name":true,"args":true},"event":{"name":true,"args":true,"extrinsicIndex":true}},
 "calls":[{"name":["SubtensorModule.burn_alpha"],"extrinsic":true,"events":true}]}'
```

References: SQD docs `https://docs.sqd.dev/llms-full.txt` (Substrate schema, Pipes SDK quickstart), `AGENTS.md` (wallets, tables).
