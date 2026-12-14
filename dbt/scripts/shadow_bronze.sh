#!/usr/bin/env bash
# Lay out THIS machine's raw_out/ run folders + the burns cache as a dbt bronze tree (same paths as the GCS bucket),
# for the shadow comparison in CI. Local only: never reads or writes Cloud Storage or Dune.
# Usage (repo root): dbt/scripts/shadow_bronze.sh [out_dir]   (default: shadow_bronze)
set -euo pipefail
cd "$(dirname "$0")/../.."
out="${1:-shadow_bronze}"
rm -rf "$out"
for d in raw_out/*/; do
  r=$(basename "$d"); dst="$out/raw/${r:0:4}/${r:4:2}/${r:6:2}"
  mkdir -p "$dst" && cp -R "${d%/}" "$dst/"   # no trailing slash: BSD cp would copy the contents only
done
if [ -f state/sn8_burns.json ]; then  # the cache after this run = the full burns list the sync uploaded
  r=$(ls raw_out | sort | tail -1); dst="$out/seed/${r:0:4}/${r:4:2}/${r:6:2}"
  mkdir -p "$dst" && gzip -c state/sn8_burns.json > "$dst/sn8_burns_$r.json.gz"
fi
if [ -f state/sn8_payout_txs.json ]; then  # cached SN8 payout extrinsics for vanta_sn8_payout_verification
  r=$(ls raw_out | sort | tail -1); dst="$out/seed/${r:0:4}/${r:4:2}/${r:6:2}"
  mkdir -p "$dst" && gzip -c state/sn8_payout_txs.json > "$dst/sn8_payout_txs_$r.json.gz"
fi
echo "shadow bronze: $(find "$out" -type f | wc -l | tr -d ' ') files in $out"
