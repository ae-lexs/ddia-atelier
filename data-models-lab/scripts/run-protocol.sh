#!/usr/bin/env bash
# The one measurement protocol, every query file in all three stores: restart
# the database container (so its own cache is empty; the Docker VM's page cache
# is not dropped), then tools/lab/protocol.py: 1 cold and 10 warm timing runs,
# then one profiling run.
#   Postgres: queries/postgres/q*.sql
#   Mongo:    queries/mongo/q*.js, replayed from what each prints with LAB_SPEC=1
#   Neo4j:    queries/neo4j/q*.cypher
# Output in logs/protocol/<store>/. Usage: scripts/run-protocol.sh [postgres] [mongo] [neo4j]
set -euo pipefail
restart() {
  docker compose restart "$1" >/dev/null 2>&1
  docker compose up -d --wait "$1" >/dev/null 2>&1
}
# A Mongo script's operations, as Extended JSON (it runs one pass to compute them).
mongo_spec() {
  docker compose cp "$1" mongo:/tmp/spec.js >/dev/null 2>&1
  docker compose exec -T -e LAB_SPEC=1 mongo sh -c 'mongosh --quiet -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin museum --file /tmp/spec.js' \
    | grep '^SPEC ' > "$2"
}
proto() { docker compose run --rm -T tools python -I tools/lab/protocol.py "$@"; }
# The Chicago anchor (brief 05b): the same Q1 and Q5 files, with the anchor literal
# met/45434 replaced by aic/111442 on the lines that name it. A harness substitution,
# not a new query: logs/protocol/anchor/<file>.aic.<ext>, results named the same way.
ANCHOR_FILES=(q1_one_artwork q1_jsonb_read_model q5_provenance)
anchored() {   # anchored <store dir> <ext>: print the substituted copies that exist
  mkdir -p logs/protocol/anchor
  for stem in "${ANCHOR_FILES[@]}"; do
    src="queries/$1/$stem.$2"; [ -f "$src" ] || continue
    dst="logs/protocol/anchor/$stem.aic.$2"
    sed -E -e "/45434/s/(['\"])met(['\"])/\\1aic\\2/g" -e "/45434/s/45434/111442/g" "$src" > "$dst"
    echo "$dst"
  done
}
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
  echo "neo4j_heap_initial=$(docker compose exec -T neo4j printenv NEO4J_server_memory_heap_initial__size)"
  echo "neo4j_heap_max=$(docker compose exec -T neo4j printenv NEO4J_server_memory_heap_max__size)"
  echo "neo4j_pagecache=$(docker compose exec -T neo4j printenv NEO4J_server_memory_pagecache_size)"
} > logs/protocol/environment.txt
for store in "${stores[@]}"; do
  case $store in
    postgres) for f in queries/postgres/q*.sql $(anchored postgres sql); do restart postgres; proto postgres "$f"; done ;;
    mongo)    for f in queries/mongo/q*.js $(anchored mongo js); do mongo_spec "$f" "logs/protocol/mongo/$(basename "$f").spec"; done
              for f in queries/mongo/q*.js $(anchored mongo js); do restart mongo; proto mongo "$f"; done
              # q6_rename_party.js writes and reverts 22 times: its operations, recomputed from the data, must not change
              mongo_spec queries/mongo/q6_rename_party.js logs/protocol/mongo/q6_after.spec
              cmp -s logs/protocol/mongo/q6_rename_party.js.spec logs/protocol/mongo/q6_after.spec \
                && echo "q6 (mongo): parties and artworks back in their starting state" \
                || { echo "q6 (mongo): state changed by the runs" >&2; exit 1; } ;;
    neo4j)    for f in queries/neo4j/q*.cypher $(anchored neo4j cypher); do restart neo4j; proto neo4j "$f"; done ;;
    *) echo "unknown store: $store" >&2; exit 2 ;;
  esac
done
