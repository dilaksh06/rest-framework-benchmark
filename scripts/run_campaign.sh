#!/usr/bin/env bash
# Main experiment (Step 07): all runs of results/main/plan.csv, in plan order.
# RESUMABLE: a run with results/main/runs/<id>/done is skipped, so after a
# power cut or reboot simply start it again (benchmark mode on first).
# Each run: scripts/run_one.sh, then a 20 s pause.
#
# Start (keeps the PC awake while it runs):
#   systemd-inhibit --what=sleep:idle:handle-lid-switch --who=rest-benchmark \
#     --why="REST benchmark campaign" nohup scripts/run_campaign.sh > results/main/campaign.out 2>&1 &
set -uo pipefail
cd "$(dirname "$0")/.."
. scripts/lib.sh

MAIN=${MAIN:-results/main}
PLAN=$MAIN/plan.csv
LOG=$MAIN/campaign.log
PAUSE_S=${PAUSE_S:-20}
[ -f "$PLAN" ] || die "$PLAN missing (scripts/make_plan.py)"
mkdir -p "$MAIN/runs"
# LOCK: only one campaign at a time. Checked before anything touches a container.
exec 9> "$MAIN/.campaign.lock"
flock -n 9 || die "another campaign is already running - not starting a second one"
preflight

total=$(($(wc -l < "$PLAN") - 1))
echo "$(date -Is) campaign start/resume, git $(git rev-parse --short HEAD), $(ls "$MAIN"/runs/*/done 2>/dev/null | wc -l)/$total done" | tee -a "$LOG"

# Priming: start each framework once (not measured), so that file-cache charging
# after a reboot cannot inflate the memory of the first measured run.
for fw in express nestjs fastapi; do stack_up "$fw" 9>&-; sleep 3; stack_down "$fw" 9>&-; done
echo "$(date -Is) primed" >> "$LOG"

while IFS=, read -r id exp block pos fw ep level rate seed; do
  out="$MAIN/runs/$id"
  [ -f "$out/done" ] && continue
  scripts/bench_mode.sh check || { echo "$(date -Is) STOP: benchmark mode is off" | tee -a "$LOG"; exit 1; }
  rm -rf "$out"                                  # an interrupted run starts again from scratch
  echo "$(date -Is) run $id/$total $exp b$block $fw $ep $level $rate" >> "$LOG"
  if scripts/run_one.sh "$out" "$fw" "$ep" "$rate" < /dev/null 9>&- >> "$out.log" 2>&1; then
    tail -n 1 "$out/measure.log" >> "$LOG"
  else
    echo "$(date -Is) FAILED run $id (see $out.log) - will be retried on the next start" | tee -a "$LOG"
  fi
  sleep "$PAUSE_S"
done < <(tail -n +2 "$PLAN")
echo "$(date -Is) campaign end: $(ls "$MAIN"/runs/*/done 2>/dev/null | wc -l)/$total done" | tee -a "$LOG"
