#!/usr/bin/env bash
# ONE profiling run (Step 09): fresh stack, 30 s warm-up (not profiled),
# then 60 s of load at a constant rate while the API is profiled.
#   Node.js : V8 sampling profiler, 1 ms interval, each worker -> <pid>.cpuprofile
#   FastAPI : py-spy from the host, 250 Hz, all workers -> pyspy_raw.txt (folded stacks)
# Profiling runs are separate from the measured runs (profilers add overhead).
#
# Usage: scripts/profile_one.sh <express|nestjs|fastapi> <endpoint> <rate>
set -uo pipefail
cd "$(dirname "$0")/.."
. scripts/lib.sh
export COMPOSE_FILE=docker-compose.yml:docker-compose.profiling.yml

FW=$1; EP=$2; RATE=$3
WARM_S=${WARM_S:-30}
PROF_S=${PROF_S:-60}
PYSPY=${PYSPY:-$HOME/venvs/analysis/bin/py-spy}
OUT=results/profiling/$FW/$EP
[ -e "$OUT" ] && die "$OUT exists - never overwrite profiling data"
mkdir -p "$OUT" profiling/out results
rm -f profiling/out/*.cpuprofile

# LOCK: one profiling run at a time (and never while the campaign runs)
exec 9> results/.profile.lock
flock -n 9 || die "another profiling run is in progress - not starting a second one"

preflight
stack_up "$FW" 9>&-
k6_run "$EP" "$RATE" "$WARM_S" w "$OUT/warmup" 9>&- || { stack_down "$FW"; die "warm-up failed"; }

if [ "$FW" = fastapi ]; then
  # the uvicorn parent itself (not docker-init, whose command line also contains the text)
  parent=$(pgrep -o -f 'python[0-9.]* .*uvicorn app.main:app') || { stack_down "$FW"; die "uvicorn not found"; }
  sudo -n "$PYSPY" record --subprocesses --pid "$parent" --rate 250 --duration "$PROF_S" \
       --nonblocking --format raw --output "$OUT/pyspy_raw.txt" > "$OUT/pyspy.log" 2>&1 &
  pp=$!
else
  docker exec benchmark-api node /prof/signal.js SIGUSR2 > "$OUT/signal.log" 2>&1
fi
sleep 1

k6_run "$EP" "$RATE" "$PROF_S" m "$OUT/measure" 9>&- || { stack_down "$FW"; die "profiled run failed"; }

if [ "$FW" = fastapi ]; then
  wait "$pp"
  sudo -n chown "$(id -u):$(id -g)" "$OUT/pyspy_raw.txt"
  [ -s "$OUT/pyspy_raw.txt" ] || { stack_down "$FW"; die "py-spy wrote nothing (see $OUT/pyspy.log)"; }
else
  docker exec benchmark-api node /prof/signal.js SIGTERM workers >> "$OUT/signal.log" 2>&1
  sleep 5
  ls profiling/out/*.cpuprofile >/dev/null 2>&1 || { stack_down "$FW"; die "no .cpuprofile written"; }
  mv profiling/out/*.cpuprofile "$OUT/"
fi
stack_down "$FW"
echo "$FW $EP $RATE: $(ls "$OUT" | tr '\n' ' ')"
