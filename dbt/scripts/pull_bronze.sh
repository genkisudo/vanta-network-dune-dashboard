#!/usr/bin/env bash
# Download (read-only) the bronze layer from Cloud Storage into dbt/data/bronze/ for local dev builds.
# Never uploads or deletes anything in the bucket. Safe to re-run: only new/changed files are fetched.
set -euo pipefail
cd "$(dirname "$0")/.."
BUCKET="${GCS_BUCKET:?Set GCS_BUCKET to your bronze GCS bucket name}"
mkdir -p data/bronze
gcloud storage rsync -r "gs://$BUCKET/vanta" data/bronze
echo "bronze files: $(find data/bronze -type f | wc -l)"
