"""Step 6 of docs/dbt-duckdb-plan.md: upload the tables in DBT_TABLES to Dune from their dbt gold mart.

Runs in CI after the sync and the shadow comparison (both on the same machine). For each table in DBT_TABLES:
- no shadow_out/<table>.ndjson  -> the sync didn't publish it this run (aborted, failed fetch, sanity skip): the
  Dune table is left untouched, exactly as for a Python-sourced table;
- mart missing / unreadable / empty while Python had rows -> fall back to the Python rows (the shadow file), with a
  warning in the job summary, so a dbt problem never costs a day of data; the same if the mart fails
  sync_dune.sanity_check() against this run's Python rows (gate()), or with --python-rows (dbt build failed);
- otherwise -> the mart rows, uploaded with sync_dune.replace_table() (same schema, description, change detection).
Exit 1 if an upload fails, so the job shows it. Usage (repo root):
    DBT_TABLES=treasury_reserve uv run python dbt/scripts/upload_marts.py --db dbt/prod.duckdb --shadow shadow_out
"""
import argparse, datetime as dt, decimal, json, logging, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import sync_dune as s  # noqa: E402

log = logging.getLogger("upload_marts")


def to_json(v):
    """A mart value as sync_dune would send it: UTC timestamps as YYYY-MM-DDTHH:MM:SSZ, decimals as floats."""
    if isinstance(v, dt.datetime):
        if v.tzinfo is not None:
            v = v.astimezone(dt.timezone.utc)
        return v.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def read_mart(db, table, schema):
    """Mart rows in schema column order. Raises on any problem (missing duckdb, file, table or column)."""
    import duckdb  # lazy: the Python-rows fallback must work without it
    con = duckdb.connect(db, read_only=True)
    try:
        cols = [c["name"] for c in schema]
        cur = con.execute(f'select {", ".join(chr(34) + c + chr(34) for c in cols)} from gold.{table}')
        return [{c: to_json(v) for c, v in zip(cols, r, strict=True)} for r in cur.fetchall()]
    finally:
        con.close()


def read_shadow(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f.read().splitlines() if line.strip()]


def summary(text, level=logging.WARNING):
    log.log(level, "%s", text)
    alerts = os.environ.get("ALERTS_FILE") if level >= logging.WARNING else None
    for path in (os.environ.get("GITHUB_STEP_SUMMARY"), alerts):
        if path:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text + "\n\n")


def _one(*keys):
    def extract(r):
        if len(r) != 1:
            raise ValueError(f"expected 1 row, got {len(r)}")
        return {k: r[0].get(c) for k, c in keys}
    return extract


# Headline numbers per table (all 17 TABLES), in sync_dune.baseline_row() terms, so gate() checks every mart.
HEADLINES = {
    "vanta_payouts": lambda r: {"payout_rows": len(r), "onchain_paid_usd": sum(x.get("amount_usd") or 0 for x in r)},
    "vanta_payout_totals": _one(("paid_to_date_usd",) * 2, ("traders_paid",) * 2, ("verifiable_rewards",) * 2),
    "taostats_sn8_alpha_burns": lambda r: {"burns_rows": len(r)},
    "vanta_reserve_outflows": lambda r: {"outflows_rows": len(r)},
    "vanta_buyback_events": lambda r: {"buyback_rows": len(r)},
    "taostats_sn8_pool_history": lambda r: {"pool_history_rows": len(r)},
    "vanta_reserve_snapshot": _one(("reserve_alpha", "alpha_balance"), ("tao_usd",) * 2),
    "treasury_reserve": _one(("treasury_tao", "total_tao")),
    "vanta_conviction_snapshot": _one(("conviction_alpha", "alpha_locked")),
    "vanta_conviction_history": lambda r: {"conviction_history_rows": len(r)},
    "taostats_sn8_snapshot": _one(("alpha_price_tao",) * 2),
    "vanta_network_snapshot": _one(("total_traders",) * 2, ("funded_traders",) * 2, ("volume_30d_usd",) * 2),
    "hl_vault_snapshot": _one(("account_value_usd",) * 2),
    "vanta_sn8_payout_verification": lambda r: {
        "sn8_verify_rows": len(r),
        "excluded_payout_rows": sum(1 for x in r if x.get("status") == "to_vanta_wallet"),
    },
    "vanta_eval_sales_daily": lambda r: {
        "eval_daily_rows": len(r),
        "eval_daily_usd": sum(x.get("usd") or 0 for x in r),
    },
    "vanta_eval_sales_by_size": lambda r: {
        "eval_by_size_rows": len(r),
        "eval_by_size_usd": sum(x.get("usd") or 0 for x in r),
    },
    "vanta_eval_sales_totals": _one(("eval_net_usd", "net_usd"), ("eval_sales", "sales")),
}


def _extra_mart_checks(cur, py):
    """Sanity checks for the 6 optional/non-core marts not covered by sync_dune.sanity_check()."""
    bad = []
    for k in ("sn8_verify_rows", "eval_daily_rows", "eval_by_size_rows"):
        c, p = cur.get(k), py.get(k)
        if c is not None and p and c < p * (1 - s.SANITY_MAX_ROW_DROP):
            bad.append(f"{k} dropped more than {s.SANITY_MAX_ROW_DROP:.0%}: {p:,} -> {c:,}")
    for k in ("eval_net_usd", "eval_daily_usd", "eval_by_size_usd"):
        c, p = cur.get(k), py.get(k)
        if c is not None and p is not None and abs(c - p) > s.SANITY_TOL_USD:
            bad.append(f"{k} differs from Python rows: ${p:,.2f} -> ${c:,.2f}")
    c, p = cur.get("eval_sales"), py.get("eval_sales")
    if c is not None and p is not None and c != p:
        bad.append(f"eval_sales differs from Python rows: {p:,} -> {c:,}")
    for k in ("account_value_usd", "total_traders", "funded_traders", "volume_30d_usd"):
        c, p = cur.get(k), py.get(k)
        if c is not None and p and abs(c / p - 1) > s.SANITY_MAX_MOVE:
            bad.append(f"{k} moved {c / p - 1:+.0%} vs Python rows ({p:,.6g} -> {c:,.6g})")
    return bad


def gate(table, mart_rows, shadow_dir):
    """Reasons to refuse the mart (empty = fine): sanity_check() of the mart's headline numbers against this run's
    Python rows, which already passed it (last_good.json has moved to this run by now, so it can't be the baseline)."""
    if table not in HEADLINES or not mart_rows:
        return []
    py = {}
    for t, f in HEADLINES.items():
        p = os.path.join(shadow_dir, t + ".ndjson")
        rows = read_shadow(p) if os.path.exists(p) else []
        if rows:
            py.update(f(rows))
    cur = {**py, **HEADLINES[table](mart_rows)}
    if "payout_rows" not in cur:  # cross-source checks need the payout ledger; without it, day-on-day rules only
        cur.update(payout_rows=0, verifiable_rewards=None, paid_to_date_usd=None)
    bad = s.sanity_check(cur, py)
    if msg := s.conviction_move(cur, py):  # not in MOVES: a wild lock refuses the mart, it does not abort the sync
        bad.append(msg)
    if msg := s.conviction_history_check(cur, py):  # not in APPEND_ROWS: a truncated history refuses the mart
        bad.append(msg)
    bad.extend(_extra_mart_checks(cur, py))
    return bad


def dbt_mart_failures(target_dir):
    """Map mart name -> list of failure reasons from dbt's run_results.json + manifest.json.
    Returns None if either file is missing, unreadable, or malformed (caller falls back all marts if build failed)."""
    try:
        with open(os.path.join(target_dir, "run_results.json"), encoding="utf-8") as f:
            run_results = json.load(f)
        with open(os.path.join(target_dir, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(run_results, dict) or not isinstance(run_results.get("results"), list):
        return None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("nodes"), dict):
        return None
    nodes = manifest["nodes"]
    model_names = {uid: (n.get("name") or uid.split(".")[-1])
                   for uid, n in nodes.items() if uid.startswith("model.") and isinstance(n, dict)}
    failures = {}
    for r in run_results["results"]:
        if not isinstance(r, dict):
            continue
        uid, status = r.get("unique_id", ""), r.get("status")
        if uid.startswith("model.") and status != "success":
            name = model_names.get(uid, uid.split(".")[-1])
            failures.setdefault(name, []).append(f"model {status}")
        elif uid.startswith("test.") and status not in ("pass", "warn"):
            node = nodes.get(uid) if isinstance(nodes.get(uid), dict) else {}
            deps = (node.get("depends_on") or {}).get("nodes") or []
            test_name = node.get("name") or uid
            for dep in deps:
                if dep.startswith("model."):
                    name = model_names.get(dep, dep.split(".")[-1])
                    failures.setdefault(name, []).append(f"test {status}: {test_name}")
    return failures


def upload(table, db, shadow_dir, python_only=False, dbt_failed_reasons=None):
    """-> 'mart' | 'python' | 'skipped'. Raises if the Dune upload fails."""
    desc, schema = s.TABLES[table]
    path = os.path.join(shadow_dir, table + ".ndjson")
    if not os.path.exists(path):
        log.info("%s: not published by the sync this run, left untouched on Dune", table)
        return "skipped"
    try:
        if python_only:
            raise RuntimeError("dbt build failed this run")
        if dbt_failed_reasons:
            raise RuntimeError("dbt build failed for mart: " + "; ".join(dbt_failed_reasons))
        rows, source = read_mart(db, table, schema), "mart"
        if not rows and read_shadow(path):
            raise RuntimeError("mart is empty but the sync had rows")
        bad = gate(table, rows, shadow_dir)
        if bad:
            raise RuntimeError("sanity check vs the Python rows failed: " + "; ".join(bad))
    except Exception as e:
        summary(f"**{table}**: dbt mart unusable ({str(e).splitlines()[0][:200]}); uploaded the Python rows instead.")
        rows, source = read_shadow(path), "python"
    s.replace_table(table, desc, schema, rows, shadow=False)
    log.info("%s: uploaded %d rows from the %s", table, len(rows), source)
    return source


def resolve_build_failures(target_dir, python_only=False, build_failed=False):
    """-> (python_only, mart_failures). If dbt artifacts are missing/invalid when build_failed=True, falls back all."""
    if python_only:
        return True, {}
    parsed = dbt_mart_failures(target_dir)
    if parsed is None:
        if build_failed:
            log.warning("DBT_BUILD_FAILED=1 and dbt artifacts in %s are missing/invalid; falling back all tables to Python rows", target_dir)
            return True, {}
        return False, {}
    for m, reasons in sorted(parsed.items()):
        log.warning("dbt failure for %s: %s", m, "; ".join(reasons))
    return False, parsed


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--shadow", required=True)
    ap.add_argument("--target-dir", default=os.environ.get("DBT_TARGET_DIR", "dbt/target"),
                    help="dbt target dir containing run_results.json and manifest.json")
    ap.add_argument("--python-rows", action="store_true", help="force Python rows for every table")
    args = ap.parse_args()
    s.load_dotenv()
    try:
        tables = s.dbt_tables()
    except ValueError as e:
        log.error("%s", e)
        return 2
    if not tables:
        log.info("DBT_TABLES is empty: nothing to do")
        return 0
    if not os.environ.get("DUNE_API_KEY"):
        log.error("missing env var DUNE_API_KEY")
        return 2
    python_only, mart_failures = resolve_build_failures(
        args.target_dir, python_only=args.python_rows, build_failed=os.environ.get("DBT_BUILD_FAILED") == "1")
    done, failed = {}, []
    for t in sorted(tables):
        try:
            done[t] = upload(t, args.db, args.shadow, python_only=python_only, dbt_failed_reasons=mart_failures.get(t))
        except Exception as e:
            log.exception("%s: upload failed", t)
            summary(f"**{t}**: Dune upload failed ({e}). The table may be empty until the next run.")
            failed.append(t)
    summary("### Tables uploaded from dbt\n\n" + "\n".join(f"- `{t}`: {src}" for t, src in done.items())
            + "".join(f"\n- `{t}`: **failed**" for t in failed), level=logging.INFO)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
