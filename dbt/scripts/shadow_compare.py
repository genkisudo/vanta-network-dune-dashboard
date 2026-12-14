"""Shadow comparison: do the dbt gold marts give exactly the rows sync_dune.py sent to Dune in the same run?

Reads shadow_out/<table>.ndjson (written by replace_table(), byte-identical to the upload) and the gold schema of
the dbt DuckDB file. Compares column names, row counts and every row (as a multiset; numbers to 9 significant
digits, timestamps to the second). `synced_at` is skipped: it's the fetch time, a few seconds apart.
Writes a Markdown report to stdout and to $GITHUB_STEP_SUMMARY. Warn-only: exit 0 unless --strict.
No network, no Dune. Usage: uv run python dbt/scripts/shadow_compare.py --db dbt/prod.duckdb --shadow shadow_out
"""
import argparse, datetime as dt, json, os, sys
from collections import Counter

import duckdb

# Every Dune table sync_dune.py fully replaces (vanta_daily_history is append-only and rebuilt from GCS instead).
TABLES = ["taostats_sn8_snapshot", "taostats_sn8_pool_history", "taostats_sn8_alpha_burns", "vanta_payouts",
          "vanta_payout_totals", "vanta_reserve_outflows", "vanta_buyback_events", "vanta_reserve_snapshot",
          "treasury_reserve", "vanta_conviction_snapshot", "vanta_conviction_history", "vanta_network_snapshot",
          "hl_vault_snapshot", "vanta_sn8_payout_verification", "vanta_eval_sales_daily", "vanta_eval_sales_by_size",
          "vanta_eval_sales_totals"]
IGNORE = {"synced_at"}


def norm(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(f"{float(v):.9g}")
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%dT%H:%M:%SZ")
    if hasattr(v, "is_finite"):  # Decimal
        return float(f"{float(v):.9g}")
    return str(v)


def compare(con, shadow_dir, table):
    """-> (status, detail). status: match | mismatch | n/a"""
    path = os.path.join(shadow_dir, table + ".ndjson")
    try:
        cur = con.execute(f"select * from gold.{table}")
        cols = [d[0] for d in cur.description]
        mart = [dict(zip(cols, r)) for r in cur.fetchall()]
    except duckdb.Error as e:
        mart, cols = None, []
        if not os.path.exists(path):
            return "n/a", "not uploaded this run and mart not built"
        return "mismatch", f"mart not built: {str(e).splitlines()[0][:150]}"
    if not os.path.exists(path):
        return ("match", "not uploaded this run, mart empty too") if not mart else \
            ("mismatch", f"not uploaded this run, but the mart has {len(mart)} rows")
    with open(path, encoding="utf-8") as f:
        sent = [json.loads(line) for line in f.read().splitlines() if line.strip()]
    sent_cols = list(sent[0]) if sent else cols
    if set(sent_cols) != set(cols):
        return "mismatch", f"columns differ: only uploaded {sorted(set(sent_cols) - set(cols))}, only mart {sorted(set(cols) - set(sent_cols))}"
    keep = [c for c in sent_cols if c not in IGNORE]
    a = Counter(tuple(norm(r.get(c)) for c in keep) for r in sent)
    b = Counter(tuple(norm(r.get(c)) for c in keep) for r in mart)
    if len(sent) != len(mart):
        return "mismatch", f"rows: uploaded {len(sent)}, mart {len(mart)}"
    if a != b:
        only_a, only_b = list((a - b).elements()), list((b - a).elements())
        ex = next(iter(only_a), None), next(iter(only_b), None)
        diff = [f"{c}: {x!r} vs {y!r}" for c, x, y in zip(keep, *ex) if x != y] if all(ex) else []
        return "mismatch", f"{len(only_a)} of {len(sent)} rows differ" + (f" (e.g. {'; '.join(diff[:3])})" if diff else "")
    return "match", f"{len(sent)} rows identical"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--shadow", required=True)
    ap.add_argument("--strict", action="store_true", help="exit 1 on any mismatch")
    args = ap.parse_args()
    con = duckdb.connect(args.db, read_only=True)
    res = [(t, *compare(con, args.shadow, t)) for t in TABLES]
    bad = [r for r in res if r[1] == "mismatch"]
    icon = {"match": "✅", "mismatch": "⚠️", "n/a": "➖"}
    lines = [f"### dbt shadow comparison: {len(res) - len(bad)}/{len(res)} tables match" + (" (warn only)" if bad else ""), "",
             "| Table | | Detail |", "|---|---|---|"] + [f"| `{t}` | {icon[s]} | {d} |" for t, s, d in res]
    report = "\n".join(lines) + "\n"
    print(report)
    for path in (os.environ.get("GITHUB_STEP_SUMMARY"), os.environ.get("ALERTS_FILE") if bad else None):
        if path:  # a mismatch also goes to ALERTS_FILE -> "Sync alert" issue
            with open(path, "a", encoding="utf-8") as f:
                f.write(report)
    return 1 if (bad and args.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
