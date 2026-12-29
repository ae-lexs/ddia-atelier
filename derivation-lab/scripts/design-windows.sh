#!/usr/bin/env bash
# Baseline session 2, on the design ADR-001 chose: restart the containers, then
# three 10-minute windows, without readers, with the paced ones, and with one
# connection that never stops asking.
#   scripts/design-windows.sh RUN [replay.py options of the design]
# A machine that isn't quiet is retried, for three hours at most. The limit stays.
set -euo pipefail
run=$1; shift
cd "$(dirname "$0")/.."
if command -v caffeinate >/dev/null 2>&1 && [ -z "${AWAKE:-}" ]; then AWAKE=1 exec caffeinate -i "$0" "$run" "$@"; fi
limit=$(( $(date +%s) + 10800 ))
window() {
  local name=$1 status; shift
  while :; do
    status=0
    scripts/window.sh "$run/$name" 2000 10 --watch "$@" || status=$?
    [ "$status" = 3 ] || return "$status"
    [ "$(date +%s)" -lt "$limit" ] || { echo "$name: never quiet, giving up" >&2; return 3; }
    echo "$name: not quiet, trying again in 2 min"; sleep 120
  done
}
docker compose down
docker compose up -d --wait postgres
window no-reader "$@"
window paced "$@" --paced
docker compose run --rm -T tools python -I measure/copy_cpu.py "$run/paced" 2> >(grep -vE ' Container .* (Creating|Created)' >&2)
window non-stop "$@" --read --read-all
echo "session 2 done: results/$run"
