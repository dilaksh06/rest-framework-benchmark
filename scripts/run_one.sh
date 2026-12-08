#!/usr/bin/env bash
# ONE measured run (Step 07, paper Section IV-F):
#  1) fresh database + API containers, reseeded
#  2) idle memory: 5 s of samples before any load
#  3) warm-up 60 s (discarded)            -> warmup.*
#  4) measurement 180 s with 1 s samples  -> measure.*
#  5) remove all containers incl. the database volume
# The 20 s pause between runs is done by run_campaign.sh.
#
# Usage: scripts/run_one.sh <outdir> <framework> <endpoint> <rate>
# (fresh database every run -> the same e-mails (tags w / m) for every framework)
set -uo pipefail
cd "$(dirname "$0")/.."
. scripts/lib.sh

OUT=$1; FW=$2; EP=$3; RATE=$4
WARM_S=${WARM_S:-60}
MEAS_S=${MEAS_S:-180}
mkdir -p "$OUT"
temp() { sensors 2>/dev/null | awk '/^Package id 0:/{gsub(/[+°C]/,"",$4); print $4; exit}'; }

preflight
T0=$(date -Is); TEMP0=$(temp)
stack_up "$FW"

# idle memory (API and DB), 5 samples
taskset -c "$K6_CPUS" python3 scripts/sampler.py "$API_CG" "$DB_CG" "$OUT/idle.res.csv" &
sp=$!; sleep 5.5; kill -TERM "$sp"; wait "$sp" 2>/dev/null

k6_run "$EP" "$RATE" "$WARM_S" w "$OUT/warmup"  || { stack_down "$FW"; die "warm-up k6 failed"; }
k6_run "$EP" "$RATE" "$MEAS_S" m "$OUT/measure" || { stack_down "$FW"; die "measure k6 failed"; }

stack_down "$FW"
T1=$(date -Is); TEMP1=$(temp)
cat > "$OUT/meta.json" <<JSON
{"framework":"$FW","endpoint":"$EP","rate":$RATE,"warm_s":$WARM_S,"meas_s":$MEAS_S,
 "start":"$T0","end":"$T1","cpu_temp_start":"${TEMP0}","cpu_temp_end":"${TEMP1}",
 "api_ip":"$API_IP","git":"$(git rev-parse --short HEAD)","kernel":"$(uname -r)"}
JSON
touch "$OUT/done"
