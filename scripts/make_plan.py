#!/usr/bin/env python3
"""Build the randomised run plan of the main experiment (Step 07).

  make_plan.py <levels.csv> <capacity.csv> <seed> > results/main/plan.csv

equal-load : 10 blocks; each block = every (framework, endpoint, level) once
             (3 x 6 x 4 = 72 runs) in its own random order      -> 720 runs
capacity   : 5 blocks; each block = every (framework, endpoint) once at the
             framework's own 250 ms capacity (18 runs), random order -> 90 runs
The seed is stored in the plan so the order can be reproduced.
"""
import csv
import random
import sys

FWS = ["express", "nestjs", "fastapi"]
levels = list(csv.DictReader(open(sys.argv[1])))
caps = list(csv.DictReader(open(sys.argv[2])))
seed = int(sys.argv[3])
rng = random.Random(seed)

rows = []
equal = [(fw, l["endpoint"], int(l["level"]), int(l["rate"])) for fw in FWS for l in levels]
assert len(equal) == 72, len(equal)
for b in range(1, 11):
    order = equal[:]
    rng.shuffle(order)
    for pos, (fw, ep, lvl, rate) in enumerate(order, 1):
        rows.append(("equal", b, pos, fw, ep, f"{lvl}%", rate))
cap = [(c["framework"], c["endpoint"], int(c["rate"])) for c in caps]
assert len(cap) == 18 and all(r > 0 for _, _, r in cap), cap
for b in range(1, 6):
    order = cap[:]
    rng.shuffle(order)
    for pos, (fw, ep, rate) in enumerate(order, 1):
        rows.append(("capacity", b, pos, fw, ep, "cap", rate))

w = csv.writer(sys.stdout, lineterminator="\n")
w.writerow(["run_id", "experiment", "block", "pos", "framework", "endpoint", "level", "rate", "seed"])
for i, r in enumerate(rows, 1):
    w.writerow([f"{i:04d}"] + list(r) + [seed])
