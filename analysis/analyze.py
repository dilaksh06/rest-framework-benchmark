#!/usr/bin/env python3
"""Step 08 - analysis of the main experiment (paper Sections IV-G, IV-H and V).

Usage:  python analysis/analyze.py results/main results/analysis

Reads every run in <main>/runs/<id>/ (k6 summary, 1 s resource samples, idle
samples, k6 CPU, meta) and writes to <out>/:
  runs.csv              one row per run: all metrics + quality flags
  quality.txt           checks: errors, drops, VU-MAX, k6 CPU, idle memory, temperature
  table5_throughput.csv median (IQR) throughput, equal load + capacity
  table5_latency.csv    median (IQR) p50 / p95 / p99 per configuration
  table6_resources.csv  API CPU/memory (mean, peak), idle memory, CPU per request
  table7_stats.csv      Mann-Whitney U (Holm) + Cliff's delta, every pair x endpoint x level x metric
  capacity.csv          capacity experiment per framework and endpoint
  fig1_throughput.(png|pdf)  maximum sustained throughput (capacity experiment)
  fig2_latency.(png|pdf)     p99 box plots per load level
  fig_cpu_per_request.(png|pdf)
"""
import csv
import json
import math
import os
import sys
from itertools import combinations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu

FWS = ["express", "nestjs", "fastapi"]
FW_LABEL = {"express": "Express.js", "nestjs": "NestJS", "fastapi": "FastAPI"}
FW_COLOR = {"express": "#0072B2", "nestjs": "#D55E00", "fastapi": "#009E73"}   # Okabe-Ito, colour-blind safe
EPS = ["health", "user_by_id", "list_users", "create_user", "login", "me"]
EP_LABEL = {"health": "GET /health", "user_by_id": "GET /users/:id", "list_users": "GET /users?page=",
            "create_user": "POST /users", "login": "POST /login", "me": "GET /me"}
LEVELS = ["25%", "50%", "75%", "100%"]
SLO_MS, SAT_MS = 250.0, 1000.0
ALPHA = 0.05


# ---------------------------------------------------------------- loading
def cpu_series(rows, col):
    """CPU % (of one CPU) between consecutive 1 s samples"""
    out = []
    for a, b in zip(rows, rows[1:]):
        dt = b["t"] - a["t"]
        if dt > 0:
            out.append((b[col] - a[col]) / dt / 1e4)
    return out


def read_samples(path):
    rows = []
    with open(path) as f:
        for r in csv.DictReader(f):
            if all(r.values()):
                rows.append({k: float(v) for k, v in r.items()})
    return rows


def load_run(rdir, plan_row):
    s = json.load(open(f"{rdir}/measure.json"))
    m = s["metrics"]
    meta = json.load(open(f"{rdir}/meta.json"))
    lat = m["http_req_duration"]["values"]
    meas = meta["meas_s"]
    res = read_samples(f"{rdir}/measure.res.csv")
    idle = read_samples(f"{rdir}/idle.res.csv")
    api_cpu, db_cpu = cpu_series(res, "api_cpu_usec"), cpu_series(res, "db_cpu_usec")
    MiB = 2 ** 20
    k6 = open(f"{rdir}/measure.k6cpu").read().split()[-1].rstrip("%")
    rate = int(plan_row["rate"])
    thr = m["iterations"]["values"]["count"] / meas
    r = dict(plan_row)
    r.update(
        rate=rate, throughput=thr,
        p50=lat["med"], p95=lat["p(95)"], p99=lat["p(99)"], lat_max=lat["max"],
        err_pct=100 * m["http_req_failed"]["values"]["rate"],
        dropped=m.get("dropped_iterations", {}).get("values", {}).get("count", 0),
        vus_max=m["vus_max"]["values"]["max"], vus_cfg=s.get("max_vus_configured"),
        k6_cpu=float(k6),
        api_cpu_mean=np.mean(api_cpu), api_cpu_peak=np.max(api_cpu),
        db_cpu_mean=np.mean(db_cpu), db_cpu_peak=np.max(db_cpu),
        api_mem_mean=np.mean([x["api_mem"] for x in res]) / MiB,
        api_mem_peak=np.max([x["api_mem"] for x in res]) / MiB,
        db_mem_peak=np.max([x["db_mem"] for x in res]) / MiB,
        api_mem_idle=np.median([x["api_mem"] for x in idle]) / MiB,
        db_mem_idle=np.median([x["db_mem"] for x in idle]) / MiB,
        samples=len(res),
        temp_start=float(meta["cpu_temp_start"] or "nan"), temp_end=float(meta["cpu_temp_end"] or "nan"),
        start=meta["start"], git=meta["git"],
    )
    # CPU time of the API per request (ms) = CPU-seconds per second / requests per second
    r["api_cpu_ms_per_req"] = r["api_cpu_mean"] / 100 / thr * 1000 if thr > 0 else math.nan
    base = thr >= 0.95 * rate and r["err_pct"] < 1 and r["dropped"] < 0.01 * rate * meas
    r["pass_sat"] = bool(base and r["p99"] < SAT_MS)
    r["pass_slo"] = bool(base and r["p99"] <= SLO_MS)
    r["vu_max_hit"] = bool(r["vus_max"] >= (r["vus_cfg"] or 1e9) and r["dropped"] > 0)
    return r


def load_all(main):
    plan = list(csv.DictReader(open(f"{main}/plan.csv")))
    rows = []
    for p in plan:
        rdir = f"{main}/runs/{p['run_id']}"
        if not os.path.exists(f"{rdir}/done"):
            sys.exit(f"run {p['run_id']} is not complete")
        rows.append(load_run(rdir, p))
    df = pd.DataFrame(rows)
    df["framework"] = pd.Categorical(df["framework"], FWS, ordered=True)
    df["endpoint"] = pd.Categorical(df["endpoint"], EPS, ordered=True)
    return df


# ---------------------------------------------------------------- statistics
def cliffs_delta(a, b):
    a, b = np.asarray(a), np.asarray(b)
    gt = (a[:, None] > b[None, :]).sum()
    lt = (a[:, None] < b[None, :]).sum()
    return (gt - lt) / (len(a) * len(b))


def magnitude(d):
    d = abs(d)
    return "negligible" if d < 0.147 else "small" if d < 0.33 else "medium" if d < 0.474 else "large"


def holm(p):
    p = np.asarray(p, float)
    order = np.argsort(p)
    adj = np.empty_like(p)
    running = 0.0
    m = len(p)
    for k, i in enumerate(order):
        running = max(running, (m - k) * p[i])
        adj[i] = min(running, 1.0)
    return adj


def stats_table(eq):
    """pairwise tests per endpoint x level; Holm correction within each metric
    (6 endpoints x 4 levels x 3 pairs = 72 tests per family)"""
    out = []
    for metric in ["p50", "p95", "p99", "api_cpu_mean", "api_mem_peak"]:
        rows = []
        for ep in EPS:
            for lv in LEVELS:
                g = eq[(eq.endpoint == ep) & (eq.level == lv)]
                for a, b in combinations(FWS, 2):
                    x = g[g.framework == a][metric].values
                    y = g[g.framework == b][metric].values
                    # exact distribution unless there are ties (then normal approximation)
                    ties = len(np.unique(np.concatenate([x, y]))) < len(x) + len(y)
                    p = mannwhitneyu(x, y, alternative="two-sided",
                                     method="asymptotic" if ties else "exact").pvalue
                    d = cliffs_delta(x, y)
                    rows.append(dict(metric=metric, endpoint=ep, level=lv, pair=f"{a} vs {b}",
                                     median_a=np.median(x), median_b=np.median(y),
                                     p_raw=p, delta=d, magnitude=magnitude(d)))
        adj = holm([r["p_raw"] for r in rows])
        for r, q in zip(rows, adj):
            r["p_holm"] = q
            r["significant"] = q < ALPHA
        out += rows
    return pd.DataFrame(out)


# ---------------------------------------------------------------- tables
def med_iqr(s):
    q1, q2, q3 = np.percentile(s, [25, 50, 75])
    return q2, q3 - q1


def summarise(df, metrics):
    rows = []
    for (fw, ep, lv), g in df.groupby(["framework", "endpoint", "level"], observed=True):
        r = dict(framework=fw, endpoint=ep, level=lv, rate=int(g.rate.iloc[0]), n=len(g),
                 pass_slo=int(g.pass_slo.sum()), pass_sat=int(g.pass_sat.sum()))
        for mt in metrics:
            r[f"{mt}_med"], r[f"{mt}_iqr"] = med_iqr(g[mt])
        rows.append(r)
    t = pd.DataFrame(rows)
    t["level"] = pd.Categorical(t["level"], LEVELS + ["cap"], ordered=True)
    return t.sort_values(["endpoint", "level", "framework"])


# ---------------------------------------------------------------- quality
def quality(df, out):
    eq, cap = df[df.experiment == "equal"], df[df.experiment == "capacity"]
    L = []
    w = L.append
    w(f"runs: {len(df)}  (equal {len(eq)}, capacity {len(cap)}); git versions {sorted(df.git.unique())}")
    w(f"resource samples per run: min {df.samples.min()}, median {df.samples.median():.0f}")
    w("")
    w("EQUAL-LOAD runs (every configuration must be a valid measurement)")
    w(f"  error rate > 0      : {int((eq.err_pct > 0).sum())} runs, max {eq.err_pct.max():.3f} %")
    w(f"  dropped > 0         : {int((eq.dropped > 0).sum())} runs, max {int(eq.dropped.max())} "
      f"({100 * (eq.dropped / (eq.rate * 180)).max():.3f} % of planned)")
    w(f"  VU-MAX              : {int(eq.vu_max_hit.sum())} runs")
    w(f"  fail 250 ms (p99)   : {int((~eq.pass_slo).sum())} runs")
    w(f"  k6 CPU              : max {eq.k6_cpu.max():.0f} % of 400 %, median {eq.k6_cpu.median():.0f} %")
    bad = eq[~eq.pass_slo]
    if len(bad):
        w("  runs not meeting the 250 ms objective:")
        for _, r in bad.sort_values(["endpoint", "framework"]).iterrows():
            w(f"    {r.run_id} {r.framework:8} {r.endpoint:12} {r.level:5} rate {r.rate:6} "
              f"thr {r.throughput:8.1f} p99 {r.p99:8.1f} ms err {r.err_pct:.2f}% drop {int(r.dropped)}")
    w("")
    w("CAPACITY runs")
    for (fw, ep), g in cap.groupby(["framework", "endpoint"], observed=True):
        w(f"  {fw:8} {ep:12} rate {int(g.rate.iloc[0]):6}  pass250 {int(g.pass_slo.sum())}/5  "
          f"thr med {g.throughput.median():8.1f}  p99 med {g.p99.median():7.1f} ms  "
          f"k6 {g.k6_cpu.median():4.0f}%  api {g.api_cpu_mean.median():4.0f}%  db {g.db_cpu_mean.median():4.0f}%  "
          f"drop max {int(g.dropped.max())}  VU-MAX {int(g.vu_max_hit.sum())}")
    w("")
    w("IDLE MEMORY of the API after start-up (MiB): median, min, max per framework")
    for fw, g in df.groupby("framework", observed=True):
        med = g.api_mem_idle.median()
        out_ = g[(g.api_mem_idle > med * 1.25) | (g.api_mem_idle < med * 0.8)]
        w(f"  {fw:8} {med:6.1f} {g.api_mem_idle.min():6.1f} {g.api_mem_idle.max():6.1f}   "
          f"outliers (>+25%/<-20%): {list(out_.run_id)}")
    w("")
    w("CPU TEMPERATURE (package, deg C)")
    w(f"  start: median {df.temp_start.median():.0f}, max {df.temp_start.max():.0f};  "
      f"end: median {df.temp_end.median():.0f}, max {df.temp_end.max():.0f}")
    # drift: does a framework's p99 change over the blocks? (Spearman per configuration)
    from scipy.stats import spearmanr
    rhos = []
    for _, g in eq.groupby(["framework", "endpoint", "level"], observed=True):
        g = g.sort_values("block")
        if g.p99.nunique() > 1:
            rhos.append(spearmanr(g.block.astype(int), g.p99).statistic)
    w(f"  drift of p99 over blocks: Spearman rho per configuration, median {np.median(rhos):+.2f}, "
      f"|rho|>0.7 in {int(np.sum(np.abs(rhos) > 0.7))} of {len(rhos)} configurations")
    text = "\n".join(L)
    open(f"{out}/quality.txt", "w").write(text + "\n")
    print(text)


# ---------------------------------------------------------------- figures
STYLE = {"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8, "xtick.labelsize": 7,
         "ytick.labelsize": 7, "legend.fontsize": 8, "axes.spines.top": False,
         "axes.spines.right": False, "pdf.fonttype": 42}


def fig_throughput(eq, cap, out):
    """Maximum sustained throughput: median achieved throughput of the 5 capacity runs, with IQR.
    A label starting with the sign >= marks configurations that delivered (almost) the whole offered
    rate, i.e. the true capacity may be higher (the offered rate was the pilot's limit)."""
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(2, 3, figsize=(7.2, 4.8))
        for ax, ep in zip(axes.flat, EPS):
            top = cap[cap.endpoint == ep].throughput.max()
            for j, fw in enumerate(FWS):
                c = cap[(cap.endpoint == ep) & (cap.framework == fw)]
                med = c.throughput.median()
                q1, q3 = np.percentile(c.throughput, [25, 75])
                ax.bar(j, med, 0.65, color=FW_COLOR[fw], yerr=[[med - q1], [q3 - med]], capsize=2,
                       error_kw=dict(linewidth=0.8))
                lower = med >= 0.99 * c.rate.iloc[0]
                ax.text(j, q3 + top * 0.03, ("\u2265" if lower else "") + f"{med:,.0f}", ha="center",
                        va="bottom", fontsize=7)
            ax.set_xticks(range(3))
            ax.set_xticklabels([FW_LABEL[f] for f in FWS])
            ax.tick_params(axis="x", length=0)
            ax.set_title(EP_LABEL[ep], loc="left")
            ax.set_ylim(0, top * 1.2)
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _p: f"{v:,.0f}"))
        for ax in axes[:, 0]:
            ax.set_ylabel("Throughput (req/s)")
        fig.tight_layout(h_pad=1.4, w_pad=1.0)
        for ext in ("png", "pdf"):
            fig.savefig(f"{out}/fig1_throughput.{ext}", dpi=300)
        plt.close(fig)


def _log_ms(v, _pos=None):
    """Tick label for a log axis in ms: 0.5, 1, 2, 10, 200, 1k, 2k ..."""
    if v >= 1000:
        return f"{v / 1000:g}k"
    return f"{v:g}"


def fig_latency(eq, out):
    """p99 latency of every run: one box (median, quartiles, whiskers 1.5 IQR) per framework and
    load level, with the 10 runs as dots; log scale; dashed line = 250 ms objective."""
    from matplotlib.ticker import LogLocator, FuncFormatter, NullFormatter
    plt.rcParams.update(STYLE)
    fig, axes = plt.subplots(2, 3, figsize=(7.2, 5.4))
    rng = np.random.default_rng(1)
    for ax, ep in zip(axes.flat, EPS):
        for i, lv in enumerate(LEVELS):
            for j, fw in enumerate(FWS):
                y = eq[(eq.endpoint == ep) & (eq.level == lv) & (eq.framework == fw)].p99.values
                x = i * 4 + j
                ax.boxplot([y], positions=[x], widths=0.75, patch_artist=True, showfliers=False,
                           boxprops=dict(facecolor="white", edgecolor=FW_COLOR[fw], linewidth=1),
                           whiskerprops=dict(color=FW_COLOR[fw], linewidth=0.8),
                           capprops=dict(color=FW_COLOR[fw], linewidth=0.8),
                           medianprops=dict(color="black", linewidth=1.4))
                ax.scatter(x + rng.uniform(-0.22, 0.22, len(y)), y, s=5, color=FW_COLOR[fw],
                           alpha=0.8, linewidths=0, zorder=3)
            if i < 3:
                ax.axvline(i * 4 + 3, color="#DDDDDD", linewidth=0.6, zorder=0)
        ax.set_yscale("log")
        lo, hi = ax.get_ylim()
        ax.set_ylim(lo / 1.15, hi * 1.15)
        if lo / 1.15 < SLO_MS < hi * 1.15:
            ax.axhline(SLO_MS, color="#777777", linestyle="--", linewidth=0.8, zorder=1)
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
        ax.yaxis.set_major_formatter(FuncFormatter(_log_ms))
        ax.yaxis.set_minor_formatter(NullFormatter())
        rates = [int(eq[(eq.endpoint == ep) & (eq.level == lv)].rate.iloc[0]) for lv in LEVELS]
        ax.set_xticks([i * 4 + 1 for i in range(4)])
        ax.set_xticklabels([f"{lv}\n{r:,}/s" for lv, r in zip(LEVELS, rates)])
        ax.tick_params(axis="x", length=0)
        ax.set_xlim(-0.8, 14.8)
        ax.set_title(EP_LABEL[ep], loc="left")
    for ax in axes[:, 0]:
        ax.set_ylabel("p99 latency (ms, log scale)")
    handles = [plt.Line2D([], [], marker="s", linestyle="", markersize=7, markerfacecolor="white",
                          markeredgecolor=FW_COLOR[f], label=FW_LABEL[f]) for f in FWS]
    handles.append(plt.Line2D([], [], color="#777777", linestyle="--", linewidth=0.8,
                              label="250 ms objective"))
    fig.legend(handles=handles, loc="upper center", ncol=4, frameon=False, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.95), h_pad=1.6, w_pad=1.0)
    for ext in ("png", "pdf"):
        fig.savefig(f"{out}/fig2_latency.{ext}", dpi=300)
    plt.close(fig)
    plt.rcParams.update(plt.rcParamsDefault)
    matplotlib.use("Agg")


def fig_cpu(eq, out):
    """CPU time per request at the 50 % level: median of 10 runs, log scale."""
    with plt.rc_context(STYLE):
        fig, ax = plt.subplots(figsize=(7.2, 3.0))
        w = 0.27
        x = np.arange(len(EPS))
        for j, fw in enumerate(FWS):
            g = eq[(eq.framework == fw) & (eq.level == "50%")]
            med = [g[g.endpoint == ep].api_cpu_ms_per_req.median() for ep in EPS]
            ax.bar(x + (j - 1) * w, med, w, color=FW_COLOR[fw], label=FW_LABEL[fw])
        ax.set_xticks(x)
        ax.set_xticklabels([EP_LABEL[e] for e in EPS])
        ax.tick_params(axis="x", length=0)
        ax.set_yscale("log")
        from matplotlib.ticker import LogLocator, FuncFormatter, NullFormatter
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:g}"))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.set_ylabel("API CPU time per request\n(ms, log scale)")
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.14), ncol=3, frameon=False)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(f"{out}/fig_cpu_per_request.{ext}", dpi=300)
        plt.close(fig)


# ---------------------------------------------------------------- main
def main():
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    df = load_all(src)
    df.to_csv(f"{out}/runs.csv", index=False)
    quality(df, out)
    eq = df[df.experiment == "equal"].copy()
    cap = df[df.experiment == "capacity"].copy()

    t5 = summarise(df, ["throughput"])
    t5.to_csv(f"{out}/table5_throughput.csv", index=False, float_format="%.1f")
    summarise(eq, ["p50", "p95", "p99"]).to_csv(f"{out}/table5_latency.csv", index=False, float_format="%.2f")
    summarise(df, ["api_cpu_mean", "api_cpu_peak", "api_mem_mean", "api_mem_peak", "api_mem_idle",
                   "db_cpu_mean", "api_cpu_ms_per_req", "k6_cpu"]).to_csv(
        f"{out}/table6_resources.csv", index=False, float_format="%.3f")
    summarise(cap, ["throughput", "p50", "p99", "api_cpu_mean", "api_mem_peak", "k6_cpu"]).to_csv(
        f"{out}/capacity.csv", index=False, float_format="%.2f")
    stats_table(eq).to_csv(f"{out}/table7_stats.csv", index=False, float_format="%.4g")

    fig_throughput(eq, cap, out)
    fig_latency(eq, out)
    fig_cpu(eq, out)
    print(f"\nwritten to {out}/")


if __name__ == "__main__":
    main()
