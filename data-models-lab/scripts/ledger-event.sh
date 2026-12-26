#!/usr/bin/env bash
# One measured schema-evolution event: readers run Q1 while a command applies a change.
#   scripts/ledger-event.sh <event> <readers> <command...>
#   e.g. scripts/ledger-event.sh d5-postgres pg_doc,pg_core make migrate
# Phases: 5 s baseline, the command (timed), 5 s after. The readers
# (tools/lab/reader_loop.py) write logs/ledger/<event>.json; the command's
# output and its wall time go to logs/ledger/<event>.log.
set -euo pipefail
event=$1 readers=$2; shift 2
dir=logs/ledger
mkdir -p "$dir"
rm -f "$dir/$event.stop" "$dir/$event.ready" "$dir/$event.json"
echo baseline > "$dir/$event.phase"
docker compose run --rm -T tools python -I tools/lab/reader_loop.py "$event" "$readers" > "$dir/$event.readers.log" 2>&1 &
reader=$!
while [ ! -f "$dir/$event.ready" ]; do sleep 0.2; done
sleep 5
echo applying > "$dir/$event.phase"
start=$(python3 -c 'import time; print(time.time())')
status=0
"$@" > "$dir/$event.log" 2>&1 || status=$?
end=$(python3 -c 'import time; print(time.time())')
echo after > "$dir/$event.phase"
sleep 5
touch "$dir/$event.stop"
wait "$reader"
python3 -c "import sys; print(f'command: {sys.argv[1]}; exit {sys.argv[2]}; wall {float(sys.argv[4]) - float(sys.argv[3]):.2f} s')" "$*" "$status" "$start" "$end" | tee -a "$dir/$event.log"
grep -v Container "$dir/$event.readers.log"
exit "$status"
