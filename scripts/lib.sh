#!/usr/bin/env bash
# Shared helpers for pilot.sh (Step 06) and run_one.sh (Step 07). Source it:
#   . scripts/lib.sh
# CPU plan (i7-4790): API 0,4 | DB 2,6 | k6 + sampler + OS 1,3,5,7

K6_CPUS="1,3,5,7"
API_CPU_MAX=200          # % of one CPU: the API container has 2 logical CPUs
DB_CPU_MAX=200

die() { echo "ERROR: $*" >&2; exit 1; }

# Preconditions for any measurement
preflight() {
  scripts/bench_mode.sh check || die "benchmark mode is off: run  sudo scripts/bench_mode.sh on"
  ulimit -n 65535 2>/dev/null || ulimit -n "$(ulimit -Hn)"
  [ "$(ulimit -n)" -ge 16384 ] || die "open-file limit too low: $(ulimit -n)"
  command -v k6 >/dev/null || die "k6 missing"
  [ -f .env ] || die ".env missing"
}

# Fresh database + API (frozen images only). Sets API_IP, API_CG, DB_CG.
stack_up() {
  local fw=$1
  docker compose --profile "$fw" down -v >/dev/null 2>&1
  [ -z "$(docker ps -aq --filter label=com.docker.compose.project=rest-framework-benchmark)" ] \
    || die "old project containers still present"
  docker compose --profile "$fw" up -d --wait --no-build --pull never >/dev/null 2>&1 \
    || die "stack $fw did not become healthy"
  API_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' benchmark-api)
  [[ "$API_IP" =~ ^[0-9.]+$ ]] || die "no API IP"
  local n
  n=$(docker exec benchmark-db psql -U bench -d bench -XtAc "SELECT count(*) FROM users")
  [ "$n" = "10000" ] || die "seed count is $n, not 10000"
  API_CG=$(cgroup_of benchmark-api)
  DB_CG=$(cgroup_of benchmark-db)
}

stack_down() { docker compose --profile "$1" down -v >/dev/null 2>&1; }

# cgroup v2 directory of a running container
cgroup_of() {
  local pid rel
  pid=$(docker inspect -f '{{.State.Pid}}' "$1")
  rel=$(awk -F: '$1=="0"{print $3}' "/proc/$pid/cgroup")
  [ -r "/sys/fs/cgroup$rel/cpu.stat" ] || die "no cgroup for $1"
  echo "/sys/fs/cgroup$rel"
}

# One k6 run with resource sampling.
#   k6_run <endpoint> <rate> <seconds> <tag> <prefix>
# writes <prefix>.json (k6 summary), <prefix>.res.csv (1 s samples),
#        <prefix>.k6cpu (k6 CPU %, GNU time), <prefix>.log (k6 output)
k6_run() {
  local ep=$1 rate=$2 secs=$3 tag=$4 prefix=$5 sp rc
  taskset -c "$K6_CPUS" python3 scripts/sampler.py "$API_CG" "$DB_CG" "$prefix.res.csv" &
  sp=$!
  /usr/bin/time -f '%P' -o "$prefix.k6cpu" \
    taskset -c "$K6_CPUS" k6 run -q --no-usage-report \
      -e BASE_URL="http://$API_IP:8080" -e ENDPOINT="$ep" -e RATE="$rate" \
      -e DURATION="${secs}s" -e TAG="$tag" -e SUMMARY="$prefix.json" \
      k6/bench.js > "$prefix.log" 2>&1
  rc=$?
  kill -TERM "$sp" 2>/dev/null; wait "$sp" 2>/dev/null
  [ -s "$prefix.json" ] || die "k6 wrote no summary ($prefix.log)"
  return $rc     # k6 exit code (non-zero only if k6 itself failed)
}
