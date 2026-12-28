#!/usr/bin/env bash
# One measured window: reset, wait for a quiet machine, replay, and record what
# only the host can see: its load, other containers, and sleeps.
#   scripts/window.sh NAME RATE MINUTES [replay.py options]
# Refuses to start on a busy machine unless ALLOW_BUSY=1 (for tests: the window
# is then marked invalid by the report).
set -euo pipefail
name=$1 rate=$2 minutes=$3; shift 3
cd "$(dirname "$0")/.."
tools() { docker compose run --rm -T tools python -I "$@" 2> >(grep -vE ' Container .* (Creating|Created)' >&2); }
host_load() { uptime | sed -E 's/.*load averages?: *([0-9.,]+).*/\1/; s/,$//'; }
others() { docker ps --format '{{.Names}}' | grep -v '^derivation-lab-' | paste -sd, - || true; }
vm_load() { docker compose exec -T postgres cut -d' ' -f1 /proc/loadavg; }
quiet() { awk -v v="$(vm_load)" -v h="$(host_load)" 'BEGIN { exit !(v <= 2 && h <= 4) }'; }

tools replay/reset.py
if [ "${ALLOW_BUSY:-}" != 1 ]; then
  for _ in $(seq 30); do quiet && break; sleep 10; done
  quiet || { echo "not quiet after 5 min: VM load $(vm_load) (limit 2), host load $(host_load) (limit 4)" >&2; exit 3; }
fi
mkdir -p "results/$name"
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
from=$(date +%s) load_start=$(host_load) others_start=$(others)
status=0
tools replay/replay.py --name "$name" --rate "$rate" --minutes "$minutes" --workers "${WORKERS:-4}" "$@" || status=$?
load_end=$(host_load) others_end=$(others) to=$(date +%s)
sleeps=$(scripts/host-sleeps.sh "$from" "$to" | paste -sd';' -)
printf '{"host_load_start": %s, "host_load_end": %s, "other_containers_start": "%s", "other_containers_end": "%s", "host_sleeps": "%s"}\n' \
  "$load_start" "$load_end" "$others_start" "$others_end" "$sleeps" > "results/$name/host.json"
# Every autovacuum and autoanalyze run since the window began, with its time and WAL.
docker compose logs --no-log-prefix --since "$since" postgres 2>/dev/null | grep -vE 'checkpoint (starting|complete)' > "results/$name/postgres.log" || true
exit $status
