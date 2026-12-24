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


CORE_TABLES = (
    "taostats_sn8_snapshot", "taostats_sn8_pool_history", "taostats_sn8_alpha_burns",
    "vanta_payouts", "vanta_payout_totals", "vanta_reserve_outflows",
    "vanta_buyback_events", "vanta_reserve_snapshot", "treasury_reserve",
)
EVAL_TABLES = ("vanta_eval_sales_daily", "vanta_eval_sales_by_size", "vanta_eval_sales_totals")


def _read_optional_mart(db, table, mart_failures):
    if reasons := mart_failures.get(table):
        msg = "; ".join(reasons)
        log.warning("%s: dbt failure (%s), leaving table untouched", table, msg)
        s.write_step_summary(msg, heading=f"{table} skipped (dbt build failure)", table=table)
        return []
    try:
        return read_mart(db, table, s.TABLES[table][1])
    except Exception as e:
        log.warning("%s: unreadable mart (%s), leaving table untouched", table, e)
        s.write_step_summary(str(e), heading=f"{table} skipped (unreadable mart)", table=table)
        return []


def run_standalone(db, target_dir, dry=False, build_failed=False):
    """Dbt-only pipeline: read gold marts from DuckDB, run sanity/freshness checks against state/last_good.json,
    upload to Dune, append vanta_daily_history, and update baseline. No shadow_out/ or Python row transforms."""
    parsed = dbt_mart_failures(target_dir)
    if parsed is None:
        if build_failed:
            msg = f"DBT_BUILD_FAILED=1 and dbt artifacts in {target_dir} are missing/invalid"
            s.write_step_summary(msg, heading="Sync aborted: dbt build failed", table="all tables")
            log.error(msg)
            return 1
        mart_failures = {}
    else:
        mart_failures = parsed
        for m, reasons in sorted(mart_failures.items()):
            log.warning("dbt failure for %s: %s", m, "; ".join(reasons))

    if core_bad := [f"{t} ({'; '.join(mart_failures[t])})" for t in CORE_TABLES if t in mart_failures]:
        msg = "core dbt mart(s) failed: " + "; ".join(core_bad)
        s.write_step_summary(msg, heading="Sync aborted: core dbt mart failed", table="all tables")
        log.error(msg)
        return 1

    try:
        marts = {t: read_mart(db, t, s.TABLES[t][1]) for t in CORE_TABLES}
    except Exception as e:
        s.write_step_summary(str(e), heading="Sync aborted: unreadable core mart", table="all tables")
        log.error("unreadable core mart: %s", e)
        return 1

    snap, hist, burns = marts["taostats_sn8_snapshot"], marts["taostats_sn8_pool_history"], marts["taostats_sn8_alpha_burns"]
    payouts, totals, outflows = marts["vanta_payouts"], marts["vanta_payout_totals"], marts["vanta_reserve_outflows"]
    buyback, reserve, treasury = marts["vanta_buyback_events"], marts["vanta_reserve_snapshot"], marts["treasury_reserve"]

    if not snap or not hist or not burns or not payouts or not outflows or not reserve or not reserve[0].get("alpha_balance") \
            or not buyback or not treasury or not treasury[0].get("total_tao") or not totals or not totals[0].get("paid_to_date_usd"):
        msg = "empty core gold mart(s); refusing to clear Dune tables"
        s.write_step_summary(msg, heading="Sync aborted: empty core mart", table="all tables")
        log.error(msg)
        return 1

    conviction = _read_optional_mart(db, "vanta_conviction_snapshot", mart_failures)
    conviction_history = _read_optional_mart(db, "vanta_conviction_history", mart_failures)
    network = _read_optional_mart(db, "vanta_network_snapshot", mart_failures) or None
    hl_vault = _read_optional_mart(db, "hl_vault_snapshot", mart_failures) or None
    sn8_verify = _read_optional_mart(db, "vanta_sn8_payout_verification", mart_failures) or None
    if any(t in mart_failures for t in EVAL_TABLES):
        bad_eval = "; ".join(f"{t}: {', '.join(mart_failures[t])}" for t in EVAL_TABLES if t in mart_failures)
        s.write_step_summary(bad_eval, heading="Evaluation sales tables skipped (dbt build failure)", table="vanta_eval_sales_*")
        eval_sales = None
    else:
        edaily = _read_optional_mart(db, "vanta_eval_sales_daily", mart_failures)
        esize = _read_optional_mart(db, "vanta_eval_sales_by_size", mart_failures)
        etotals = _read_optional_mart(db, "vanta_eval_sales_totals", mart_failures)
        eval_sales = (edaily, esize, etotals) if (edaily and etotals) else None

    excluded_payout_rows = sum(1 for r in (sn8_verify or []) if s.payout_excluded(r))
    override = os.environ.get("SANITY_OVERRIDE") == "1"
    last = s.load_baseline(alert=not dry)
    cur = s.baseline_row(snap, hist, burns, payouts, totals, outflows, reserve, buyback, treasury, eval_sales, conviction,
                         excluded_payout_rows=excluded_payout_rows, conviction_history=conviction_history)
    if eval_sales and (bad := s.eval_sales_check(eval_sales, last)):
        log.warning("sanity: %s", "; ".join(bad))
        if not override:
            s.write_step_summary("; ".join(bad), heading="Evaluation sales tables skipped (sanity check)", table="vanta_eval_sales_*")
            eval_sales, cur["eval_net_usd"], cur["eval_sales"] = None, None, None
    if msg := s.conviction_move(cur, last):
        log.warning("sanity: %s", msg)
        if not override:
            s.write_step_summary(msg + ". Set SANITY_OVERRIDE=1 for one manual run if the change is real.",
                                 heading="Conviction table skipped (sanity check)", table="vanta_conviction_snapshot")
            conviction, cur["conviction_alpha"] = [], None
    if msg := s.conviction_history_check(cur, last):
        log.warning("sanity: %s", msg)
        if not override:
            s.write_step_summary(msg + ". Set SANITY_OVERRIDE=1 for one manual run if the change is real.",
                                 heading="Conviction history table skipped (sanity check)", table="vanta_conviction_history")
            conviction_history, cur["conviction_history_rows"] = [], None
    if bad := s.sanity_check(cur, last):
        msg = "; ".join(bad)
        if not override:
            s.write_step_summary(msg + ". Set SANITY_OVERRIDE=1 for one manual run if the change is real.",
                                 heading="Sync aborted: sanity check failed", table="all tables")
            log.error("sanity check failed, refusing to clear Dune tables: %s", msg)
            return 1
        log.warning("sanity: SANITY_OVERRIDE=1, continuing despite: %s", msg)
    if warns := s.freshness_warnings(hist, conviction_history, eval_sales):
        msg = "; ".join(warns)
        log.warning("freshness: %s", msg)
        s.write_step_summary(msg, heading="Stale upstream feed(s)", table="freshness", not_updated=False)

    s._dune_state["dry"] = dry
    to_upload = [(t, marts[t]) for t in CORE_TABLES]
    if conviction:
        to_upload.append(("vanta_conviction_snapshot", conviction))
    if conviction_history:
        to_upload.append(("vanta_conviction_history", conviction_history))
    if network:
        to_upload.append(("vanta_network_snapshot", network))

    done, failed = [], []
    for name, rows in to_upload:
        try:
            s.replace_table(name, *s.TABLES[name], rows, shadow=False)
            done.append(name)
        except Exception as e:
            log.exception("%s: upload failed", name)
            summary(f"**{name}**: Dune upload failed ({e}). The table may be empty until the next run.")
            failed.append(name)
    if failed:
        return 1

    if not dry:
        s.append_history(s.history_row(snap, payouts, totals, reserve, treasury, network, conviction))

    optional_groups = []
    if hl_vault:
        optional_groups.append(("Hyperliquid vault", [("hl_vault_snapshot", hl_vault)]))
    if sn8_verify:
        optional_groups.append(("SN8 payout verification", [("vanta_sn8_payout_verification", sn8_verify)]))
    if eval_sales:
        edaily, esize, etotals = eval_sales
        optional_groups.append(("Evaluation sales", [("vanta_eval_sales_daily", edaily),
                                                     ("vanta_eval_sales_by_size", esize),
                                                     ("vanta_eval_sales_totals", etotals)]))
    for label, group in optional_groups:
        for name, rows in group:
            if not rows:
                continue
            try:
                s.replace_table(name, *s.TABLES[name], rows, shadow=False)
                done.append(name)
            except Exception as e:
                log.warning("%s: upload of %s failed: %s", label, name, e)
                s.write_step_summary(str(e), heading=f"{label} upload failed", table=name)

    if not dry:
        s.save_baseline(last, cur)
    summary("### Tables uploaded from dbt (standalone)\n\n" + "\n".join(f"- `{t}`: mart" for t in done),
            level=logging.INFO)
    return 0


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--shadow", help="shadow_out/ directory (required unless --standalone)")
    ap.add_argument("--target-dir", default=os.environ.get("DBT_TARGET_DIR", "dbt/target"),
                    help="dbt target dir containing run_results.json and manifest.json")
    ap.add_argument("--python-rows", action="store_true", help="force Python rows for every table")
    ap.add_argument("--standalone", action="store_true",
                    help="dbt-only mode: run sanity/freshness/history/baseline directly from gold marts (no shadow_out)")
    ap.add_argument("--no-dune", action="store_true", help="with --standalone: run checks without uploading to Dune")
    args = ap.parse_args()
    s.load_dotenv()
    if args.standalone:
        if not args.no_dune and not os.environ.get("DUNE_API_KEY"):
            log.error("missing env var DUNE_API_KEY")
            return 2
        return run_standalone(args.db, args.target_dir, dry=args.no_dune,
                              build_failed=os.environ.get("DBT_BUILD_FAILED") == "1")
    if not args.shadow:
        log.error("--shadow is required unless --standalone is set")
        return 2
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
