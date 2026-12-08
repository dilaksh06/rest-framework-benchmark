#!/usr/bin/env bash
# Progress of the main experiment: done / total, failures, estimated finish.
cd "$(dirname "$0")/.."
MAIN=${MAIN:-results/main}
total=$(($(wc -l < "$MAIN/plan.csv") - 1))
done_n=$(ls "$MAIN"/runs/*/done 2>/dev/null | wc -l)
failed=$(grep -c FAILED "$MAIN/campaign.log" 2>/dev/null)
echo "done $done_n / $total   (FAILED lines in log: ${failed:-0})"
if [ "$done_n" -ge 2 ]; then
  first=$(ls -tr "$MAIN"/runs/*/done | head -1); last=$(ls -tr "$MAIN"/runs/*/done | tail -1)
  per=$(( ($(stat -c %Y "$last") - $(stat -c %Y "$first")) / (done_n - 1) ))
  echo "about $per s per run; estimated finish: $(date -d "@$(( $(date +%s) + per * (total - done_n) ))" '+%a %d %b %H:%M')"
fi
pgrep -f run_campaign.sh >/dev/null && echo "campaign process: RUNNING" || echo "campaign process: NOT running"
tail -n 3 "$MAIN/campaign.log"
