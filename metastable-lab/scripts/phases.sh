#!/bin/sh
# Run the phase script (k6 PROFILE=phases): one continuous open-loop run,
# phases A..E back to back. This script only watches the clock:
#   - a Grafana annotation (tag "phase") at every phase change, timed from the
#     k6 scenarios' zero, not from when this script gets round to it;
#   - the cache flush at the start of C (FLUSHALL, annotation tag "fault",
#     timed by Valkey's own clock).
# Nothing else changes during the run. After E it waits for the drain (no
# request in flight) and records the host's sleeps (scripts/host-sleeps.sh).
#
# Runs on the host but only calls `docker compose` / `docker`.
set -eu

RUN_ID=${RUN_ID:?RUN_ID is required}
CLIENT_RETRIES=${CLIENT_RETRIES:?CLIENT_RETRIES is required (1 = no retries)}
PHASE_SECONDS=${PHASE_SECONDS:-120,180,300,180,180}
NAME="metastable-lab-phases-$RUN_ID"
NAMES="A:baseline B:vulnerable C:trigger D:cut E:deep_cut"

annotate_at() { # time_ms text tags_json
  docker compose run --rm -T curl -fsS -X POST http://grafana:3000/api/annotations \
    -H 'Content-Type: application/json' \
    -d "{\"time\":$1,\"text\":\"$2\",\"tags\":$3}" >/dev/null
}

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker compose run -d --name "$NAME" -T -e PROFILE=phases -e CLIENT_RETRIES="$CLIENT_RETRIES" \
  -e PHASE_SECONDS="$PHASE_SECONDS" -e RUN_ID="$RUN_ID" \
  k6 run --quiet -o experimental-prometheus-rw /scripts/load.js >/dev/null

zero=""
while [ -z "$zero" ]; do
  sleep 1
  zero=$(docker logs "$NAME" 2>&1 | sed -n 's/.*scenarios zero at \([0-9]*\).*/\1/p' | head -1)
  [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" = "true" ] || [ -n "$zero" ] || {
    docker logs "$NAME" 2>&1 | tail -20; echo "phases: k6 exited before its scenarios started" >&2; exit 1; }
done
echo "phases: scenarios zero at $zero ms"

offset=0   # seconds from zero to the current phase's start
i=1
for secs in $(echo "$PHASE_SECONDS" | tr ',' ' '); do
  label=$(echo "$NAMES" | cut -d' ' -f"$i")
  id=${label%%:*}
  start_ms=$((zero + offset * 1000))
  if [ "$id" = "C" ]; then
    # Enter the Valkey container 2 s early and wait there, on Valkey's own
    # clock (TIME: seconds and microseconds), for the start of C; then flush.
    while [ "$(date +%s)" -lt $((start_ms / 1000 - 2)) ]; do sleep 0.2; done
    t=$(docker compose exec -T valkey sh -c '
      now() { valkey-cli TIME | tr -d "\r" | tr "\n" " " | awk "{ printf \"%.0f\", \$1 * 1000 + int(\$2 / 1000) }"; }
      while [ "$(now)" -lt '"$start_ms"' ]; do :; done
      valkey-cli FLUSHALL >/dev/null && now')
    flush_ms=$(echo "$t" | tr -dc '0-9')
    annotate_at "$flush_ms" "flush-cache $RUN_ID" '["fault"]'
    echo "phases: FLUSHALL done at $flush_ms ms, $((flush_ms - start_ms)) ms after the start of C"
    echo "$flush_ms" > "results/$RUN_ID/flush_ms"
  fi
  while [ "$(date +%s)" -lt $(((start_ms + 999) / 1000)) ]; do sleep 0.2; done
  annotate_at "$start_ms" "phase $label start $RUN_ID" '["phase"]'
  echo "phases: phase $label started at $start_ms ms ($secs s)"
  offset=$((offset + secs))
  i=$((i + 1))
done

docker wait "$NAME" >/dev/null 2>&1 || true
annotate_at "$((zero + offset * 1000))" "phases end $RUN_ID" '["phase"]'
docker logs "$NAME" 2>&1 | grep -E 'active client configuration|finished|level=error' || true
docker rm "$NAME" >/dev/null 2>&1 || true

# The drain after E is part of the run: wait (still under make's caffeinate)
# until nothing is in flight, so the report can time it from the end of E.
DRAIN_MAX_SECONDS=${DRAIN_MAX_SECONDS_AFTER_RUN:-3600} ./scripts/drain.sh || true
sleep 3   # the last OTLP batch
# Host sleeps from the scenarios' zero to now: the report flags any overlap
# with the run (invalid) or with the drain (drain time includes frozen time).
./scripts/host-sleeps.sh $((zero / 1000)) "$(date +%s)" > "results/$RUN_ID/host_sleeps"
echo "phases: host sleeps during run and drain: $(grep -c . "results/$RUN_ID/host_sleeps" || true) (results/$RUN_ID/host_sleeps)"
