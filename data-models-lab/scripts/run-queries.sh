#!/usr/bin/env bash
# Run every query file cold (right after restarting the database container, so
# its own cache is empty) and warm (immediately after), and keep the output.
# The Docker VM's page cache is not dropped, so "cold" means a cold database
# cache, not a cold disk.
#
# postgres: each queries/q*.sql runs twice -> logs/queries/postgres/<file>.<cold|warm>.txt
# mongo:    each queries/mongo/m*.js runs once, after a restart, and does its
#           own cold and warm passes -> logs/queries/mongo/<file>.txt; then the
#           Postgres side of m6 (queries/mongo/*.sql) runs twice like postgres.
#
# Usage: scripts/run-queries.sh postgres|mongo
set -euo pipefail
engine=$1
case $engine in
  postgres) files=(queries/q*.sql) ;;
  mongo)    files=(queries/mongo/m*.js) ;;
  *) echo "usage: $0 postgres|mongo" >&2; exit 2 ;;
esac
out=logs/queries/$engine
mkdir -p "$out"
restart() {
  docker compose restart "$1" >/dev/null 2>&1
  docker compose up -d --wait "$1" >/dev/null 2>&1
}
cold_warm() {   # service target file...
  local service=$1 target=$2; shift 2
  for f in "$@"; do
    restart "$service"
    for run in cold warm; do
      echo "$(basename "$f") ($run)"
      make --no-print-directory "$target" FILE="$f" >"$out/$(basename "$f").$run.txt" 2>&1
    done
  done
}
if [ "$engine" = postgres ]; then
  cold_warm postgres query "${files[@]}"
else
  for f in "${files[@]}"; do
    restart mongo
    echo "$(basename "$f") (cold, then warm)"
    make --no-print-directory mongo-query FILE="$f" >"$out/$(basename "$f").txt" 2>&1
  done
  cold_warm postgres query queries/mongo/*.sql
fi
