#!/usr/bin/env bash
# One baseline session (briefs 01 and 01b). Two sessions make the range.
#   scripts/baseline.sh RUN SESSION "RATE RATE RATE" MIDDLE_RATE LOWER_FILLFACTOR [MINUTES]
# Fillfactor 100: idle reads, a write window per rate, a window with readers at
# the middle rate. Lower fillfactor: idle Q3 and the middle rate only.
set -euo pipefail
run=$1 session=$2 rates=$3 middle=$4 lower=$5 minutes=${6:-10}
cd "$(dirname "$0")/.."
if command -v caffeinate >/dev/null 2>&1 && [ -z "${AWAKE:-}" ]; then AWAKE=1 exec caffeinate -i "$0" "$@"; fi
months=(); [ -n "${MONTHS:-}" ] && months=("$MONTHS")   # tests only
read -ra idle <<< "${IDLE_READS:-q1:100 q2:10 q3:10}"
read -ra idle_lower <<< "${IDLE_READS_LOWER:-q3:10}"
load() { docker compose run --rm -T tools python -I ingest/load_history.py "$1" ${months[@]+"${months[@]}"} 2>&1 | grep -v ' Container '; }
at=$run/s$session
load 100
scripts/reads.sh "$at/idle-ff100" "${idle[@]}"
for r in $rates; do scripts/window.sh "$at/ff100-r$r" "$r" "$minutes"; done
scripts/window.sh "$at/ff100-r$middle-reads" "$middle" "$minutes" --read
load "$lower"
scripts/reads.sh "$at/idle-ff$lower" "${idle_lower[@]}"
scripts/window.sh "$at/ff$lower-r$middle" "$middle" "$minutes"
echo "session $session done: results/$at"
