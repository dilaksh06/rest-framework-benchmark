#!/usr/bin/env python3
"""Fig. 4: where sampled CPU time goes, per framework and endpoint.

Usage: python analysis/fig4_layer_shares.py results/profiling results/analysis
Reads  <profiling>/layers.csv and <profiling>/profiled_runs.csv (written by profiles.py)
Writes <out>/fig4_layer_shares.pdf, .png and fig4_layer_shares.csv

Bars are shares of the CPU time the profilers attributed to code (V8 inspector
for Node.js, py-spy for FastAPI), with the profiler's own inspector work and
the unattributed remainder left out. The number at each bar's end is the API
CPU time per request measured at the 50 % load level of the main experiment
(results/analysis/table6_resources.csv), not the profiled run, because the V8
profiler itself raises Node.js CPU use.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

GROUPS = {  # profiles.py layer -> figure group
    "Node.js HTTP / net / streams": "HTTP server and I/O",
    "HTTP server (Uvicorn, httptools)": "HTTP server and I/O",
    "Event loop and C extensions (no Python frame)": "HTTP server and I/O",
    "Express / HTTP middleware": "Web framework",
    "NestJS framework": "Web framework",
    "FastAPI framework": "Web framework",
    "Starlette (ASGI toolkit)": "Web framework",
    "Thread pool (sync dependencies, bcrypt)": "Web framework",
    "Validation library": "Validation and serialisation",
    "Validation / serialisation (Pydantic)": "Validation and serialisation",
    "JSON (V8 built-in)": "Validation and serialisation",
    "JSON (stdlib)": "Validation and serialisation",
    "Database driver": "Database driver",
    "JWT": "JWT",
    "Application code": "Application code",
    "V8 / native (program)": "Runtime (V8, GC, Python stdlib)",
    "Garbage collection": "Runtime (V8, GC, Python stdlib)",
    "Python stdlib / other": "Runtime (V8, GC, Python stdlib)",
    "Other": "Runtime (V8, GC, Python stdlib)",
}
EXCLUDED = {"Profiler itself (inspector session)", "Not attributed by the profiler"}
ORDER = ["Web framework", "HTTP server and I/O", "Validation and serialisation",
         "Database driver", "JWT", "Application code", "Runtime (V8, GC, Python stdlib)"]
COLORS = {  # Okabe-Ito, colour-blind safe; the framework layer is the focal one
    "Web framework": "#D55E00", "HTTP server and I/O": "#56B4E9",
    "Validation and serialisation": "#E69F00", "Database driver": "#009E73",
    "JWT": "#CC79A7", "Application code": "#0072B2",
    "Runtime (V8, GC, Python stdlib)": "#C8C8C8",
}
FW = [("express", "Express.js"), ("nestjs", "NestJS"), ("fastapi", "FastAPI")]
EP = [("health", "GET /health"), ("user_by_id", "GET /users/:id"),
      ("list_users", "GET /users?page="), ("create_user", "POST /users"),
      ("me", "GET /me")]


def main(prof_dir, out_dir):
    prof_dir, out_dir = Path(prof_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    layers = pd.read_csv(prof_dir / "layers.csv")
    runs = pd.read_csv(prof_dir / "profiled_runs.csv").set_index(["framework", "endpoint"])
    unknown = set(layers.layer) - set(GROUPS) - EXCLUDED
    if unknown:
        sys.exit(f"layers without a figure group: {sorted(unknown)}")
    d = layers[~layers.layer.isin(EXCLUDED)].copy()
    d["group"] = d.layer.map(GROUPS)
    shares = (d.groupby(["framework", "endpoint", "group"]).sampled_us.sum()
              .groupby(level=[0, 1]).transform(lambda s: 100 * s / s.sum())
              .unstack("group").reindex(columns=ORDER).fillna(0.0))
    shares.round(2).to_csv(out_dir / "fig4_layer_shares.csv")

    plt.rcParams.update({"font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 7,
                         "ytick.labelsize": 8, "legend.fontsize": 8,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "pdf.fonttype": 42, "savefig.dpi": 400, "savefig.bbox": "tight"})
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    y, ticks, ticklabels, headers = 0.0, [], [], []
    for ep, ep_label in EP:
        headers.append((y - 0.75, ep_label))
        for fw, fw_label in FW:
            left = 0.0
            for g in ORDER:
                w = shares.loc[(fw, ep), g]
                if w > 0:
                    ax.barh(y, w, left=left, height=0.78, color=COLORS[g],
                            edgecolor="white", linewidth=0.4)
                left += w
            cpu = runs.loc[(fw, ep), "measured_cpu_us_per_req_main_50pct"]
            ax.text(101.5, y, f"{cpu:.0f}", va="center", ha="left", fontsize=7)
            ticks.append(y); ticklabels.append(fw_label)
            y += 1.0
        y += 0.9
    for yh, label in headers:
        ax.text(0, yh, label, ha="left", va="center", fontsize=8, fontweight="bold")
    ax.text(101.5, -0.75, "CPU µs/req", ha="left", va="center", fontsize=7)
    ax.set_yticks(ticks, ticklabels)
    ax.tick_params(axis="y", length=0)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_ylim(y - 0.9 + 0.1, -1.3)
    ax.set_xlabel("Share of profiler-attributed CPU time (%)")
    ax.spines["left"].set_visible(False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[g]) for g in ORDER]
    ax.legend(handles, ORDER, loc="lower center", bbox_to_anchor=(0.5, 1.0),
              ncol=4, frameon=False, handlelength=1.0, columnspacing=1.2)
    for ext in ("pdf", "png"):
        fig.savefig(out_dir / f"fig4_layer_shares.{ext}")
    return fig, shares


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
