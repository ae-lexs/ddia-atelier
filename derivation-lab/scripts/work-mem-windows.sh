#!/usr/bin/env bash
# More work_mem for the dashboard, two indexes and no view: Q2 idle at each value,
# then a 3-minute window at 512 MB with the paced readers, and Q2 on the table it left.
#   scripts/work-mem-windows.sh RUN      about 15 min, RATE 2000, fillfactor 100
set -euo pipefail
run=$1
cd "$(dirname "$0")/.."
tools() { docker compose run --rm -T tools python -I "$@" 2> >(grep -vE ' Container .* (Creating|Created)' >&2); }
tools replay/reset.py
tools replay/replay.py --name "$run/seed" --rate 2000 --minutes 1 --seed-only --dispatcher-index --pickup-index
tools measure/work_mem.py "$run/sweep" 10 4 16 32 64 128 256
tools measure/work_mem.py "$run/sweep-high" 10 4 512 1024
scripts/window.sh "$run/window" 2000 "${MINUTES:-3}" --watch --paced --dispatcher-index --pickup-index --dashboard-work-mem 512
tools measure/work_mem.py "$run/window" 20 4 512
echo "work_mem done: results/$run"
