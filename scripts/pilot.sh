#!/usr/bin/env bash
# Pilot for ONE framework and endpoint (Step 06):
#   fresh stack -> 30 s warm-up at the start rate -> 60 s steps, doubling the
#   rate until a step fails -> two halving (bisection) steps -> stack down.
# A step passes under the 1 s criterion (pilot_report.py). The 250 ms
# objective is applied afterwards to the same data (pilot_report.py report).
#
# Usage: scripts/pilot.sh <express|nestjs|fastapi> <endpoint> <start_rate>
#        PILOT_DIR (default results/pilot) is set by pilot_all.sh
set -uo pipefail
cd "$(dirname "$0")/.."
. scripts/lib.sh

FW=$1; EP=$2; START=$3
STEP_S=${STEP_S:-60}
WARM_S=${WARM_S:-30}
MAX_RATE=${MAX_RATE:-64000}
PILOT_DIR=${PILOT_DIR:-results/pilot}
OUT="$PILOT_DIR/$FW/$EP"
mkdir -p "$OUT"

preflight
stack_up "$FW"
echo "$(date -R) $FW $EP start=$START api=$API_IP" >> "$PILOT_DIR/pilot.log"

k6_run "$EP" "$START" "$WARM_S" w "$OUT/warmup" || die "warm-up k6 failed"

i=0
step() {                       # step <rate>  -> 0 pass / 1 fail
  i=$((i + 1))
  local p="$OUT/rate_$1"
  k6_run "$EP" "$1" "$STEP_S" "s$i" "$p" || echo "k6 exit code $? at $1" >> "$PILOT_DIR/pilot.log"
  python3 scripts/pilot_report.py check "$p" "$1" "$STEP_S" | tee -a "$PILOT_DIR/pilot.log"
  return "${PIPESTATUS[0]}"
}

rate=$START; last_pass=0; first_fail=0
while :; do
  if step "$rate"; then
    last_pass=$rate; rate=$((rate * 2))
    [ "$rate" -gt "$MAX_RATE" ] && break
  else
    first_fail=$rate; break
  fi
done

if [ "$first_fail" -gt 0 ] && [ "$last_pass" -gt 0 ]; then
  lo=$last_pass; hi=$first_fail
  for _ in 1 2; do
    mid=$(( (lo + hi) / 2 ))
    { [ "$mid" -le "$lo" ] || [ "$mid" -ge "$hi" ]; } && break
    if step "$mid"; then lo=$mid; else hi=$mid; fi
  done
  last_pass=$lo; first_fail=$hi
fi

echo "$FW $EP last_pass=$last_pass first_fail=$first_fail" | tee -a "$PILOT_DIR/pilot.log"
stack_down "$FW"
