"""Check that every dbt gold mart matches its Dune upload schema in sync_dune.TABLES.

Catches column renames, drops, reorderings, or type drift before a mart breaks saved Dune queries.
Also verifies dbt/scripts/shadow_compare.py lists every table in sync_dune.TABLES.

Usage (repo root):
    uv run python dbt/scripts/check_schemas.py --db dbt/dev.duckdb
"""
import argparse, hashlib, json, os, sys
import duckdb

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow_compare  # noqa: E402
import sync_dune as s  # noqa: E402


def check_db(db_path, tables=None):
    """Return a list of schema parity errors (empty = every mart matches its Dune schema)."""
    tables = s.TABLES if tables is None else tables
    errors = []
    con = duckdb.connect(db_path, read_only=True)
    try:
        for name, (_, schema) in tables.items():
            try:
                actual = [(r[0], r[1].lower()) for r in con.execute(f'describe gold."{name}"').fetchall()]
            except duckdb.Error as e:
                errors.append(f"{name}: missing or unreadable mart ({e})")
                continue
            expected = [(c["name"], c["type"].lower()) for c in schema]
            if actual != expected:
                actual_map, expected_map = dict(actual), dict(expected)
                missing = [c for c, _ in expected if c not in actual_map]
                extra = [c for c, _ in actual if c not in expected_map]
                retyped = [f"{c}: expected {t}, got {actual_map[c]}"
                           for c, t in expected if c in actual_map and actual_map[c] != t]
                parts = []
                if missing:
                    parts.append(f"missing={missing}")
                if extra:
                    parts.append(f"extra={extra}")
                if retyped:
                    parts.append(f"retyped={retyped}")
                if not parts:
                    parts.append(f"column order differs: expected {[c for c, _ in expected]}, got {[c for c, _ in actual]}")
                errors.append(f"{name}: {'; '.join(parts)}")
    finally:
        con.close()
    return errors


def mart_hashes(db_path, tables=None):
    """Deterministic SHA-256 content hash per gold mart (row-order-independent) for idempotency checks."""
    tables = s.TABLES if tables is None else tables
    hashes = {}
    con = duckdb.connect(db_path, read_only=True)
    try:
        for name in sorted(tables):
            rows = sorted(json.dumps([repr(v) for v in r]) for r in con.execute(f'select * from gold."{name}"').fetchall())
            hashes[name] = hashlib.sha256("\n".join(rows).encode()).hexdigest()
    finally:
        con.close()
    return hashes


def check_shadow_list(tables=None, shadow_tables=None):
    """Ensure shadow_compare.TABLES covers the exact same tables as sync_dune.TABLES."""
    tables = s.TABLES if tables is None else tables
    shadow_tables = shadow_compare.TABLES if shadow_tables is None else shadow_tables
    if set(shadow_tables) != set(tables):
        missing = sorted(set(tables) - set(shadow_tables))
        extra = sorted(set(shadow_tables) - set(tables))
        return [f"shadow_compare.TABLES drift: missing={missing}, extra={extra}"]
    return []


def main():
    p = argparse.ArgumentParser(description="Verify dbt gold mart schemas match sync_dune.TABLES.")
    p.add_argument("--db", default="dbt/dev.duckdb", help="Path to DuckDB database built by dbt")
    p.add_argument("--write-hashes", help="Write per-mart content SHA-256 hashes to JSON for idempotency checks")
    p.add_argument("--compare-hashes", help="Verify current gold mart hashes match a previously saved JSON file")
    args = p.parse_args()
    errors = check_shadow_list() + check_db(args.db)
    if not errors and (args.write_hashes or args.compare_hashes):
        cur = mart_hashes(args.db)
        if args.write_hashes:
            with open(args.write_hashes, "w", encoding="utf-8") as f:
                json.dump(cur, f, indent=2, sort_keys=True)
        if args.compare_hashes:
            with open(args.compare_hashes, encoding="utf-8") as f:
                prev = json.load(f)
            for name in sorted(set(cur) | set(prev)):
                if cur.get(name) != prev.get(name):
                    errors.append(f"{name}: non-idempotent rebuild (hash {prev.get(name)} -> {cur.get(name)})")
    if errors:
        for e in errors:
            print(f"SCHEMA PARITY FAIL: {e}", file=sys.stderr)
        sys.exit(1)
    print(f"schema parity OK: {len(s.TABLES)}/{len(s.TABLES)} marts match sync_dune.TABLES")


if __name__ == "__main__":
    main()
