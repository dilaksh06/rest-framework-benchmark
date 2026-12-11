#!/usr/bin/env bash
# All profiling runs (Step 09), about 35 minutes. Benchmark mode must be on.
# FastAPI first: py-spy needs sudo, and the sudo password is asked once at the start.
# Endpoints at their 50 % load level (as Table VI); POST /login is left out because
# its time is spent in bcrypt in all three frameworks.
set -uo pipefail
cd "$(dirname "$0")/.."
sudo -v || exit 1
declare -A RATE=( [health]=3500 [user_by_id]=1250 [list_users]=800 [create_user]=1000 [me]=1000 )
for fw in fastapi express nestjs; do
  for ep in health user_by_id list_users create_user me; do
    [ "$fw" = fastapi ] && { sudo -n true 2>/dev/null || sudo -v; }
    scripts/profile_one.sh "$fw" "$ep" "${RATE[$ep]}" || echo "FAILED $fw $ep"
    sleep 10
  done
done
echo "profiling done"
