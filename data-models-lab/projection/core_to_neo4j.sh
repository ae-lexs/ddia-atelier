#!/usr/bin/env bash
# Rebuild the Neo4j database from core.*, from a clean state:
#   1. export core.* to CSV (data/neo4j-import/, git-ignored);
#   2. stop the server and run `neo4j-admin database import full` into the
#      default database, overwriting it (the importer needs the database offline);
#   3. start the server, create constraints and indexes, check the counts.
# Output: logs/project-neo4j.json.
set -euo pipefail
tools() { docker compose run --rm -T tools python -I projection/core_to_neo4j.py "$@"; }

tools export
docker compose stop neo4j >/dev/null
start=$(date +%s)
docker compose run --rm --no-deps -T -v "$PWD/data/neo4j-import:/import:ro" neo4j \
  neo4j-admin database import full neo4j --overwrite-destination=true --multiline-fields=true \
    --nodes=/import/artworks.csv --nodes=/import/constituents.csv --nodes=/import/parties.csv \
    --nodes=/import/places.csv --nodes=/import/terms.csv --nodes=/import/ownership_events.csv \
    --relationships=/import/made_by.csv --relationships=/import/acquired_from.csv \
    --relationships=/import/located.csv --relationships=/import/within.csv --relationships=/import/tagged.csv \
    --relationships=/import/of.csv --relationships=/import/by.csv --relationships=/import/next.csv \
  | tee logs/neo4j-import.log | grep -E 'IMPORT DONE|Imported|nodes|relationships|properties|ERROR|rror' || true
import_s=$(( $(date +%s) - start ))
docker compose up -d --wait neo4j >/dev/null
tools finish "$import_s"
