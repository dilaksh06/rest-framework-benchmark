#!/usr/bin/env python3
"""Sample CPU time and memory of the API and database containers once per second.

Usage: sampler.py <api_cgroup_dir> <db_cgroup_dir> <out.csv>
Runs until SIGTERM/SIGINT. One process, no subprocesses (it runs on the k6 CPUs).

Columns
  t              seconds since start (monotonic clock)
  api_cpu_usec   cumulative CPU time of the API container (cgroup v2 cpu.stat usage_usec)
  api_mem        memory.current - inactive_file  (= what "docker stats" shows)
  db_cpu_usec, db_mem   the same for the database container
  host_busy, host_total cumulative jiffies of all CPUs from /proc/stat
"""
import signal
import sys
import time

api, db, out = sys.argv[1], sys.argv[2], sys.argv[3]
running = True


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)


def cpu_usec(cg):
    with open(cg + "/cpu.stat") as f:
        for line in f:
            if line.startswith("usage_usec "):
                return int(line.split()[1])
    raise RuntimeError("usage_usec missing in " + cg)


def mem(cg):
    with open(cg + "/memory.current") as f:
        current = int(f.read())
    inactive = 0
    with open(cg + "/memory.stat") as f:
        for line in f:
            if line.startswith("inactive_file "):
                inactive = int(line.split()[1])
                break
    return max(current - inactive, 0)


def host():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:9]]   # user..steal
    idle = v[3] + v[4]                                    # idle + iowait
    return sum(v) - idle, sum(v)


with open(out, "w", buffering=1) as f:
    f.write("t,api_cpu_usec,api_mem,db_cpu_usec,db_mem,host_busy,host_total\n")
    t0 = time.monotonic()
    k = 0
    while running:
        t = time.monotonic() - t0
        try:
            hb, ht = host()
            f.write(f"{t:.3f},{cpu_usec(api)},{mem(api)},{cpu_usec(db)},{mem(db)},{hb},{ht}\n")
        except (OSError, ValueError, RuntimeError) as e:   # e.g. container just stopped
            sys.stderr.write(f"sample at {t:.1f}s skipped: {e}\n")
        k += 1
        delay = t0 + k - time.monotonic()                 # fixed 1 s grid, no drift
        if delay > 0:
            time.sleep(delay)
