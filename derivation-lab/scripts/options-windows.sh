#!/usr/bin/env bash
# Brief 02, part A: what the cheapest changes do, before any copy is added.
#   scripts/options-windows.sh RUN      about 50 min, RATE 2000, fillfactor 100
# Every window has the paced readers. After each one, CPU per query on the idle
# table it left.
set -euo pipefail
run=$1
cd "$(dirname "$0")/.."
cpu() { docker compose run --rm -T tools python -I measure/query_cpu.py "$@" 2> >(grep -vE ' Container .* (Creating|Created)' >&2); }
scripts/window.sh "$run/paced" 2000 10 --watch --paced
cpu "$run/paced"
scripts/window.sh "$run/serial" 2000 10 --watch --paced --serial-reader
cpu "$run/serial" serial
scripts/window.sh "$run/index" 2000 10 --watch --paced --dispatcher-index
cpu "$run/index"
# Only for the HOT share and the WAL per trip end.
scripts/window.sh "$run/index-ff47" 2000 2 --watch --paced --dispatcher-index --live-fillfactor 47
echo "options done: results/$run"
