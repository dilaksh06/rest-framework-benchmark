# REST framework benchmark: Express.js, NestJS and FastAPI

Replication package for the paper

> D. Kamalathasan and S. Vijayanathan, "Framework Overhead in Practice: A Comparative Performance
> Study of Express.js, NestJS and FastAPI REST APIs."

Archived version: [doi:10.5281/zenodo.25079558](https://doi.org/10.5281/zenodo.25079558)

The package contains three functionally identical REST APIs, the PostgreSQL
database, the k6 load tests, the scripts that ran the experiments, **all raw
measurements** (pilot, 810 runs of the main experiment, 15 profiled runs) and
the analysis scripts that produce every table and figure of the paper.

## What was measured

| | Express.js | NestJS | FastAPI |
|---|---|---|---|
| Framework | Express 5.3.0 | NestJS 12.6.3 (Express adapter) | FastAPI 0.165.2, Starlette 1.10.0 |
| Runtime | Node.js 26.13.1 | Node.js 26.13.1 | CPython 3.14.10, Uvicorn 0.55.0 (uvloop, httptools) |
| Validation | express-validator 7.3.2 | class-validator 0.15.1 | Pydantic 2.14.4 |
| Database driver | pg 8.23.1 | pg 8.23.1 | asyncpg 0.32.0 |
| Processes | 2 workers (cluster) | 2 workers (cluster) | 2 Uvicorn workers |

Six endpoints, specified in [API_CONTRACT.md](API_CONTRACT.md):
`GET /health`, `GET /users/:id`, `GET /users?page=`, `POST /users`,
`POST /login` (bcrypt) and `GET /me` (JWT). All three implementations return
byte-identical responses (`scripts/contract_check.sh`, outputs in
`results/contract_*.txt`).

## Folder layout

```
apis/                 the three implementations (express-api, nestjs-api, fastapi-api)
db/                   schema and seed (10,000 users)
docker-compose.yml    database + one API at a time (profiles express | nestjs | fastapi)
docker-compose.profiling.yml   overlay used only for the Node.js profiling runs
k6/bench.js           load test (open model, constant arrival rate)
scripts/              benchmark mode, pilot, run plan, campaign, profiling, contract check
profiling/            V8 profiler preload and signal helper (Node.js)
analysis/             analyze.py (Tables V-VII, Figs. 1-3), profiles.py, fig4_layer_shares.py
docs/                 hardware, software versions, image digests
results/pilot/        pilot capacity steps and the derived load levels
results/main/         run plan and all 810 runs (one folder per run)
results/analysis/     tables and figures of the paper
results/profiling/    profiles, flame graphs (.svg) and layer attribution (Fig. 4)
```

## Test machine

HP ProDesk 400 G2 MT, Intel Core i7-4790 (4 cores / 8 threads, 3.6 GHz,
Turbo Boost off, performance governor), 8 GB RAM, Ubuntu 26.04.1, kernel
7.0.0-48, Docker 29.10.1, k6 2.4.0. CPU pinning: API on CPUs 0,4, database on
2,6, k6 and everything else on 1,3,5,7. Details in `docs/hardware.txt`,
`docs/versions.txt` and `docs/images.txt` (images pinned by digest).

## Reproducing the analysis only (no load tests needed)

Every table and figure can be regenerated from the raw data in `results/`:

```bash
python3 -m venv ~/venvs/analysis
~/venvs/analysis/bin/pip install pandas==3.1.1 scipy==1.18.1 matplotlib==3.11.2
~/venvs/analysis/bin/python analysis/analyze.py results/main results/analysis
~/venvs/analysis/bin/python analysis/profiles.py results/profiling results/analysis/table6_resources.csv
~/venvs/analysis/bin/python analysis/fig4_layer_shares.py results/profiling results/analysis
```

## Repeating the experiments

Requirements: Linux with cgroup v2, Docker with Compose, k6, Python 3, and a
CPU with at least 4 cores / 8 threads (or change the pinning in
`docker-compose.yml` and `scripts/bench_mode.sh`).

1. `cp .env.example .env` and set a random `JWT_SECRET`.
2. Benchmark mode: `sudo scripts/bench_mode.sh on` (check with
   `scripts/bench_mode.sh status`; undo with `sudo scripts/bench_mode.sh off`
   or a reboot).
3. Contract check, for each framework: start the stack and run
   `scripts/contract_check.sh <framework>`; the three outputs must be identical.
4. Pilot (about 3 h): `nohup scripts/pilot_all.sh > results/pilot_all.out 2>&1 &`
   writes the capacities and `results/pilot/levels.csv`, `capacity.csv`.
5. Run plan: `scripts/make_plan.py results/pilot/levels.csv results/pilot/capacity.csv 20261208 > results/main/plan.csv`
   (the seed 20261208 reproduces our run order).
6. Main experiment (about 2.5 days, resumable after a power cut or reboot):
   ```bash
   systemd-inhibit --what=sleep:idle:handle-lid-switch --who=rest-benchmark \
     --why="REST benchmark campaign" nohup scripts/run_campaign.sh > results/main/campaign.out 2>&1 &
   ```
   Progress: `scripts/campaign_status.sh`.
7. Profiling (about 35 min; py-spy needs sudo): `scripts/profile_all.sh`.
8. Analysis as above.

The scripts refuse to overwrite existing results; move or rename an existing
results folder before repeating a step. Incidents during our runs (two
repeated runs, a power failure, a failed first profiling pass) are recorded
in the run logs and described in the paper.

## Licence

Code: MIT ([LICENSE](LICENSE)). Measurement data and figures in `results/`:
CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)).

## Citation

See [CITATION.cff](CITATION.cff), or cite the archived version
doi:10.5281/zenodo.25079558.

Contact: Dilakshan Kamalathasan and Senthooran Vijayanathan, Department of Information and Communication
Technology, University of Vavuniya, Sri Lanka - kamalathasandilakshan@gmail.com
