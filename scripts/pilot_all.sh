#!/usr/bin/env bash
# Whole pilot: 3 frameworks x 6 endpoints, then the report.
# Usage (benchmark mode must be on):
#   nohup scripts/pilot_all.sh > results/pilot_all.out 2>&1 &
set -uo pipefail
cd "$(dirname "$0")/.."
. scripts/lib.sh

export PILOT_DIR=${PILOT_DIR:-results/pilot}
[ -e "$PILOT_DIR" ] && die "$PILOT_DIR exists - never overwrite pilot data"
mkdir -p "$PILOT_DIR"
preflight

declare -A START=( [health]=500 [user_by_id]=250 [me]=250 [create_user]=100 [list_users]=50 [login]=5 )

echo "$(date -R) pilot start, git $(git rev-parse --short HEAD)" | tee "$PILOT_DIR/pilot.log"
for fw in express nestjs fastapi; do
  for ep in health user_by_id me create_user list_users login; do
    scripts/pilot.sh "$fw" "$ep" "${START[$ep]}" || echo "$(date -R) FAILED $fw $ep" | tee -a "$PILOT_DIR/pilot.log"
    sleep 20
  done
done
echo "$(date -R) pilot end" | tee -a "$PILOT_DIR/pilot.log"
python3 scripts/pilot_report.py report "$PILOT_DIR"
