#!/bin/sh
# Warm the cache to a stable hit ratio, so every sweep starts from the same
# cache state. Runs k6 (PROFILE=warm, same key generator as the sweep) in
# rounds of WARM_SECONDS at WARM_RATE, and after each round reads the
# server-side hit ratio for that round from Prometheus.
#
# Stop rule: the last WARM_STABLE_ROUNDS rounds all lie within
# ±WARM_TOLERANCE of their mean. Gives up (exit 1) after WARM_MAX_ROUNDS.
# Then waits until no request is in flight, so the sweep starts with no backlog.
#
# Runs on the host but only calls `docker compose`.
set -eu

RUN_ID=${RUN_ID:-warm}
WARM_SECONDS=${WARM_SECONDS:-30}
WARM_RATE=${WARM_RATE:-2000}
WARM_TOLERANCE=${WARM_TOLERANCE:-0.01}
WARM_STABLE_ROUNDS=${WARM_STABLE_ROUNDS:-3}
WARM_MAX_ROUNDS=${WARM_MAX_ROUNDS:-20}
SKIP=5   # seconds skipped at the start of each round (k6 start-up)
W=$((WARM_SECONDS - SKIP))

prom_at() {
  docker compose run --rm -T curl -fsS -G http://prometheus:9090/api/v1/query \
    --data-urlencode "query=$1" --data-urlencode "time=$2" 2>/dev/null \
    | sed -n 's/.*"value":\[[^,]*,"\([^"]*\)".*/\1/p'
}

history=""
round=1
while [ "$round" -le "$WARM_MAX_ROUNDS" ]; do
  start=$(date +%s)
  docker compose run --rm -T -e PROFILE=warm -e CLIENT_RETRIES=1 \
    -e WARM_RATE="$WARM_RATE" -e WARM_SECONDS="$WARM_SECONDS" -e RUN_ID="$RUN_ID-warm" \
    k6 run --quiet -o experimental-prometheus-rw /scripts/load.js >/dev/null 2>&1
  # Anchor the window on the round's start, not on k6's exit: k6 can take
  # many seconds to exit after its scenario ends. Window = the round's last
  # W seconds (k6 starts sending ~2 s after start).
  end=$((start + WARM_SECONDS + 2))
  while [ "$(date +%s)" -lt $((end + 4)) ]; do sleep 1; done   # let the last OTLP batch land
  ratio=$(prom_at "sum(increase(cache_hits_total[${W}s])) / (sum(increase(cache_hits_total[${W}s])) + sum(increase(cache_misses_total[${W}s])))" "$end" \
    | awk '{ printf "%.4f", $1 }')
  case $ratio in
  [0-9]*) ;;
  *) echo "warm: round $round has no hit ratio ('$ratio'): no traffic reached the service in its window" >&2; exit 1 ;;
  esac
  history="$history $ratio"
  # Largest distance of the last N rounds from their mean.
  verdict=$(echo "$history" | awk -v n="$WARM_STABLE_ROUNDS" -v t="$WARM_TOLERANCE" '{
    if (NF < n) { print "wait"; exit }
    s = 0; for (i = NF - n + 1; i <= NF; i++) s += $i; m = s / n
    d = 0; for (i = NF - n + 1; i <= NF; i++) { x = $i - m; if (x < 0) x = -x; if (x > d) d = x }
    printf "%s mean=%.4f maxdev=%.4f", (d <= t ? "stable" : "moving"), m, d }')
  printf 'warm round %2d: hit ratio %s  [%s]\n' "$round" "$ratio" "$verdict"
  case $verdict in
  stable*)
    echo "warm: stable after $round rounds (last $WARM_STABLE_ROUNDS within ±$WARM_TOLERANCE of their mean)"
    i=0
    while [ "$i" -lt 30 ]; do
      inflight=$(prom_at "sum(inflight_requests)" "$(date +%s)")
      [ "${inflight:-1}" = "0" ] && { echo "warm: no requests in flight"; exit 0; }
      sleep 2; i=$((i + 1))
    done
    echo "warm: requests still in flight after 60 s" >&2
    exit 1 ;;
  esac
  round=$((round + 1))
done
echo "warm: hit ratio not stable after $WARM_MAX_ROUNDS rounds" >&2
exit 1
