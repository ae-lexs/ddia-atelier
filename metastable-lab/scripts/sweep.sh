#!/bin/sh
# Run the capacity sweep (k6 PROFILE=sweep, retries off) and stop it early:
# after the first step whose goodput falls below STOP_BELOW × offered, one
# more step runs, then k6 is stopped (SIGTERM: k6 still writes its summary,
# whose run_duration_ms tells the report which steps completed).
# STOP_BELOW=0 runs every step.
#
# A step's ratio here is over the whole step (k6 counters labelled step=<n>);
# the CSV's goodput and offered columns cover the step's last 45 s.
#
# Runs on the host but only calls `docker compose` / `docker`.
set -eu

RUN_ID=${RUN_ID:?RUN_ID is required}
STOP_BELOW=${STOP_BELOW:-0}
NAME="metastable-lab-sweep-$RUN_ID"

prom() {
  docker compose run --rm -T curl -fsS -G http://prometheus:9090/api/v1/query \
    --data-urlencode "query=$1" 2>/dev/null \
    | sed -n 's/.*"value":\[[^,]*,"\([^"]*\)".*/\1/p'
}
running() { [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" = "true" ]; }
step_started() {
  q="max(k6_original_requests_total{run_id=\"$RUN_ID\",step=\"$1\"})"
  v=$(prom "$q")
  [ -n "$v" ]
}

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker compose run -d --name "$NAME" -T -e PROFILE=sweep -e CLIENT_RETRIES=1 -e RUN_ID="$RUN_ID" \
  k6 run --quiet -o experimental-prometheus-rw /scripts/load.js >/dev/null

step=1
below=""
while running; do
  # Step $step is over once step $step+1 has started pushing (or k6 ended).
  if ! step_started $((step + 1)); then sleep 2; continue; fi
  if [ -n "$below" ]; then
    echo "sweep: stopping after step $step (one step past step $below)"
    docker stop -t 30 "$NAME" >/dev/null
    break
  fi
  sleep 3   # last pushes of step $step
  sel="run_id=\"$RUN_ID\",step=\"$step\""
  ratio=$(prom "max(k6_goodput_total{$sel}) / max(k6_original_requests_total{$sel})")
  printf 'sweep: step %2d goodput/offered %s\n' "$step" "$(printf '%.4f' "${ratio:-0}")"
  if [ "$STOP_BELOW" != "0" ] && awk -v r="${ratio:-0}" -v t="$STOP_BELOW" 'BEGIN { exit !(r < t) }'; then
    below=$step
    echo "sweep: step $step below $STOP_BELOW of offered; one more step"
  fi
  step=$((step + 1))
done

docker wait "$NAME" >/dev/null 2>&1 || true
docker logs "$NAME" 2>&1 | grep -E 'active client configuration|finished|level=error' || true
docker rm "$NAME" >/dev/null 2>&1 || true
