#!/usr/bin/env bash
# Brief 02's last option: two indexes and no copy, with the paced readers.
#   scripts/pickup-windows.sh RUN WINDOW MINUTES      WINDOW: explore (3 min) or confirm (10)
set -euo pipefail
run=$1 window=$2 minutes=$3
cd "$(dirname "$0")/.."
scripts/window.sh "$run/$window" 2000 "$minutes" --watch --paced --dispatcher-index --pickup-index
docker compose run --rm -T tools python -I measure/pickup_cpu.py "$run/$window" 2> >(grep -vE ' Container .* (Creating|Created)' >&2)
