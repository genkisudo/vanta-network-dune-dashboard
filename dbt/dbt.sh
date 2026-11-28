#!/usr/bin/env bash
# Always run dbt Core (1.12, locked in ../uv.lock; `uv sync` installs it) from the project .venv, never dbt Fusion 2.x on PATH.
# Usage: dbt/dbt.sh build | dbt/dbt.sh show --inline "select 1" | ...  (DBT_TARGET=prod for prod, default dev)
set -euo pipefail
cd "$(dirname "$0")"
export DBT_SEND_ANONYMOUS_USAGE_STATS=false
exec ../.venv/bin/dbt "$@" --profiles-dir .
