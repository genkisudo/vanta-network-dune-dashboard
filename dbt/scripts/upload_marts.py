"""Step 6 of docs/dbt-duckdb-plan.md: upload the tables in DBT_TABLES to Dune from their dbt gold mart.

Runs in CI after the sync and the shadow comparison (both on the same machine). For each table in DBT_TABLES:
- no shadow_out/<table>.ndjson  -> the sync didn't publish it this run (aborted, failed fetch, sanity skip): the
  Dune table is left untouched, exactly as for a Python-sourced table;
- mart missing / unreadable / empty while Python had rows -> fall back to the Python rows (the shadow file), with a
  warning in the job summary, so a dbt problem never costs a day of data;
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
        return [{c: to_json(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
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


def upload(table, db, shadow_dir):
    """-> 'mart' | 'python' | 'skipped'. Raises if the Dune upload fails."""
    desc, schema = s.TABLES[table]
    path = os.path.join(shadow_dir, table + ".ndjson")
    if not os.path.exists(path):
        log.info("%s: not published by the sync this run, left untouched on Dune", table)
        return "skipped"
    try:
        rows, source = read_mart(db, table, schema), "mart"
        if not rows and read_shadow(path):
            raise RuntimeError("mart is empty but the sync had rows")
    except Exception as e:
        summary(f"**{table}**: dbt mart unusable ({str(e).splitlines()[0][:200]}); uploaded the Python rows instead.")
        rows, source = read_shadow(path), "python"
    s.replace_table(table, desc, schema, rows)
    log.info("%s: uploaded %d rows from the %s", table, len(rows), source)
    return source


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--shadow", required=True)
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
    done, failed = {}, []
    for t in sorted(tables):
        try:
            done[t] = upload(t, args.db, args.shadow)
        except Exception as e:
            log.exception("%s: upload failed", t)
            summary(f"**{t}**: Dune upload failed ({e}). The table may be empty until the next run.")
            failed.append(t)
    summary("### Tables uploaded from dbt\n\n" + "\n".join(f"- `{t}`: {src}" for t, src in done.items())
            + "".join(f"\n- `{t}`: **failed**" for t in failed), level=logging.INFO)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
