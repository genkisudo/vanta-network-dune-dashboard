"""Pure transformations from raw API payloads to Dune table rows (no HTTP or filesystem I/O)."""
import calendar
import csv
import io
import time

from vanta_sync.units import num, rao, ts, utc_now


def parse_pool_history(rows):
    out = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"],
        "alpha_price_tao": num(d.get("price")), "market_cap_tao": rao(d.get("market_cap")),
        "liquidity_tao": rao(d.get("liquidity")), "tao_in_pool": rao(d.get("tao_in_pool")),
        "alpha_in_pool": rao(d.get("alpha_in_pool")), "alpha_staked": rao(d.get("alpha_staked")),
        "total_alpha": rao(d.get("total_alpha")), "root_prop": num(d.get("root_prop")),
    } for d in rows]
    return sorted({r["block_number"]: r for r in out}.values(), key=lambda r: r["block_number"])


def parse_snapshot(pool, agg, netuid, synced_at=None):
    return [{
        "ts": ts(pool["timestamp"]), "block_number": pool["block_number"], "netuid": netuid, "name": "Vanta",
        "alpha_price_tao": num(pool.get("price")), "market_cap_tao": rao(pool.get("market_cap")),
        "liquidity_tao": rao(pool.get("liquidity")), "tao_in_pool": rao(pool.get("tao_in_pool")),
        "alpha_in_pool": rao(pool.get("alpha_in_pool")), "alpha_staked": rao(pool.get("alpha_staked")),
        "total_alpha": rao(pool.get("total_alpha")), "root_prop": num(pool.get("root_prop")),
        "tao_volume_24h": rao(agg.get("tao_volume_24_hr")), "tao_buy_volume_24h": rao(agg.get("tao_buy_volume_24_hr")),
        "tao_sell_volume_24h": rao(agg.get("tao_sell_volume_24_hr")), "alpha_volume_24h": rao(agg.get("alpha_volume_24_hr")),
        "buys_24h": agg.get("buys_24_hr"), "sells_24h": agg.get("sells_24_hr"),
        "buyers_24h": agg.get("buyers_24_hr"), "sellers_24h": agg.get("sellers_24_hr"),
        "high_24h_tao": num(agg.get("highest_price_24_hr")), "low_24h_tao": num(agg.get("lowest_price_24_hr")),
        "price_chg_1h_pct": num(agg.get("price_change_1_hour")), "price_chg_1d_pct": num(agg.get("price_change_1_day")),
        "price_chg_1w_pct": num(agg.get("price_change_1_week")), "price_chg_1m_pct": num(agg.get("price_change_1_month")),
        "synced_at": synced_at or utc_now(),
    }]


def parse_outflows(rows, internal):
    # action=unstake + is_transfer = alpha moved from the reserve to transfer_address
    out = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"], "extrinsic_id": d.get("extrinsic_id"),
        "recipient": d["transfer_address"], "hotkey": d["hotkey"], "alpha": rao(d["alpha"]),
        "tao_value": rao(d.get("amount")), "usd_value": num(d.get("usd")), "alpha_price_tao": num(d.get("alpha_price_in_tao")),
    } for d in rows if d["action"] == "unstake" and d.get("transfer_address") and d["transfer_address"] not in internal]
    return sorted({(r["extrinsic_id"] or "", r["hotkey"]): r for r in out}.values(),
                  key=lambda r: (r["block_number"], r["extrinsic_id"] or ""))


def build_sn8_verification(payouts, txs, outflows, *, reserve, internal, fund_window_s, fund_tol):
    """One row per SN8 ledger payout. A trader payout on SN8 is two hops: RESERVE -> per-trader coldkey -> trader address,
    and the ledger links the second hop (docs/sn8_payouts_trace.md). status:
    verified          - the signer got >= the paid alpha from RESERVE in the 7 days before (vanta_reserve_outflows)
    funded_elsewhere  - the signer wasn't funded by RESERVE in that window (e.g. by another trader coldkey)
    signed_by_reserve - RESERVE sent it directly (one hop)
    to_vanta_wallet   - the alpha went to a Vanta wallet (INTERNAL, e.g. the buyback wallet), not to an outside address
    tx_not_found      - Taostats doesn't know the hash (yet)"""
    rows = []
    for p in payouts:
        if p.get("network") != "Bittensor":
            continue
        e = txs.get(p["tx_hash"])
        args = (e or {}).get("args") or {}
        signer, recipient = (e or {}).get("signer_address"), args.get("destination_coldkey")
        alpha = rao(args.get("alpha_amount")) if args.get("alpha_amount") is not None else None
        tx_ts = ts(e["timestamp"]) if e else None
        funding = []
        if e and signer != reserve:
            t1 = calendar.timegm(time.strptime(tx_ts, "%Y-%m-%dT%H:%M:%SZ"))
            funding = [o for o in outflows if o["recipient"] == signer
                       and 0 <= t1 - calendar.timegm(time.strptime(o["ts"], "%Y-%m-%dT%H:%M:%SZ")) <= fund_window_s]
        funded = sum(o["alpha"] for o in funding)
        if not e:
            status = "tx_not_found"
        elif recipient in internal:
            status = "to_vanta_wallet"
        elif signer == reserve:
            status = "signed_by_reserve"
        elif alpha is not None and funded >= alpha * fund_tol:
            status = "verified"
        else:
            status = "funded_elsewhere"
        last = funding[-1] if funding else None
        rows.append({
            "ts": p["ts"], "amount_usd": p["amount_usd"], "subaccount_id": p["subaccount_id"], "tx_hash": p["tx_hash"],
            "tx_ts": tx_ts, "block_number": (e or {}).get("block_number"), "extrinsic_id": (e or {}).get("id"),
            "signer": signer, "recipient": recipient, "alpha": alpha,
            "reserve_funded_alpha": round(funded, 9) if funding else None,
            "funding_extrinsic_id": last["extrinsic_id"] if last else None, "funding_ts": last["ts"] if last else None,
            "status": status,
        })
    return sorted(rows, key=lambda r: (r["ts"], r["tx_hash"], r["subaccount_id"] or ""))


def parse_buyback(rows):
    out = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"], "extrinsic_id": d.get("extrinsic_id"),
        "direction": ("transfer_in" if d["action"] == "stake" else "transfer_out") if d.get("is_transfer")
        else ("buy" if d["action"] == "stake" else "sell"),
        "counterparty": d.get("transfer_address"), "hotkey": d["hotkey"], "alpha": rao(d["alpha"]),
        "tao_value": rao(d.get("amount")), "usd_value": num(d.get("usd")), "alpha_price_tao": num(d.get("alpha_price_in_tao")),
    } for d in rows]
    return sorted({(r["extrinsic_id"], r["hotkey"], r["direction"]): r for r in out}.values(),
                  key=lambda r: (r["block_number"], r["extrinsic_id"] or ""))


def parse_vanta_payouts(csv_text, payouts_since):
    rows = csv.DictReader(io.StringIO(csv_text))
    out = [{
        "ts": ts(d["date_paid"]), "amount_usd": num(d["amount_usd"]), "network": d.get("network") or None,
        "asset": d.get("asset") or None, "tx_hash": d["tx_hash"], "explorer_url": d.get("explorer_url") or None,
        "subaccount_id": d.get("subaccount_id") or None, "subaccount_url": d.get("subaccount_url") or None,
    } for d in rows
        # on-chain only: 'reference'/'withheld' rows have no tx hash and can't be verified
        if d.get("status") == "onchain" and d.get("tx_hash") and d["date_paid"][:10] >= payouts_since]
    return sorted({(r["tx_hash"], r["subaccount_id"], r["amount_usd"], r["ts"]): r for r in out}.values(),
                  key=lambda r: r["ts"])  # one tx can pay several subaccounts


def parse_payout_totals(payload, verify_url, synced_at=None):
    if not payload.get("ok"):
        raise RuntimeError(f"{verify_url}: ok=false")
    c, rails = payload.get("counters") or {}, {r.get("rail"): r.get("rewards") for r in payload.get("rails") or []}
    return [{
        "paid_to_date_usd": num(c.get("paid_to_date_usd")), "rewards": c.get("rewards"),
        "verifiable_rewards": c.get("verifiable_rewards"), "crypto_rewards": rails.get("crypto"),
        "bank_rewards": rails.get("bank"), "traders_paid": c.get("traders_paid"),
        "paying_since": ts(c["paying_since"]) if c.get("paying_since") else None,
        "generated_at": ts(payload["generated_at"]) if payload.get("generated_at") else None,
        "synced_at": synced_at or utc_now(),
    }]


def parse_eval_sales(payload, synced_at=None):
    d = payload.get("data") if payload.get("ok") else None
    sales = (d or {}).get("sales") or {}
    if not num(sales.get("netUsd")) or not sales.get("daily"):
        raise RuntimeError("transparency: no sales total or daily rows")
    now = synced_at or utc_now()
    daily = [{"day": r["date"][:10] + "T00:00:00Z", "usd": num(r.get("usd")), "card_usd": num(r.get("cardUsd")),
              "crypto_usd": num(r.get("cryptoUsd")), "sales": r.get("count")} for r in sales["daily"] if r.get("date")]
    by_size = [{"size_usd": num(r.get("sizeUsd")), "sales": r.get("count"), "usd": num(r.get("usd"))}
               for r in ((d.get("evaluations") or {}).get("bySize") or [])]
    totals = [{"net_usd": num(sales["netUsd"]), "card_net_usd": num(sales.get("cardNetUsd")),
               "crypto_usd": num(sales.get("cryptoUsd")), "sales": sales.get("count"),
               "last_30d_usd": num(sales.get("last30dUsd")), "since": d["sinceIso"][:10] + "T00:00:00Z" if d.get("sinceIso") else None,
               "as_of": ts(d["asOfIso"]) if d.get("asOfIso") else None, "synced_at": now}]
    return sorted(daily, key=lambda r: r["day"]), by_size, totals


def parse_reserve(account, tao_usd, wallet, netuid, synced_at=None):
    sn8 = [b for b in account.get("alpha_balances") or [] if b["netuid"] == netuid]
    alpha = sum(rao(b["balance"]) for b in sn8)
    alpha_tao = sum(rao(b["balance_as_tao"]) for b in sn8)
    free = rao(account.get("balance_free")) or 0.0
    return [{
        "ts": ts(account["timestamp"]), "block_number": account["block_number"], "wallet": wallet,
        "alpha_balance": alpha, "alpha_value_tao": alpha_tao, "alpha_price_tao": alpha_tao / alpha if alpha else None,
        "free_tao": free, "total_tao": alpha_tao + free, "tao_usd": tao_usd, "total_usd": (alpha_tao + free) * tao_usd,
        "synced_at": synced_at or utc_now(),
    }]


def parse_conviction(locks, tao_usd, treasury, synced_at=None):
    own = [d for d in locks if d.get("coldkey") == treasury]
    if len(own) != 1:
        return [], len(own)
    d = own[0]
    alpha, tao, conv = rao(d.get("amount_locked")), rao(d.get("amount_tao")), rao(d.get("conviction"))
    # The locked alpha stays in the treasury wallet's stake. This row is that slice, not a second balance.
    return [{
        "ts": ts(d.get("timestamp")), "block_number": d.get("block_number"),
        "coldkey": d["coldkey"], "hotkey": d.get("hotkey"),
        "alpha_locked": alpha, "tao_locked": tao, "conviction": conv,
        "perpetual": int(bool(d.get("perpetual"))),
        "is_owner_hotkey": int(bool(d.get("is_owner_hotkey"))),
        "is_owner_coldkey": int(bool(d.get("is_owner_coldkey"))),
        "tao_usd": tao_usd,
        "locked_usd": None if tao is None or tao_usd is None else tao * tao_usd,
        "synced_at": synced_at or utc_now(),
    }], 1


def parse_conviction_history(rows, treasury):
    out = [{
        "ts": ts(d.get("timestamp")), "block_number": d["block_number"],
        "coldkey": d["coldkey"], "hotkey": d.get("hotkey"),
        "alpha_locked": rao(d.get("amount_locked")), "tao_locked": rao(d.get("amount_tao")),
        "conviction": rao(d.get("conviction")),
        "perpetual": int(bool(d.get("perpetual"))),
        "is_owner_hotkey": int(bool(d.get("is_owner_hotkey"))),
        "is_owner_coldkey": int(bool(d.get("is_owner_coldkey"))),
    } for d in rows if d.get("coldkey") == treasury and d.get("amount_locked") not in (None, "")]
    return sorted({r["block_number"]: r for r in out}.values(), key=lambda r: r["block_number"])


def parse_treasury(account, tao_usd, wallet, netuid, synced_at=None):
    alphas = account.get("alpha_balances") or []
    sn8_tao = sum(rao(b["balance_as_tao"]) for b in alphas if b["netuid"] == netuid)
    free = rao(account.get("balance_free")) or 0.0
    alpha_tao = sum(rao(b["balance_as_tao"]) for b in alphas)  # all subnets
    total = free + alpha_tao
    return [{
        "ts": ts(account["timestamp"]), "block_number": account["block_number"], "wallet": wallet,
        "free_tao": free, "sn8_alpha_tao": sn8_tao, "other_alpha_tao": alpha_tao - sn8_tao, "total_tao": total,
        "tao_usd": tao_usd, "total_usd": total * tao_usd,
        "synced_at": synced_at or utc_now(),
    }]


def compute_funded_traders(collateral, eliminations, funded_buckets):
    """Subaccounts that ever held a funded account (docs/metrics.md): now in a FUNDED_BUCKETS bucket (/collateral/
    current-state record), or eliminated while in one (/eliminations bucket_at_elimination). A set of hotkeys, so an
    account found in both is counted once."""
    now = {hk for hk, recs in collateral["data"].items() if "_" in hk
           and any(isinstance(r, dict) and r.get("miner_bucket") in funded_buckets for r in recs or [])}
    gone = {e.get("hotkey") for e in eliminations.get("eliminations") or []
            if "_" in (e.get("hotkey") or "") and e.get("bucket_at_elimination") in funded_buckets}
    return len(now | gone)


def compute_network_snapshot(collateral, positions, now_ms, eliminations, funded_buckets, day_ms):
    """Aggregates only. total_traders = entity subaccounts (hotkeys '<entity>_<n>') with a collateral record,
    eliminated included (Vanta's "Traders Over Time"). volume_30d_usd = sum of |order value| (USD notional) over the
    30 days ending at the newest order in the tier-0 positions file (which withholds the last 24 h).
    funded_traders: see compute_funded_traders(); 0 when /eliminations is missing or empty (the caller then skips)."""
    traders = sum("_" in hk for hk in collateral["data"])
    funded = compute_funded_traders(collateral, eliminations, funded_buckets) if (eliminations or {}).get("eliminations") else 0
    orders = {o["order_uuid"]: o for m in positions.values() for p in m.get("positions") or [] for o in p.get("orders") or []
              if o.get("order_uuid") and o.get("processed_ms")}  # malformed orders are ignored, not fatal
    end = max((o["processed_ms"] for o in orders.values()), default=0)
    start = end - 30 * day_ms
    vol = sum(abs(o.get("value") or 0) for o in orders.values() if start < o["processed_ms"] <= end)
    iso = lambda ms: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))
    return [{"total_traders": traders, "funded_traders": funded, "volume_30d_usd": vol, "volume_window_start": iso(start),
             "volume_window_end": iso(end), "data_lag_hours": round((now_ms - end) / 3.6e6, 1), "synced_at": iso(now_ms)}]


def parse_hl_vault(payload, vault_address, synced_at=None):
    port = dict(payload.get("portfolio") or [])

    def last(period, key):
        h = (port.get(period) or {}).get(key) or []
        return (h[-1][0], num(h[-1][1])) if h else (None, None)

    as_of_ms, value = last("allTime", "accountValueHistory")
    if not value:
        raise RuntimeError("hyperliquid vault: no account value")
    return [{
        "vault_address": vault_address, "name": payload.get("name"), "leader": payload.get("leader"),
        "account_value_usd": value, "pnl_all_time_usd": last("allTime", "pnlHistory")[1],
        "pnl_30d_usd": last("month", "pnlHistory")[1], "pnl_7d_usd": last("week", "pnlHistory")[1],
        "pnl_24h_usd": last("day", "pnlHistory")[1], "volume_all_time_usd": num((port.get("allTime") or {}).get("vlm")),
        "leader_commission": num(payload.get("leaderCommission")), "leader_fraction": num(payload.get("leaderFraction")),
        "apr": num(payload.get("apr")), "is_closed": int(bool(payload.get("isClosed"))),
        "as_of": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(as_of_ms / 1000)),
        "synced_at": synced_at or utc_now(),
    }]


def parse_burns(cache):
    rows = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"], "extrinsic_id": d.get("extrinsic_id"),
        "hotkey": d["hotkey"], "coldkey": d["coldkey"], "alpha_burned": rao(d["amount"]),
        "tao_value": rao(d.get("tao_value")),
    } for d in cache.values()]
    return sorted(rows, key=lambda r: (r["block_number"], r["extrinsic_id"] or ""))


def build_history_row(snap, payouts, totals, reserve, treasury, network, conviction=None, synced_at=None):
    """1 row of today's headline numbers. Snapshot tables are overwritten daily; this row keeps them over time.

    conviction is the row this run accepted. A miss or a rejected move passes [] and the lock columns stay NULL.
    """
    s, r, t, n = snap[0], reserve[0], treasury[0], (network or [{}])[0]
    c0 = (conviction or [{}])[0]
    return {
        "synced_at": synced_at or utc_now(),
        "alpha_price_tao": s.get("alpha_price_tao"), "market_cap_tao": s.get("market_cap_tao"), "tao_usd": r.get("tao_usd"),
        "reserve_alpha": r.get("alpha_balance"), "reserve_sn8_usd": r.get("total_usd"),
        "treasury_tao": t.get("total_tao"), "treasury_usd": t.get("total_usd"),
        "onchain_payouts": len(payouts), "onchain_paid_usd": sum(p["amount_usd"] or 0 for p in payouts),
        "paid_all_rails_usd": totals[0].get("paid_to_date_usd"), "payouts_all_rails": totals[0].get("rewards"),
        "total_traders": n.get("total_traders"), "funded_traders": n.get("funded_traders"),  # NULL if the validator
        "volume_30d_usd": n.get("volume_30d_usd"),                                            # step was skipped
        "conviction_alpha": c0.get("alpha_locked"), "locked_usd": c0.get("locked_usd"),       # NULL if the lock was skipped
    }
