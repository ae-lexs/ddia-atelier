#!/usr/bin/env bash
# Run every query file twice and keep the output: cold (right after restarting
# the database container, so its own cache is empty) and warm (immediately
# after). The Docker VM's page cache is not dropped, so "cold" means a cold
# database cache, not a cold disk.
#
# Usage: scripts/run-queries.sh postgres|mongo   -> logs/queries/<engine>/<file>.<cold|warm>.txt
set -euo pipefail
engine=$1
case $engine in
  postgres) files=(queries/q*.sql); target=query; service=postgres ;;
  mongo)    files=(queries/mongo/m*.js); target=mongo-query; service=mongo ;;
  *) echo "usage: $0 postgres|mongo" >&2; exit 2 ;;
esac
out=logs/queries/$engine
mkdir -p "$out"
for f in "${files[@]}"; do
  name=$(basename "$f")
  docker compose restart "$service" >/dev/null 2>&1
  docker compose up -d --wait "$service" >/dev/null 2>&1
  for run in cold warm; do
    echo "$name ($run)"
    make --no-print-directory "$target" FILE="$f" >"$out/$name.$run.txt" 2>&1
  done
done
