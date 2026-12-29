#!/usr/bin/env bash
# Brief 02, part B (reduced): the two copies for the dashboard, each kept up to
# date every minute, with the dispatcher index and the paced readers.
#   scripts/copies-windows.sh RUN      about 30 min, RATE 2000, fillfactor 100
set -euo pipefail
run=$1
cd "$(dirname "$0")/.."
tools() { docker compose run --rm -T tools python -I "$@" 2> >(grep -vE ' Container .* (Creating|Created)' >&2); }
scripts/window.sh "$run/view" 2000 10 --watch --paced --dispatcher-index --view
tools measure/copy_cpu.py "$run/view"
scripts/window.sh "$run/parquet" 2000 10 --watch --paced --dispatcher-index --parquet brin
tools measure/copy_cpu.py "$run/parquet"
tools copies/slow_commit.py "results/$run/slow-commit.json"
# The view's refresh as history grows, on an idle table. Ends with all five months loaded.
for months in 1 3 5; do
  tools replay/reset.py
  tools ingest/load_history.py 100 "$months"
  tools measure/refresh_growth.py "$run" "$months"
done
tools replay/reset.py
echo "copies done: results/$run"
