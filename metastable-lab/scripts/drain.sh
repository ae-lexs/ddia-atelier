#!/bin/sh
# Wait until the service has no request in flight (the backlog of a previous
# run has drained). Gives up after DRAIN_MAX_SECONDS (exit 1).
#
# Runs on the host but only calls `docker compose`.
set -eu

DRAIN_MAX_SECONDS=${DRAIN_MAX_SECONDS:-600}
waited=0
while :; do
  inflight=$(docker compose run --rm -T curl -fsS -G http://prometheus:9090/api/v1/query \
    --data-urlencode 'query=sum(inflight_requests)' 2>/dev/null \
    | sed -n 's/.*"value":\[[^,]*,"\([^"]*\)".*/\1/p')
  [ "${inflight:-1}" = "0" ] && { echo "drain: no requests in flight (waited ${waited} s)"; exit 0; }
  [ "$waited" -ge "$DRAIN_MAX_SECONDS" ] && { echo "drain: $inflight still in flight after ${waited} s" >&2; exit 1; }
  sleep 5; waited=$((waited + 5))
done
