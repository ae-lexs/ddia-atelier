#!/bin/sh
# Warm the cache to a stable hit ratio, so every sweep starts from the same
# cache state. Runs k6 (PROFILE=warm, same key generator as the sweep) in
# rounds of WARM_SECONDS at WARM_RATE, and after each round reads the
# server-side hit ratio for that round from Prometheus. Stops when two
# consecutive rounds differ by at most WARM_TOLERANCE, or after
# WARM_MAX_ROUNDS (then exits 1).
#
# Runs on the host but only calls `docker compose`.
set -eu

RUN_ID=${RUN_ID:-warm}
WARM_SECONDS=${WARM_SECONDS:-30}
WARM_RATE=${WARM_RATE:-2000}
WARM_TOLERANCE=${WARM_TOLERANCE:-0.005}
WARM_MAX_ROUNDS=${WARM_MAX_ROUNDS:-20}
SKIP=5   # seconds skipped at the start of each round (k6 start-up)
W=$((WARM_SECONDS - SKIP))

hit_ratio_at() {
  q="sum(increase(cache_hits_total[${W}s])) / (sum(increase(cache_hits_total[${W}s])) + sum(increase(cache_misses_total[${W}s])))"
  docker compose run --rm -T curl -fsS -G http://prometheus:9090/api/v1/query \
    --data-urlencode "query=$q" --data-urlencode "time=$1" 2>/dev/null \
    | sed -n 's/.*"value":\[[^,]*,"\([^"]*\)".*/\1/p' | awk '{ printf "%.4f", $1 }'
}

prev=""
round=1
while [ "$round" -le "$WARM_MAX_ROUNDS" ]; do
  docker compose run --rm -T -e PROFILE=warm -e CLIENT_RETRIES=1 \
    -e WARM_RATE="$WARM_RATE" -e WARM_SECONDS="$WARM_SECONDS" -e RUN_ID="$RUN_ID-warm" \
    k6 run --quiet -o experimental-prometheus-rw /scripts/load.js >/dev/null 2>&1
  end=$(date +%s)
  sleep 4   # let the last OTLP batch land
  ratio=$(hit_ratio_at "$end")
  if [ -z "$prev" ]; then
    printf 'warm round %2d: hit ratio %s\n' "$round" "$ratio"
  else
    delta=$(awk -v a="$ratio" -v b="$prev" 'BEGIN { d = a - b; if (d < 0) d = -d; printf "%.4f", d }')
    printf 'warm round %2d: hit ratio %s (change %s)\n' "$round" "$ratio" "$delta"
    if awk -v d="$delta" -v t="$WARM_TOLERANCE" 'BEGIN { exit !(d <= t) }'; then
      echo "warm: stable at hit ratio $ratio after $round rounds"
      exit 0
    fi
  fi
  prev=$ratio
  round=$((round + 1))
done
echo "warm: hit ratio still changing after $WARM_MAX_ROUNDS rounds" >&2
exit 1
