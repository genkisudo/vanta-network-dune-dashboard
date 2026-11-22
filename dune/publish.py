#!/usr/bin/env python3
"""Publish the Vanta payouts dashboard to Dune with the `dune` CLI (idempotent).

Usage: python3 dune/publish.py [--dry-run] [--viz] [query_key ...]   (--viz also updates table columns, +1 call per query;
       --dashboard re-sends the intro text + all widgets, +1 call)
         (keys limit SQL updates, e.g. kpis)

- Saved query per dune/<key>.sql. First run creates it; later runs `dune query update` the SQL.
- One table visualization per query and one dashboard, created only if missing.
- Dune IDs are stored in dune/ids.json, so reruns never duplicate. Commit/keep that file.
- Every CLI call is an API call against the free plan's rate limit: create-all = 9 calls,
  later SQL-only updates = 4 calls. Stops at the first error and saves IDs so far.
Needs DUNE_API_KEY (read from ../.env, which overrides the shell env, like sync_dune.py).
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
IDS = os.path.join(HERE, "ids.json")
GAP = 10.0  # seconds between Dune calls (be gentle: free plan rate limits)
DASHBOARD = "Vanta Trading Payouts & Reserve"
INTRO = ("# Vanta Trading payouts & on-chain reserve\n"
         "On-chain trader payouts since 2026-06-01 from Vanta's public ledger (vantatrading.io/verify.json): USDC on Base "
         "and SN8 on Bittensor. Bank payouts are not included. Reserve = SN8 alpha in the reserve wallet "
         "`5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn` (alpha x pool price x TAO/USD, Taostats) + USDC in the Base "
         "payout wallet `0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3`. Network totals (traders incl. eliminated, 30-day "
         "trading volume) come from the Vanta validator API, with a ~24 h data delay on volume. Synced daily by sync_dune.py.")


def cols(*names, hidden=()):
    """Table options. Every query column must be listed: unlisted ones show with their raw names.
    `hidden` columns stay in the query result but aren't displayed."""
    return {"itemsPerPage": 25, "columns": [
        {"name": n, "title": t, "type": "normal", "alignContent": "left", "isHidden": False} for n, t in names] + [
        {"name": n, "title": n, "type": "normal", "alignContent": "left", "isHidden": True} for n in hidden]}


PAYOUT_COLS = cols(("ts", "Paid (UTC)"), ("amount_usd", "USD"), ("network", "Network"), ("asset", "Asset"),
                   ("subaccount_id", "Subaccount"), ("explorer_url", "Transaction"), ("status", "Status"))
QUERIES = [  # (key, query name, viz name, viz options)
    ("kpis", "Vanta payouts KPIs + reserve", "Payout KPIs & reserve", cols(
        ("payouts", "Payouts"), ("subaccounts_paid", "Subaccounts paid"), ("total_usd", "Total paid (USD)"),
        ("avg_usd", "Average (USD)"), ("median_usd", "Median (USD)"), ("largest_usd", "Largest (USD)"),
        ("last_30d_usd", "Last 30 days (USD)"), ("last_payout", "Last payout (UTC)"), ("reserve_usd", "Reserve (USD)"),
        ("reserve_sn8_alpha", "Reserve SN8 α"), ("reserve_usdc", "Reserve USDC"), ("reserve_as_of", "Reserve as of (UTC)"),
        hidden=("first_payout", "reserve_sn8_usd", "alpha_price_tao", "tao_usd"))),
    ("network", "Vanta network: traders + 30-day volume", "Network: traders & 30-day volume", cols(
        ("total_traders", "Total traders (incl. eliminated)"), ("volume_30d_usd_bn", "30-day volume (USD bn)"),
        ("volume_window_start", "Volume from (UTC)"), ("volume_window_end", "Volume to (UTC)"),
        ("synced_at", "Synced (UTC)"), hidden=("volume_30d_usd", "data_lag_hours"))),
    ("top_payouts", "Vanta top 10 payouts", "Top 10 largest payouts", PAYOUT_COLS),
    ("last_payouts", "Vanta last 10 payouts", "Last 10 payouts", PAYOUT_COLS),
]

calls = [0]


def load_env():
    f = os.path.join(HERE, "..", ".env")
    if os.path.exists(f):
        for line in open(f):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")


def dune(*args, dry=False):
    cmd = ["dune", *args, "-o", "json"]
    if dry:
        print("DRY:", " ".join(a if len(a) < 60 else a[:57] + "..." for a in cmd))
        return {"id": 0}
    if calls[0]:
        time.sleep(GAP)
    calls[0] += 1
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"dune {args[0]} {args[1]} failed: {(r.stderr or r.stdout).strip()[:400]}")
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"raw": r.stdout}


def get_id(res, *keys):
    for k in keys:
        if isinstance(res, dict) and res.get(k) is not None:
            return int(res[k])
    m = re.search(r"\b(\d{4,})\b", json.dumps(res))  # fallback: first long number in the output
    if not m:
        raise RuntimeError(f"no id in Dune response: {json.dumps(res)[:300]}")
    return int(m.group(1))


def main():
    dry = "--dry-run" in sys.argv
    load_env()
    if not dry and not os.environ.get("DUNE_API_KEY"):
        sys.exit("missing DUNE_API_KEY")
    ids = json.load(open(IDS)) if os.path.exists(IDS) else {}
    save = (lambda: None) if dry else (lambda: json.dump(ids, open(IDS, "w"), indent=2))
    try:
        only = [a for a in sys.argv[1:] if not a.startswith("--")]
        for key, name, viz_name, opts in QUERIES:
            if only and key not in only:
                continue
            sql = open(os.path.join(HERE, key + ".sql")).read()
            q = ids.setdefault(key, {})
            if q.get("query_id"):
                dune("query", "update", str(q["query_id"]), "--sql", sql, dry=dry)
                print(f"updated query {key} #{q['query_id']}")
            else:
                q["query_id"] = get_id(dune("query", "create", "--name", name, "--sql", sql, dry=dry), "query_id", "id")
                save()
                print(f"created query {key} #{q['query_id']}")
            if q.get("viz_id") and "--viz" in sys.argv:
                dune("viz", "update", str(q["viz_id"]), "--name", viz_name, "--options", json.dumps(opts), dry=dry)
                print(f"updated viz {key} #{q['viz_id']}")
            elif not q.get("viz_id"):
                q["viz_id"] = get_id(dune("viz", "create", "--query-id", str(q["query_id"]), "--name", viz_name,
                                          "--type", "table", "--options", json.dumps(opts), dry=dry),
                                     "visualization_id", "id")
                save()
                print(f"created viz {key} #{q['viz_id']}")
        if ids.get("dashboard_id") and "--dashboard" in sys.argv:  # replaces ALL widgets, so send text + every viz
            dune("dashboard", "update", str(ids["dashboard_id"]), "--columns-per-row", "1",
                 "--text-widgets", json.dumps([{"text": INTRO}]),
                 "--visualization-widgets", json.dumps([{"visualization_id": ids[k]["viz_id"]} for k, *_ in QUERIES]),
                 dry=dry)
            print(f"updated dashboard #{ids['dashboard_id']}")
        if not ids.get("dashboard_id"):
            res = dune("dashboard", "create", "--name", DASHBOARD, "--columns-per-row", "1",
                       "--text-widgets", json.dumps([{"text": INTRO}]),
                       "--visualization-ids", ",".join(str(ids[k]["viz_id"]) for k, *_ in QUERIES), dry=dry)
            ids["dashboard_id"] = get_id(res, "dashboard_id", "id")
            for k in ("url", "dashboard_url"):
                if isinstance(res, dict) and res.get(k):
                    ids["dashboard_url"] = res[k]
            save()
            print(f"created dashboard #{ids['dashboard_id']} {ids.get('dashboard_url', '')}")
    finally:
        save()
        print(f"{calls[0]} Dune API calls")


if __name__ == "__main__":
    main()
