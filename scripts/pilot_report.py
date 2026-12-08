#!/usr/bin/env python3
"""Pilot evaluation (Step 06).

  pilot_report.py check <prefix> <rate> <seconds>
      prints one table row for a step; exit 0 if it passes the 1 s criterion
  pilot_report.py report <pilot_dir>
      writes table.txt, summary.txt, levels.csv, capacity.csv into <pilot_dir>

A step passes if  achieved >= 95 % of the target rate, failed requests < 1 %,
dropped iterations < 1 % of the planned requests and p99 < limit
(1000 ms = saturation; 250 ms = service-level objective).
"""
import csv
import glob
import json
import math
import os
import re
import sys

SAT_MS, SLO_MS = 1000.0, 250.0
API_MAX = DB_MAX = 200.0          # % of one CPU (2 logical CPUs each)
FLAG_AT = 0.90


def resources(path):
    """mean / peak CPU % and peak memory (MiB) of API and DB from the 1 s samples"""
    rows = [r for r in csv.DictReader(open(path)) if all(r.values())]
    out = {}
    for who in ("api", "db"):
        pct = []
        for a, b in zip(rows, rows[1:]):
            dt = float(b["t"]) - float(a["t"])
            if dt > 0:
                pct.append((int(b[f"{who}_cpu_usec"]) - int(a[f"{who}_cpu_usec"])) / dt / 1e4)
        mem = [int(r[f"{who}_mem"]) / 2**20 for r in rows]
        out[who] = (sum(pct) / len(pct) if pct else math.nan, max(pct, default=math.nan),
                    max(mem, default=math.nan))
    return out


def step(prefix, rate, seconds):
    s = json.load(open(prefix + ".json"))
    m = s["metrics"]
    lat = m["http_req_duration"]["values"]
    reqs = m["http_reqs"]["values"]["count"]
    failed = m.get("http_req_failed", {}).get("values", {}).get("rate", 0.0)
    dropped = m.get("dropped_iterations", {}).get("values", {}).get("count", 0)
    vus = m["vus_max"]["values"]["max"]
    vus_cfg = s.get("max_vus_configured", vus)
    try:
        k6cpu = float(open(prefix + ".k6cpu").read().split()[-1].rstrip("%"))
    except Exception:
        k6cpu = math.nan
    res = resources(prefix + ".res.csv")
    achieved = reqs / seconds
    base = achieved >= 0.95 * rate and failed < 0.01 and dropped < 0.01 * rate * seconds
    r = dict(rate=rate, achieved=achieved, p50=lat["med"], p95=lat["p(95)"], p99=lat["p(99)"],
             err=100 * failed, dropped=dropped, vus=vus, vus_cfg=vus_cfg, k6=k6cpu,
             api=res["api"][0], api_peak=res["api"][1], api_mem=res["api"][2],
             db=res["db"][0], db_peak=res["db"][1], db_mem=res["db"][2],
             sat=base and lat["p(99)"] < SAT_MS, slo=base and lat["p(99)"] <= SLO_MS)
    flags = []
    if r["api"] >= FLAG_AT * API_MAX: flags.append("API")
    if r["db"] >= FLAG_AT * DB_MAX: flags.append("DB")
    if vus >= vus_cfg and dropped > 0: flags.append("VU-MAX")   # all VUs busy and still short
    if not r["sat"] and not ({"API", "DB"} & set(flags)): flags.append("LOADGEN?")
    r["flags"] = ",".join(flags) or "-"
    return r


HEAD = (f"{'fw':8} {'endpoint':12} {'rate':>6} {'achieved':>9} {'p50':>8} {'p95':>8} {'p99':>8} "
        f"{'err%':>5} {'drop':>6} {'vus':>9} {'k6%':>4} {'api%':>4} {'db%':>4} {'apiMiB':>6} "
        f"{'1s':>4} {'250ms':>5}  flags")


def row(fw, ep, r):
    return (f"{fw:8} {ep:12} {r['rate']:>6} {r['achieved']:>9.1f} {r['p50']:>8.2f} {r['p95']:>8.2f} "
            f"{r['p99']:>8.2f} {r['err']:>5.2f} {r['dropped']:>6} {r['vus']:>4}/{r['vus_cfg']:<4} "
            f"{r['k6']:>4.0f} {r['api']:>4.0f} {r['db']:>4.0f} {r['api_mem']:>6.0f} "
            f"{'PASS' if r['sat'] else 'FAIL':>4} {'PASS' if r['slo'] else 'FAIL':>5}  {r['flags']}")


def report(pdir):
    rows = []
    for f in glob.glob(f"{pdir}/*/*/rate_*.json"):
        fw, ep = f.split("/")[-3], f.split("/")[-2]
        rate = int(re.search(r"rate_(\d+)\.json$", f).group(1))
        r = step(f[:-5], rate, int(os.environ.get("STEP_S", "60")))
        r.update(fw=fw, ep=ep)
        rows.append(r)
    order = {"express": 0, "nestjs": 1, "fastapi": 2}
    rows.sort(key=lambda r: (order.get(r["fw"], 9), r["ep"], r["rate"]))

    with open(f"{pdir}/table.txt", "w") as t:
        t.write(f"# pass: achieved>=95%, err<1%, dropped<1%, p99 < 1 s (1s) / <= 250 ms (250ms)\n"
                f"# flags: API/DB = mean CPU >= {FLAG_AT:.0%} of 200 %; VU-MAX = all k6 VUs in use and requests dropped;\n"
                f"#        LOADGEN? = step failed although neither API nor DB was busy\n{HEAD}\n")
        for r in rows:
            t.write(row(r["fw"], r["ep"], r) + "\n")

    caps = {}
    with open(f"{pdir}/summary.txt", "w") as s:
        s.write(f"{'fw':8} {'endpoint':12} {'cap_1s':>7} {'cap_250ms':>9}  {'flags at first fail':22} notes\n")
        for key in sorted({(r["fw"], r["ep"]) for r in rows}, key=lambda k: (order.get(k[0], 9), k[1])):
            lv = [r for r in rows if (r["fw"], r["ep"]) == key]
            c1 = max([r["rate"] for r in lv if r["sat"]], default=0)
            c250 = max([r["rate"] for r in lv if r["slo"]], default=0)
            fails = [r for r in lv if not r["sat"] and r["rate"] > c1]
            ff = min(fails, key=lambda r: r["rate"])["flags"] if fails else "(no failing step)"
            notes = []
            if any(not r["slo"] and r["rate"] < c250 for r in lv): notes.append("non-monotonic-250ms")
            if any(not r["sat"] and r["rate"] < c1 for r in lv): notes.append("non-monotonic-1s")
            if c250 == 0: notes.append("no step met 250ms")
            caps[key] = c250
            s.write(f"{key[0]:8} {key[1]:12} {c1:>7} {c250:>9}  {ff:22} {' '.join(notes)}\n")

        s.write("\n# Equal-load levels = 25/50/75/100 % of the SLOWEST framework's 250 ms capacity\n")
        with open(f"{pdir}/levels.csv", "w") as lf:
            lf.write("endpoint,level,rate\n")
            for ep in ["health", "user_by_id", "me", "create_user", "list_users", "login"]:
                c = [v for (fw, e), v in caps.items() if e == ep]
                if not c: continue
                base = min(c)
                lv = [max(1, round(base * p / 100)) for p in (25, 50, 75, 100)]
                s.write(f"{ep:12} slowest_cap={base:>6}  levels={lv}\n")
                for p, v in zip((25, 50, 75, 100), lv):
                    lf.write(f"{ep},{p},{v}\n")
        with open(f"{pdir}/capacity.csv", "w") as cf:
            cf.write("framework,endpoint,rate\n")
            for (fw, ep), v in sorted(caps.items(), key=lambda kv: (order.get(kv[0][0], 9), kv[0][1])):
                cf.write(f"{fw},{ep},{v}\n")
    print(open(f"{pdir}/summary.txt").read())


if __name__ == "__main__":
    if sys.argv[1] == "check":
        prefix, rate, secs = sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
        r = step(prefix, rate, secs)
        print(row(prefix.split("/")[-3], prefix.split("/")[-2], r))
        sys.exit(0 if r["sat"] else 1)
    elif sys.argv[1] == "report":
        report(sys.argv[2])
