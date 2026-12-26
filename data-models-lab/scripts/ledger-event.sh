#!/usr/bin/env bash
# One measured schema-evolution event: readers run Q1 while a command applies a change.
#   make ledger-event EVENT=<event> READERS=<readers> CMD="<command>"
#   e.g. make ledger-event EVENT=d5-postgres READERS=pg_doc,pg_core CMD="make migrate"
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
# Wall time from bash's own timer: no host interpreter, and no container start inside the timed span.
status=0
TIMEFORMAT=%3R
{ time "$@" > "$dir/$event.log" 2>&1; } 2> "$dir/$event.wall" || status=$?
wall=$(cat "$dir/$event.wall")
echo after > "$dir/$event.phase"
sleep 5
touch "$dir/$event.stop"
wait "$reader"
echo "command: $*; exit $status; wall $wall s" | tee -a "$dir/$event.log"
grep -v Container "$dir/$event.readers.log"
exit "$status"
