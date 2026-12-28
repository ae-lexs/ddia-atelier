#!/usr/bin/env bash
# Idle reads on the state at the window start (protocol v1 §2): restart Postgres
# before each query's cold run, then warm runs and one EXPLAIN (ANALYZE, BUFFERS).
#   scripts/reads.sh NAME QUERY:RUNS...      e.g. ff100 q1:100 q2:10 q3:10
set -euo pipefail
name=$1; shift
cd "$(dirname "$0")/.."
tools() { docker compose run --rm -T tools python -I "$@" 2> >(grep -vE ' Container .* (Creating|Created)' >&2); }
tools replay/reset.py
tools replay/replay.py --name "$name" --rate 1 --seed-only
for spec in "$@"; do
  docker compose restart postgres >/dev/null 2>&1
  docker compose up -d --wait postgres >/dev/null 2>&1
  tools measure/reads.py cold "$name" "${spec%%:*}"
  tools measure/reads.py warm "$name" "${spec%%:*}" "${spec##*:}"
done
