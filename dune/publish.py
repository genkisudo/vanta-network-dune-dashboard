#!/usr/bin/env python3
"""Publish the Vanta payouts dashboard to Dune with the `dune` CLI (idempotent).

Usage: uv run python dune/publish.py [--dry-run] [--viz] [query_key | tiles ...]   (--viz also updates table columns, +1 call per query;
       --dashboard re-sends all widgets from dashboard.json, +1 call; --pull-dashboard saves the live layout, 1 call)
         (keys limit SQL updates, e.g. kpis)

- Saved query per dune/<key>.sql. First run creates it; later runs `dune query update` the SQL.
- One table visualization per query and one dashboard, created only if missing.
- Dune IDs are stored in dune/ids.json, so reruns never duplicate. Commit/keep that file.
- The dashboard layout (text widgets, widget order and positions) lives in dune/dashboard.json. Dune replaces ALL
  widgets on update, so edit that file, not the Dune UI. If you did edit on dune.com, run --pull-dashboard (1 call)
  first to save the live layout into dashboard.json before any --dashboard update.
- Every CLI call is an API call against the free plan's rate limit: create-all = 13 calls (incl. 3 counter tiles),
  later SQL-only updates = 4 calls. Stops at the first error and saves IDs so far.
Needs DUNE_API_KEY (read from ../.env, which overrides the shell env, like sync_dune.py).
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
IDS = os.path.join(HERE, "ids.json")
GAP = 10.0  # seconds between Dune calls (be gentle: free plan rate limits)
DASHBOARD = "Vanta Network"
LAYOUT = os.path.join(HERE, "dashboard.json")  # text widgets + every widget's position; the dashboard's source of truth


def cols(*names, hidden=()):
    """Table options. Every query column must be listed: unlisted ones show with their raw names.
    `hidden` columns stay in the query result but aren't displayed."""
    return {"itemsPerPage": 25, "columns": [
        {"name": n, "title": t, "type": "normal", "alignContent": "left", "isHidden": False} for n, t in names] + [
        {"name": n, "title": n, "type": "normal", "alignContent": "left", "isHidden": True} for n in hidden]}


PAYOUT_COLS = cols(("ts", "Paid (UTC)"), ("amount_usd", "USD"), ("network", "Network"), ("asset", "Asset"),
                   ("subaccount_id", "Subaccount"), ("explorer_url", "Transaction"), ("status", "Status"))
QUERIES = [  # (key, query name, viz name, viz options)
    ("kpis", "Payouts", "Payouts",  # no "KPI" wording on the dashboard
     cols(
        ("payouts", "Payouts"), ("subaccounts_paid", "Subaccounts paid"), ("total_usd", "On-chain paid (USD)"),
        ("paid_all_rails_usd", "All payouts incl. bank (USD, lifetime)"), ("payouts_all_rails", "Payouts incl. bank"),
        ("avg_usd", "Average (USD)"), ("median_usd", "Median (USD)"), ("largest_usd", "Largest (USD)"),
        ("last_30d_usd", "Last 30 days (USD)"),  ("last_payout", "Last payout (UTC)"), ("reserve_usd", "Reserve (USD)"),
        ("reserve_sn8_alpha", "Reserve SN8 α"), ("reserve_usdc", "Reserve USDC"), ("reserve_as_of", "Reserve as of (UTC)"),
        hidden=("first_payout", "bank_payouts", "paying_since", "reserve_sn8_usd", "alpha_price_tao", "tao_usd"))),
    ("network", "Vanta network: traders + 30-day volume", "Network: traders & 30-day volume", cols(
        ("total_traders", "Total traders (incl. eliminated)"), ("funded_traders", "Funded traders (ever, incl. eliminated)"),
        ("volume_30d_usd_bn", "30-day notional volume ($ billions)"),
        ("volume_window_start", "Volume from (UTC)"), ("volume_window_end", "Volume to (UTC)"),
        ("synced_at", "Synced (UTC)"), hidden=("volume_30d_usd", "data_lag_hours"))),
    ("buyback", "Vanta buyback wallet: received + deployed", "Buyback wallet", cols(
        ("received_usd", "Lifetime assets received (USD)"), ("deployed_alpha", "Alpha deployed"),
        ("deployed_usd", "Deployed (USD at settlement)"),
        ("received_alpha", "Alpha received"), ("buys", "Buys"), ("bought_usd", "Bought (USD)"),
        ("last_event", "Last event (UTC)"))),
    ("treasury", "Vanta treasury reserve", "Treasury reserve", cols(
        ("treasury_usd", "Treasury reserve (USD)"), ("total_tao", "Total TAO"), ("sn8_alpha_tao", "SN8 alpha (TAO value)"),
        ("other_alpha_tao", "Other alpha (TAO value)"), ("free_tao", "Free TAO"), ("tao_usd", "TAO/USD"),
        ("as_of", "As of (UTC)"))),
    ("conviction", "Vanta conviction lock", "Locked in conviction", cols(
        ("alpha_locked", "Alpha locked"), ("tao_locked", "TAO value"), ("locked_usd", "USD"),
        ("conviction", "Conviction"), ("perpetual", "Perpetual"), ("as_of", "As of (UTC)"))),
    ("hl_vault", "Vanta Hyperliquid vault", "Hyperliquid vault", cols(
        ("vault_value_usd", "Vault value (USD)"), ("pnl_all_time_usd", "PnL all time (USD)"),
        ("pnl_30d_usd", "PnL 30 days (USD)"), ("pnl_24h_usd", "PnL 24 h (USD)"),
        ("leader_commission_pct", "Leader commission (%)"),
        ("volume_all_time_usd", "Volume all time (USD)"), ("as_of", "As of (UTC)"))),
    ("top_payouts", "Vanta top 10 payouts", "Top 10 largest payouts", PAYOUT_COLS),
    ("last_payouts", "Vanta last 10 payouts", "Last 10 payouts", PAYOUT_COLS),
    ("payouts_weekly", "Vanta weekly on-chain payouts", "Payouts per week (USD)", {  # chart, not table (see viz_type)
        "globalSeriesType": "column", "sortX": True, "legend": {"enabled": True}, "series": {"stacking": None},
        "xAxis": {"title": {"text": "Week"}},
        "yAxis": [{"title": {"text": "Paid per week (USD)"}}, {"title": {"text": "Cumulative (USD)"}, "opposite": True}],
        "columnMapping": {"week": "x", "paid_usd": "y", "cumulative_usd": "y"},
        "seriesOptions": {  # black and white: black columns, grey line
            "paid_usd": {"type": "column", "yAxis": 0, "zIndex": 0, "name": "Paid per week", "color": "#111111"},
            "cumulative_usd": {"type": "line", "yAxis": 1, "zIndex": 1, "name": "Cumulative", "color": "#9E9E9E"}}}),
    ("verify_payouts", "Vanta payouts in USDC on Base", "Payouts in USDC on Base", cols(
        ("verified_payouts", "Payouts verified on Base"), ("verified_usd", "Verified (USD)"),
        ("verified_pct", "Verified (%)"), ("checked_through", "Checked through (UTC)"),
        hidden=("base_payouts",))),
    ("sn8_payouts", "Vanta SN8 payouts on Bittensor", "Payouts in SN8 on Bittensor", {**cols(
        ("ts", "Paid (UTC)"), ("amount_usd", "USD"), ("alpha", "SN8 α"), ("status", "Status"),
        ("subaccount_id", "Subaccount"), ("funding_tx", "From miner wallet (hop 1)"), ("payout_tx", "To trader (hop 2)"),
        hidden=("verified_usd", "verified_payouts", "sn8_payouts")), "itemsPerPage": 5}),
    ("eval_sales", "Vanta evaluation sales", "Evaluation sales", cols(
        ("net_usd", "Net sales (USD, lifetime)"), ("sales", "Evaluations sold"), ("card_net_usd", "Card, net (USD)"),
        ("crypto_usd", "Crypto (USD)"), ("last_30d_usd", "Last 30 days (USD)"), ("avg_sale_usd", "Average sale (USD)"),
        ("since", "Since"), ("as_of", "As of (UTC)"))),
    ("eval_sales_weekly", "Vanta weekly evaluation sales", "Evaluation sales per week (USD)", {  # stacked bar chart
        "globalSeriesType": "column", "sortX": True, "legend": {"enabled": True}, "series": {"stacking": "stack"},
        "xAxis": {"title": {"text": "Week"}},
        "yAxis": [{"title": {"text": "Sales per week (USD)"}}, {"title": {"text": "Cumulative (USD)"}, "opposite": True}],
        "columnMapping": {"week": "x", "card_usd": "y", "crypto_usd": "y", "cumulative_usd": "y"},
        "seriesOptions": {  # black and white, like the payouts chart
            "card_usd": {"type": "column", "yAxis": 0, "zIndex": 0, "name": "Card", "color": "#111111"},
            "crypto_usd": {"type": "column", "yAxis": 0, "zIndex": 0, "name": "Crypto", "color": "#9E9E9E"},
            "cumulative_usd": {"type": "line", "yAxis": 1, "zIndex": 1, "name": "Cumulative", "color": "#555555",
                               "stacking": None}}}),
    ("locks_burns", "Vanta SN8 token locks and burns", "SN8 Locks & Burns", cols(
        ("locked_and_burned_alpha", "Locked + Burned (α)"), ("increase_30d_alpha", "30d Δ (α)"),
        ("increase_30d_pct", "30d Δ (%)"), ("pct_of_max_supply", "% of 21M"),
        ("pct_of_total_alpha", "% minted"), ("alpha_locked", "Locked (α)"),
        ("alpha_burned", "Burned (α)"), ("locked_30d_delta", "Locked 30d Δ"),
        ("burned_30d", "Burned 30d"), ("locked_and_burned_usd", "Value (USD)"),
        ("as_of", "As of (UTC)"), hidden=("increase_30d_usd",))),
    ("locks_burns_monthly", "Vanta SN8 locked and burned over time", "SN8 Locked + Burned over time (α)", {
        "globalSeriesType": "area", "sortX": True, "legend": {"enabled": True}, "series": {"stacking": "stack"},
        "xAxis": {"title": {"text": "Month"}},
        "yAxis": [{"title": {"text": "SN8 α (cumulative)"}}],
        "columnMapping": {"month": "x", "locked_alpha": "y", "cumulative_burned_alpha": "y"},
        "seriesOptions": {
            "locked_alpha": {"type": "area", "yAxis": 0, "zIndex": 0, "name": "Locked in conviction", "color": "#111111"},
            "cumulative_burned_alpha": {"type": "area", "yAxis": 0, "zIndex": 1, "name": "Burned (cumulative)", "color": "#9E9E9E"}}}),
    ("burns_monthly", "Vanta SN8 monthly alpha burns", "SN8 Alpha Burned per month (α)", {
        "globalSeriesType": "column", "sortX": True, "legend": {"enabled": True}, "series": {"stacking": None},
        "xAxis": {"title": {"text": "Month"}},
        "yAxis": [{"title": {"text": "Burned per month (α)"}}, {"title": {"text": "Cumulative burned (α)"}, "opposite": True}],
        "columnMapping": {"month": "x", "burned_alpha": "y", "cumulative_burned_alpha": "y"},
        "seriesOptions": {
            "burned_alpha": {"type": "column", "yAxis": 0, "zIndex": 0, "name": "Burned per month", "color": "#111111"},
            "cumulative_burned_alpha": {"type": "line", "yAxis": 1, "zIndex": 1, "name": "Cumulative burned", "color": "#9E9E9E"}}}),
]


def viz_type(opts):
    """Chart options carry globalSeriesType; everything else in QUERIES is a table."""
    return "chart" if "globalSeriesType" in opts else "table"



def counter(col, label, prefix=""):
    """Counter (big-number tile) options, in the dune CLI's documented format."""
    return {"counterColName": col, "rowNumber": 1, "stringDecimal": 0, "stringPrefix": prefix, "stringSuffix": "",
            "counterLabel": label, "coloredPositiveValues": False, "coloredNegativeValues": False}


TILES = [  # (key in ids.json, query key it reads, viz name, counter options); reuse the queries above, no new SQL
    ("tile_total_paid_all", "kpis", "Total Payouts (incl. bank withdrawals)",
     counter("paid_all_rails_usd", "On-chain + bank, lifetime", "$")),
    ("tile_total_paid", "kpis", "Onchain Payouts (bank withdrawals excluded)",
     counter("total_usd", "On Base and Bittensor, from 2026-06-30", "$")),
    ("tile_reserve", "kpis", "On-chain reserve", counter("reserve_usd", "SN8 alpha + Base USDC", "$")),
    ("tile_buyback_received", "buyback", "Lifetime assets received",
     counter("received_usd", "Lifetime assets received", "$")),
    ("tile_buyback_deployed_usd", "buyback", "Alpha deployed (USD)",
     counter("deployed_usd", "Alpha deployed", "$")),
    ("tile_treasury", "treasury", "Treasury reserve",
     counter("treasury_usd", "TAO + alpha", "$")),
    ("tile_conviction", "conviction", "Locked in conviction",
     counter("locked_usd", "SN8 alpha locked by the owner wallet", "$")),
    ("tile_hl_value", "hl_vault", "HL vault value", counter("vault_value_usd", "Vanta Net Exposure Vault", "$")),
    ("tile_hl_pnl", "hl_vault", "HL vault PnL", counter("pnl_all_time_usd", "All time", "$")),
    ("tile_hl_commission", "hl_vault", "HL leader commission",
     {**counter("leader_commission_pct", "Share of depositor profits"), "stringSuffix": "%"}),
    ("tile_eval_sales", "eval_sales", "Evaluation sales",
     counter("net_usd", "Sales of evaluations, net, self-reported", "$")),
    ("tile_verified", "verify_payouts", "Payouts in USDC on Base",
     counter("verified_usd", "Base USDC ledger payouts matched to on-chain transfers", "$")),
    ("tile_sn8_verified", "sn8_payouts", "Payouts in SN8 on Bittensor",
     counter("verified_usd", "SN8 ledger payouts traced to Vanta's miner wallet", "$")),
    ("tile_traders", "network", "Total traders", counter("total_traders", "Incl. eliminated")),
    ("tile_funded", "network", "Funded traders",
     counter("funded_traders", "Ever funded, incl. eliminated")),
    ("tile_volume", "network", "30-day notional volume",
     dict(counter("volume_30d_usd_bn", "All orders, ~24 h delay", "$"), stringDecimal=2,
          stringSuffix="B")),
    ("tile_locked_burned", "locks_burns", "SN8 Locked + Burned",
     counter("locked_and_burned_usd", "Owner conviction lock + all SN8 burns (current price)", "$")),
    ("tile_locked_burned_30d", "locks_burns", "30-Day Increase",
     dict(counter("increase_30d_usd", "Rolling 30-day locked + burned α (current price)", "$"),
          coloredPositiveValues=True)),
    ("tile_pct_max_supply", "locks_burns", "% of 21M Max Supply",
     dict(counter("pct_of_max_supply", "Locked + burned vs. 21M cap (next halving ~Dec 2029)"),
          stringDecimal=2, stringSuffix="%")),
]

calls = [0]


def load_env():
    f = os.path.join(HERE, "..", ".env")
    if os.path.exists(f):
        with open(f) as fh:
            lines = fh.readlines()
        for line in lines:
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


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def load_layout():
    with open(LAYOUT, encoding="utf-8") as fh:
        return json.load(fh)


# Saved queries whose table viz is not placed on the dashboard. The data stays in the query and the
# uploaded table; the dashboard shows the query's tile instead. conviction: USD tile only.
DASHBOARD_TABLE_OMIT = {"conviction"}


def widgets(ids, layout):
    """Text and visualization widgets with positions, for dashboard create/update."""
    placed = {w["query"] for w in layout["visualization_widgets"]}
    missing = [k for k in [q[0] for q in QUERIES] + [t[0] for t in TILES]
               if k not in placed and k in ids and k not in DASHBOARD_TABLE_OMIT]  # new queries go below everything else
    bottom = max([w["position"]["row"] + w["position"]["size_y"]
                  for w in layout["text_widgets"] + layout["visualization_widgets"]] or [0])
    viz = [{"visualization_id": ids[w["query"]]["viz_id"], "position": w["position"]} for w in layout["visualization_widgets"]]
    viz += [{"visualization_id": ids[k]["viz_id"], "position": {"row": bottom + 8 * n, "col": 0, "size_x": 6, "size_y": 8}}
            for n, k in enumerate(missing)]
    return layout["text_widgets"], viz


def pull_layout(ids, dry):
    """Save the live dashboard's widgets (incl. edits made on dune.com) into dashboard.json."""
    d = dune("dashboard", "get", str(ids["dashboard_id"]), dry=dry)
    if dry:
        return
    viz2key = {v["viz_id"]: k for k, v in ids.items() if isinstance(v, dict) and "viz_id" in v}
    unknown = [w["visualization_id"] for w in d["visualization_widgets"] if w["visualization_id"] not in viz2key]
    if unknown:
        raise RuntimeError(f"dashboard has visualizations not in ids.json: {unknown}; add their queries first")
    pos = lambda w: (w["position"]["row"], w["position"]["col"])
    layout = {"text_widgets": [{"text": w["text"], "position": w["position"]} for w in sorted(d["text_widgets"], key=pos)],
              "visualization_widgets": [{"query": viz2key[w["visualization_id"]], "position": w["position"]}
                                        for w in sorted(d["visualization_widgets"], key=pos)]}
    with open(LAYOUT, "w", encoding="utf-8") as f:
        json.dump(layout, f, indent=2, ensure_ascii=False)
    print(f"saved live layout to {LAYOUT}")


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
    ids = read_json(IDS) if os.path.exists(IDS) else {}
    save = (lambda: None) if dry else (lambda: write_json(IDS, ids))
    try:
        only = [a for a in sys.argv[1:] if not a.startswith("--")]
        for key, name, viz_name, opts in QUERIES:
            if only and key not in only:
                continue
            with open(os.path.join(HERE, key + ".sql")) as fh:
                sql = fh.read()
            q = ids.setdefault(key, {})
            if q.get("query_id"):
                dune("query", "update", str(q["query_id"]), "--name", name, "--sql", sql, dry=dry)  # keeps the title in sync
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
                                          "--type", viz_type(opts), "--options", json.dumps(opts), dry=dry),
                                     "visualization_id", "id")
                save()
                print(f"created viz {key} #{q['viz_id']}")
        for key, qkey, viz_name, opts in TILES:  # big-number tiles on existing queries; `tiles` selects only these
            if only and key not in only and qkey not in only and "tiles" not in only:
                continue
            if not dry and not ids.get(qkey, {}).get("query_id"):  # dry run: a new query has id 0
                raise RuntimeError(f"tile {key} needs query {qkey}; publish it first")
            t = ids.setdefault(key, {})
            if t.get("viz_id") and "--viz" in sys.argv:
                dune("viz", "update", str(t["viz_id"]), "--name", viz_name, "--options", json.dumps(opts), dry=dry)
                print(f"updated tile {key} #{t['viz_id']}")
            elif not t.get("viz_id"):
                t["viz_id"] = get_id(dune("viz", "create", "--query-id", str(ids[qkey]["query_id"]), "--name", viz_name,
                                          "--type", "counter", "--options", json.dumps(opts), dry=dry),
                                     "visualization_id", "id")
                save()
                print(f"created tile {key} #{t['viz_id']}")
        if ids.get("dashboard_id") and "--pull-dashboard" in sys.argv:
            pull_layout(ids, dry)
        if ids.get("dashboard_id") and "--dashboard" in sys.argv:  # replaces ALL widgets: send everything from dashboard.json
            text, viz = widgets(ids, load_layout())
            dune("dashboard", "update", str(ids["dashboard_id"]), "--name", DASHBOARD,
                 "--text-widgets", json.dumps(text, ensure_ascii=False),
                 "--visualization-widgets", json.dumps(viz), dry=dry)
            print(f"updated dashboard #{ids['dashboard_id']}")
        if not ids.get("dashboard_id"):
            text, viz = widgets(ids, load_layout())
            res = dune("dashboard", "create", "--name", DASHBOARD,  # create can't set positions...
                       "--visualization-ids", ",".join(str(w["visualization_id"]) for w in viz), dry=dry)
            ids["dashboard_id"] = get_id(res, "dashboard_id", "id")
            for k in ("url", "dashboard_url"):
                if isinstance(res, dict) and res.get(k):
                    ids["dashboard_url"] = res[k]
            save()
            print(f"created dashboard #{ids['dashboard_id']} {ids.get('dashboard_url', '')}")
            dune("dashboard", "update", str(ids["dashboard_id"]), "--text-widgets",  # ...so place everything after
                 json.dumps(text, ensure_ascii=False), "--visualization-widgets", json.dumps(viz), dry=dry)
    finally:
        save()
        print(f"{calls[0]} Dune API calls")


if __name__ == "__main__":
    main()
