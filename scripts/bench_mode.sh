#!/usr/bin/env bash
# Usage: sudo scripts/bench_mode.sh on|off      scripts/bench_mode.sh status|check
#  on : performance governor, turbo off, and all user-session programs (desktop,
#       terminal, browser, k6) confined to the load-generator CPUs 1,3,5,7, so
#       that only the containers run on 0,4 (API) and 2,6 (database).
#  off: back to normal (schedutil/powersave, turbo on, user programs on all CPUs).
# Works with intel_pstate (no_turbo file) and acpi-cpufreq / intel_cpufreq (boost file).
# The user.slice setting is --runtime: a reboot also undoes it.
CPU=/sys/devices/system/cpu
USER_CPUS="1,3,5,7"
DRV=$(cat $CPU/cpu0/cpufreq/scaling_driver)
if   [ -e $CPU/intel_pstate/no_turbo ]; then TF=$CPU/intel_pstate/no_turbo; T_OFF=1; T_ON=0
elif [ -e $CPU/cpufreq/boost ];         then TF=$CPU/cpufreq/boost;        T_OFF=0; T_ON=1
else TF=""; fi
turbo() { [ -z "$TF" ] && { echo unknown; return; }; [ "$(cat $TF)" = "$T_OFF" ] && echo off || echo on; }
gov()   { cat $CPU/cpu0/cpufreq/scaling_governor; }
ucpus() { cat /sys/fs/cgroup/user.slice/cpuset.cpus.effective 2>/dev/null || echo all; }
case "${1:-status}" in
  on)  echo performance | tee $CPU/cpu*/cpufreq/scaling_governor >/dev/null
       [ -n "$TF" ] && echo $T_OFF > $TF
       systemctl set-property --runtime user.slice AllowedCPUs=$USER_CPUS ;;
  off) if [ "$DRV" = intel_pstate ]; then G=powersave; else G=schedutil; fi
       echo $G | tee $CPU/cpu*/cpufreq/scaling_governor >/dev/null
       [ -n "$TF" ] && echo $T_ON > $TF
       systemctl set-property --runtime user.slice AllowedCPUs= ;;
  check) [ "$(gov)" = performance ] && [ "$(turbo)" = off ] && [ "$(ucpus)" = "$USER_CPUS" ]; exit $? ;;
esac
echo "driver: $DRV  governor: $(gov)  turbo: $(turbo)  max_freq: $(cat $CPU/cpu0/cpufreq/scaling_max_freq) kHz  user.slice CPUs: $(ucpus)"
