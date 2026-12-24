## Summary

- What changed and why?

## Verification

- [ ] `uv run --no-sync ruff check .`
- [ ] `uv run --no-sync python -m unittest -v test_sync_dune test_publish test_upload_marts`
- [ ] `uv run --no-sync python dune/publish.py --dry-run --viz --dashboard`
- [ ] `BRONZE_PATH="$PWD/dbt/fixtures" DBT_TARGET=dev dbt/dbt.sh build`
- [ ] `uv run --no-sync python dbt/scripts/check_schemas.py --db dbt/dev.duckdb`
- [ ] No secrets, PII, per-trader positions, or internal GCP identifiers added
