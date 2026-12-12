#!/bin/sh
# Find the Valkey maxmemory at which the warmed-up hit ratio settles at a
# target. For each candidate (bytes): set maxmemory live, flush, run make
# warm's stop rule, and print the settled hit ratio (mean of the last stable
# rounds). Run it with the stack up under the profile being calibrated:
#
#   ./scripts/calibrate-cache.sh 2000000 2500000 3000000
#
# The live CONFIG SET is for calibration only; the service reports the
# maxmemory it saw at startup, so restart with the chosen value afterwards.
set -eu
for mm in "$@"; do
  docker compose exec -T valkey valkey-cli CONFIG SET maxmemory "$mm" >/dev/null
  docker compose exec -T valkey valkey-cli FLUSHALL >/dev/null
  out=$(RUN_ID="calibrate-$mm" ./scripts/warm.sh 2>&1 || true)
  echo "$out" | sed "s/^/  [$mm] /" >&2
  settled=$(echo "$out" | sed -n 's/.*\[stable mean=\([0-9.]*\).*/\1/p' | tail -1)
  keys=$(docker compose exec -T valkey valkey-cli DBSIZE | tr -d '\r')
  used=$(docker compose exec -T valkey valkey-cli INFO memory | sed -n 's/^used_memory:\([0-9]*\).*/\1/p')
  evicted=$(docker compose exec -T valkey valkey-cli INFO stats | sed -n 's/^evicted_keys:\([0-9]*\).*/\1/p')
  echo "maxmemory=$mm settled_hit_ratio=${settled:-unstable} keys=$keys used_memory=$used evicted_keys=$evicted"
done
