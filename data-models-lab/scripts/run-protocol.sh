#!/usr/bin/env bash
# The one measurement protocol, every query file in all three stores: restart
# the database container (so its own cache is empty; the Docker VM's page cache
# is not dropped), then 1 cold run and 10 warm runs.
#   Postgres: queries/q*.sql and queries/mongo/m6_rename_party.sql -> logs/protocol/postgres/
#   Mongo:    queries/mongo/m*.js (each does its own 11 passes)   -> logs/protocol/mongo/
#   Neo4j:    queries/cypher/c*.cypher                            -> logs/protocol/neo4j/
# Usage: scripts/run-protocol.sh [postgres] [mongo] [neo4j]   (default: all three)
set -euo pipefail
restart() {
  docker compose restart "$1" >/dev/null 2>&1
  docker compose up -d --wait "$1" >/dev/null 2>&1
}
proto() { docker compose run --rm -T tools python -I tools/lab/protocol.py "$@"; }
stores=("$@")
[ ${#stores[@]} -eq 0 ] && stores=(postgres mongo neo4j)
mkdir -p logs/protocol/mongo
# The machine and the memory each store may use, for the report.
{
  echo "docker_mem_bytes=$(docker info --format '{{.MemTotal}}')"
  echo "docker_cpus=$(docker info --format '{{.NCPU}}')"
  for svc in postgres mongo neo4j; do
    echo "${svc}_mem_limit_bytes=$(docker inspect --format '{{.HostConfig.Memory}}' "$(docker compose ps -q "$svc")")"
  done
  echo "postgres_shared_buffers=$(docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -XAtc "SHOW shared_buffers"')"
  echo "mongo_wiredtiger_cache_bytes=$(docker compose exec -T mongo sh -c 'mongosh --quiet -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --eval "db.serverStatus().wiredTiger.cache[\"maximum bytes configured\"]"')"
  echo "neo4j_heap_max=$(docker compose exec -T neo4j printenv NEO4J_server_memory_heap_max__size)"
  echo "neo4j_pagecache=$(docker compose exec -T neo4j printenv NEO4J_server_memory_pagecache_size)"
} > logs/protocol/environment.txt
for store in "${stores[@]}"; do
  case $store in
    postgres) for f in queries/q*.sql queries/mongo/m6_rename_party.sql; do restart postgres; proto postgres "$f"; done ;;
    mongo)    for f in queries/mongo/m*.js; do
                restart mongo
                echo "$f: 11 passes -> logs/protocol/mongo/$(basename "$f").txt"
                make --no-print-directory mongo-query FILE="$f" >"logs/protocol/mongo/$(basename "$f").txt" 2>&1
              done ;;
    neo4j)    for f in queries/cypher/c*.cypher; do restart neo4j; proto neo4j "$f"; done ;;
    *) echo "unknown store: $store" >&2; exit 2 ;;
  esac
done
