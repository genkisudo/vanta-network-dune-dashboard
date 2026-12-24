# Buyback funding trace (checked 2026-11-26)

Question: are Vanta's SN8 buybacks paid for with product revenue (evaluation fees) or with SN8 emissions?
Data: Taostats `/v1/transfers` and `/v1/subnets/stake-events` from 2026-09-25 (the first buy) to 2026-11-26, fully paged. Each balance was read on 2026-11-26.

> [!IMPORTANT]
> **Defensible summary (checked 2026-12-11)**
>
> **Buyback TAO → buy SN8 alpha → move it to Vanta's miner wallet ("reserve") → deposit it as collateral in the validator's vault `5EjfvkK5…` → slashed collateral is burned from there. The bought alpha is mixed with mining emissions in the miner wallet and with other depositors' collateral in the vault.** Full trace and code references: `docs/buyback_burn_flow.md`.
>
> - **Buys:** the buyback wallet `5CXSLbyK…` made 170 buys (55.3k α) and sent all of it, 56.0k α in 11 transfers, to the reserve `5EBzTWPQ…` (`vanta_buyback_events`).
> - **Burns:** the reserve sent 66.7k α to the burn coldkey `5EjfvkK5…`, which burns it. The reserve also gets mining emissions, so we can't show that the bought alpha is the alpha that gets burned.
> - **No collateral step:** nothing in the data goes to the collateral contract or into a lock. The only lock (990k α, see `docs/conviction-lock.md`) belongs to the owner wallet `5F6tnxzA…`; it isn't fed by buybacks and isn't burned.
> - **Funding:** we can't prove on-chain that buybacks are paid with evaluation fees, or with emissions. Total buyback spend is 95% of Vanta's published evaluation sales and has never gone above them; about 27% of the funder's TAO comes from selling SN8 emissions (see "Conclusion").
> - **Payouts:** mostly USDC on Base (405 payouts, $1.05M), with 30 in SN8 alpha ($98k). Buybacks don't pay traders.

## Wallets

| Wallet | Role (on-chain evidence) |
|---|---|
| `5FqLi5EG1XJSjWRJrwGDkAFKHKcKPoaibdTSCm8ECCozM2T6` | **Buyback funder** (confirmed by the project owner, 2026-12-01). Sends TAO to the buyback wallet. No on-chain identity. Created 2024-10-21; held 742 TAO on 2026-11-26 |
| `5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK` | Buyback wallet |
| `5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn` | Reserve. Coldkey of Vanta's miner hotkey `5EPeU7Y8bqokEVf31ZWPZkP3F7Kv1v3ALuhnpp5T5Fvfjp85` (SN8 UID 117, miner rank 1, ~86% incentive, ~3,100 α/day mining emissions) |
| `5FX6TJDEeJ2yYfC7uhaVDE6tBo6aAGNhfpHkeCJHFH5oEhk2` | Distribution wallet. Receives α from the reserve and sells it for TAO |
| `5Dit66PhxRPocT4d5Du8M1wn9DFVpFSjsjPdBEBFMV4Hr9Hh` | Relay (pass-through). Sends all of its TAO to the funder, ~3 min after receiving it; keeps only dust. Created 2024-10-23. See "Relay activity" below |
| `5DVj8vuK…LnDN6`, `5DtMT4mv…`, `5E7qjZYR…`, `5ELTN8THJMzBNqsU7fLUY97WJDLK2frp43LoNdq7JojfTT5j` (seen 2026-11-30) | Other funder sources (directly or via `5Dit66Ph…`). No label |
| `5Gm8qR8h5L52c3xVL57RKeLPnrs6RVrE2iUJcRFiMcCm2p5Z` | Main funder destination (9,817 TAO). No label; looks like an exchange or OTC wallet |
| `5F6tnxzA…jw8y` | Treasury and SN8 owner coldkey. Received 50,000 α from the reserve |
| `5EjfvkK5…7jc5` | Burn coldkey. Received 66,736 α from the reserve |
| `0xdAF9c9247E55217c99FFd3b2FB909dD2eE98402c` (Base) | Example USDC deposit address that buyers pay evaluations into (given by Vanta). **Checked 2026-11-26: no activity at all.** Dune `tokens.transfers` on Base since 2026-02-01 returns 0 rows. BaseScan shows an EOA with 0 transactions and $0 on all 29 chains it tracks. It's probably a fresh per-order deposit address, so it can't be used as evidence of revenue |

## Flows since 2026-09-25

- **Funder → buyback:** 12 transfers, **1,540.33 TAO**. The buyback spent exactly this on 162 buys (45,552 α). The 1,509 TAO figure in the question leaves out the first transfer (31.655 TAO on 2026-09-25).
- **Buyback → reserve:** 10 transfers, **46,237 α** (1,567 TAO at transfer time).
- **Emissions loop:** reserve → distribution (58 transfers, 52,883 α, since 2026-10-26). The distribution wallet sold 52,055 α for 1,865 TAO and sent 2,082 TAO to `5Dit66Ph…`, which forwards everything to the funder (4,298 TAO in total).
- **Funder totals:** 7,765 TAO in and 13,494 TAO out, so it already held about **6.5k TAO on 2026-09-25**, from an unknown source. **26.8%** of its inflows trace to sold reserve alpha. It has no transfers with the 11 exchange wallets Taostats labels.
- **Other reserve outflows:** it sold 6,996 α directly (in October; 85k α sold in August), sent 66,736 α to the burn coldkey and 50,000 α to the treasury, and sends 1,000 α twice a day to distribution. It also rotates hotkeys twice a day (`validator_swap`, net zero).

## Relay activity, 2026-11-24 → 2026-12-01 (checked 2026-12-01)

Taostats `/v1/transfers?address=5Dit66Ph…` (36 transfers, 1 page) and `/v1/accounts/5Dit66Ph…`.

- **18 in, 696.42 TAO; 18 out, 696.42 TAO.** Every outgoing transfer went to the buyback funder `5FqLi5EG…`, ~3 min after the matching incoming one, same amount minus ~0.0001 TAO fee. Balance 0.0005 TAO, no stake.
- **Sources:**

| Source | Transfers | TAO |
|---|---|---|
| Distribution `5FX6TJDE…` (daily at 00:16 and 14:16 UTC) | 16 | ~611 (~38 each) |
| `5DtMT4mv…` (2026-11-25 17:34) | 1 | 28.18 |
| `5ELTN8TH…` (2026-11-30 19:18; new, no label) | 1 | 56.80 |

- **Reading:** the fixed schedule (twice a day, matching the reserve's 1,000 α transfers to distribution) points to an automated job: reserve α → distribution sells for TAO → relay → buyback funder. So "sends all of its TAO to the buyback funder" still held on 2026-12-01.

## Vanta's public numbers

- **`verify.json` (`https://www.vantatrading.io/verify.json`):** pricing, packages, payout counters, rails, the Base payout wallet and the payout ledger. **No buyback, revenue or funding-wallet fields.**
- **`/transparency` page (`https://www.vantatrading.io/transparency`, as of 2026-11-25 18:00 UTC):**
  - Evaluation sales: **$577,556** lifetime (card $377,585 net of refunds, crypto $199,971 gross); $218,207 in the last 30 days.
  - Paid to traders: **$1,220,582**.
  - Payouts plus buybacks (about $294k) are about $1.51M, which exceeds lifetime sales by about $935k.
  - The charts are drawn in the browser, but the page loads its data from a public JSON feed (found 2026-11-27): `https://www.vantatrading.io/api/transparency` (no key). `data.sales.daily` has one row per day (`date`, `usd`, `cardUsd`, `cryptoUsd`, `count`) from 2026-02-25. See "Sales vs buybacks" below.

## Sales vs buybacks (checked 2026-11-27)

Daily `data.sales.daily` from the feed above (feed as of 2026-11-26 18:00 UTC; card net of refunds, crypto gross) against the buyback wallet's `stake` events that are not transfers. Buys are valued in USD at the time of each buy, using Taostats' `usd`. The local run in `raw_out/20261124T220654Z_local` ends on 2026-11-19, so I added the two buys of 2026-11-25 from one live `/v1/subnets/stake-events` call (292.16 + 10.82 TAO, $54.4k). They explain the 303 TAO between that run (1,237 TAO) and the funder transfers (1,540 TAO).

| Cumulative, 2026-09-25 to 2026-11-25 | USD |
|---|---|
| Evaluation sales | $365,113 |
| Buyback spend | $348,110 (95% of sales) |
| Gap | $17,003 |

| Week start (Mon) | Sales | Buys | Buys / sales |
|---|---|---|---|
| 09-21 (sales from 09-21, first buy 09-25) | $34,383 | $2,840 | 8% |
| 09-28 | $37,030 | $8,847 | 24% |
| 10-05 | $27,926 | $27,509 | 99% |
| 10-12 | $30,980 | $49,795 | 161% |
| 10-19 | $38,190 | $35,665 | 93% |
| 10-26 | $27,316 | $39,856 | 146% |
| 11-02 | $26,603 | $5,164 | 19% |
| 11-09 | $81,774 | $46,301 | 57% |
| 11-16 | $55,497 | $77,689 | 140% |
| 11-23 (to 11-25 only) | $30,891 | $54,444 | 176% |

- **Cumulative buys never exceed cumulative sales** at any Sunday checkpoint (highest 97% on 2026-11-01), as you'd expect if buys are batched out of revenue. Single weeks don't match (buys run from 8% to 176% of that week's sales).
- **Caveats:** card sales are net of refunds and crypto sales are gross, and the buy USD uses the TAO price at the time of the buy. The comparison fits the claim "revenue goes to buybacks" but doesn't prove it. The funder's TAO can't be traced to these sales (see the Conclusion).
- **Payout side:** only 24 of the 352 on-chain payouts ($48.7k of $998.5k) are SN8 on Bittensor. The other 328 are USDC on Base, so trader payouts aren't funded from the reserve's alpha for the most part.
- Reproduce: fetch the feed, sum `usd` by week, and sum the buyback wallet's `stake` (non-transfer) events by `amount` (rao) and `usd`.

## Payouts in SN8 alpha (checked 2026-11-27)

Does Vanta plan to pay traders in SN8? **Yes: Vanta told the project owner (2026-11-27) that they plan to move to alpha-only payouts.** This is a verbal statement with no public source yet: no date, and nothing in the repo, `verify.json` or Vanta's pages (checked 2026-11-27) mentions it. Alpha is already an option today (see below). Ask Vanta for a public announcement or a date before relying on it.

- **Vanta's rules** (`https://www.vantatrading.io/rules`): "Rewards are paid weekly, 100% by default, in USDC or Vanta Network alpha, and recorded on the public ledger." The rails line reads "USDC or Vanta Network alpha rewards".
- **FAQ** (`https://www.vantatrading.io/faq`, "How are rewards delivered?"): "USDC or Vanta Network alpha rewards." Only USDC rewards are verifiable on-chain.
- **Launch press release** (Taoshi, PR Newswire): "Payouts to traders are in USD via Stripe". Alpha was added later; no dated roadmap found.
- **How much is paid in alpha:** `verify.json` `crypto_by_network` is Bittensor 24, Base 328. By month in the on-chain ledger (`payouts.csv`, `network` = Bittensor means alpha; its `asset` column is empty):

| Month | Alpha payouts | USDC payouts |
|---|---|---|
| 2026-08 | 0 | 52 ($418.0k) |
| 2026-09 (first alpha payout 09-14) | 12 ($29.9k) | 85 ($196.7k) |
| 2026-10 | 8 ($13.1k) | 80 ($186.5k) |
| 2026-11 (to 11-23) | 4 ($5.7k) | 101 ($144.0k) |

- **Reading:** so far alpha payouts are declining (12, 8, 4 per month) while USDC stays the default, which is the opposite of the stated plan. The last alpha payout was 2026-11-23. The 136 bank (Stripe) payouts aren't on-chain and aren't in this table.
- **Why it matters here:** today alpha payouts are one use of the reserve's alpha, but a small one (about $49k of $998.5k). They don't explain the reserve's other alpha outflows (sales via the distribution wallet, the burn coldkey, the treasury).
- **If payouts become alpha-only:** the reserve's alpha is then what pays traders (on-chain USDC payouts were $144k in November to 11-23 alone, and $1.22M was paid lifetime on all rails), so the buybacks (about $350k since 2026-09-25) and the reserve's own sales matter far more. It would also bring payouts into the Taostats data (`vanta_reserve_outflows`), and the dashboard's "Total Payouts" tiles and `kpis.sql` reserve (SN8 plus Base USDC) would need rethinking. Not changed yet.

## Conclusion

- **Not provable on-chain:** the chain can't show that buybacks are paid for with revenue, or that they're paid for with emissions.
- **The amounts fit revenue:** since 2026-09-25, cumulative buyback spend is 95% of Vanta's published evaluation sales and never exceeds them.
- **Emissions also reach the buyback funder:** part of its TAO comes from selling the reserve's SN8 alpha, and the reserve's alpha comes mostly from Vanta's own miner emissions. That slice (27% of the funder's inflows) makes part of the loop circular.
- **Lifetime sales don't cover payouts plus buybacks** (since February), but since the buyback started, sales are about equal to buybacks. Payouts are mostly USDC on Base, funded from a different wallet.

## Next

1. **Deposit addresses:** the example `0xdAF9…402c` has never been used (see the Wallets table). Ask Vanta for a deposit address that has received payments, or for the wallet that deposits are swept into, then trace its USDC on Base. Do the totals match crypto sales of about $200k? Where does the USDC go (an exchange, a bridge, `0xdfbe…1ab3`)? Run the Dune CLI with the `.env` key: the shell's `DUNE_API_KEY` is stale and returns 401.
2. Trace the funder's history before 2026-09-25 and one hop past `5DVj8vuK…`, `5DtMT4mv…`, `5E7qjZYR…` and `5ELTN8TH…`.
3. Ask Vanta:
   - who owns `5Dit66Ph…`, `5ELTN8TH…`, `5DVj8vuK…` and `5Gm8qR8h…`;
   - for weekly sales next to each buy, and for the exchange withdrawal transaction IDs when revenue is converted to TAO;
   - why reserve alpha is sold and the TAO routed to the buyback funder;
   - when the move to alpha-only payouts happens, and where it is announced (the rules already allow alpha, but alpha payouts fell from 12 in September to 4 in November).
4. Ask Vanta to add the buyback, funder and deposit wallets and a weekly sales series to `verify.json`.
