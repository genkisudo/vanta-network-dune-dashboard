#!/usr/bin/env python3
"""Publish the Vanta payouts dashboard to Dune with the `dune` CLI (idempotent).

Usage: python3 dune/publish.py [--dry-run] [query_key ...]   (keys limit SQL updates, e.g. kpis)

- Saved query per dune/<key>.sql. First run creates it; later runs `dune query update` the SQL.
- One table visualization per query and one dashboard, created only if missing.
- Dune IDs are stored in dune/ids.json, so reruns never duplicate. Commit/keep that file.
- Every CLI call is an API call against the free plan's rate limit: create-all = 7 calls,
  later SQL-only updates = 3 calls. Stops at the first error and saves IDs so far.
Needs DUNE_API_KEY (read from ../.env, which overrides the shell env, like sync_dune.py).
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
IDS = os.path.join(HERE, "ids.json")
GAP = 3.0  # seconds between Dune calls
DASHBOARD = "Vanta Trading Payouts & Reserve"
INTRO = ("# Vanta Trading payouts & on-chain reserve\n"
         "Bittensor SN8 alpha paid from the Vanta Trading reserve wallet "
         "`5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn` since 2026-06-01, internal Vanta wallets excluded. "
         "USD 'now' = alpha x current SN8 pool price x current TAO/USD. Source: Taostats API, synced by sync_dune.py.")


def cols(*names):
    return {"itemsPerPage": 25, "columns": [{"name": n, "title": t, "type": "normal", "alignContent": "left",
                                             "isHidden": False} for n, t in names]}


PAYOUT_COLS = cols(("ts", "Time (UTC)"), ("recipient", "Recipient"), ("alpha", "Alpha"), ("tao_value", "TAO"),
                   ("usd_at_payout", "USD at payout"), ("extrinsic_id", "Extrinsic"))
QUERIES = [  # (key, query name, viz name, viz options)
    ("kpis", "Vanta payouts KPIs + reserve", "Payout KPIs & reserve", cols(
        ("payouts", "Payouts"), ("recipients", "Recipients"), ("total_alpha", "Total α"), ("avg_alpha", "Avg α"),
        ("median_alpha", "Median α"), ("total_usd_now", "Total USD (now)"), ("avg_usd_now", "Avg USD (now)"),
        ("median_usd_now", "Median USD (now)"), ("reserve_alpha", "Reserve α"), ("reserve_usd", "Reserve USD"),
        ("reserve_as_of", "Reserve as of"))),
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
            if not q.get("viz_id"):
                q["viz_id"] = get_id(dune("viz", "create", "--query-id", str(q["query_id"]), "--name", viz_name,
                                          "--type", "table", "--options", json.dumps(opts), dry=dry),
                                     "visualization_id", "id")
                save()
                print(f"created viz {key} #{q['viz_id']}")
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
