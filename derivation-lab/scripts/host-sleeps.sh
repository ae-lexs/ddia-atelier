#!/bin/sh
# Print the host's sleep intervals that overlap [FROM, TO] (Unix seconds), one
# per line: "start end" in Unix seconds. While the host sleeps, the Docker VM
# and everything in it is frozen.
#
# Declared host dependency: reads the macOS power log (`pmset -g log`, built in). Each sleep is a
# line "<date> <time> <tz> Sleep ... Entering Sleep state ... <N> secs".
# Elsewhere it prints "unchecked" and exits 0.
#
#   scripts/host-sleeps.sh FROM TO
set -eu

FROM=${1:?FROM (Unix seconds) is required}
TO=${2:?TO (Unix seconds) is required}

command -v pmset >/dev/null 2>&1 || { echo "unchecked"; exit 0; }

# "<date> <time> <tz>" to Unix seconds: BSD date (macOS) takes -j -f, GNU date takes -d.
to_epoch() {
  if date -j -f '%Y-%m-%d %H:%M:%S %z' "$1" +%s 2>/dev/null; then :; else date -d "$1" +%s; fi
}

pmset -g log | grep -E '^[0-9-]+ [0-9:]+ [-+][0-9]{4} Sleep +.*Entering Sleep state.* [0-9]+ secs' \
  | while read -r d t z rest; do
      start=$(to_epoch "$d $t $z")
      secs=$(echo "$rest" | sed -n 's/.* \([0-9][0-9]*\) secs.*/\1/p')
      end=$((start + secs))
      if [ "$end" -ge "$FROM" ] && [ "$start" -le "$TO" ]; then echo "$start $end"; fi
    done
exit 0
