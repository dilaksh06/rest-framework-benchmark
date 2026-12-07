#!/usr/bin/env bash
# Usage: sudo scripts/bench_mode.sh on|off      scripts/bench_mode.sh status|check
# Works with intel_pstate (no_turbo file) and acpi-cpufreq / intel_cpufreq (boost file).
CPU=/sys/devices/system/cpu
DRV=$(cat $CPU/cpu0/cpufreq/scaling_driver)
if   [ -e $CPU/intel_pstate/no_turbo ]; then TF=$CPU/intel_pstate/no_turbo; T_OFF=1; T_ON=0
elif [ -e $CPU/cpufreq/boost ];         then TF=$CPU/cpufreq/boost;        T_OFF=0; T_ON=1
else TF=""; fi
turbo() { [ -z "$TF" ] && { echo unknown; return; }; [ "$(cat $TF)" = "$T_OFF" ] && echo off || echo on; }
gov()   { cat $CPU/cpu0/cpufreq/scaling_governor; }
case "${1:-status}" in
  on)  echo performance | tee $CPU/cpu*/cpufreq/scaling_governor >/dev/null
       [ -n "$TF" ] && echo $T_OFF > $TF ;;
  off) if [ "$DRV" = intel_pstate ]; then G=powersave; else G=schedutil; fi
       echo $G | tee $CPU/cpu*/cpufreq/scaling_governor >/dev/null
       [ -n "$TF" ] && echo $T_ON > $TF ;;
  check) [ "$(gov)" = performance ] && [ "$(turbo)" = off ]; exit $? ;;
esac
echo "driver: $DRV  governor: $(gov)  turbo: $(turbo)  max_freq: $(cat $CPU/cpu0/cpufreq/scaling_max_freq) kHz"
