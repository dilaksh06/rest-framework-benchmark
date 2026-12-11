#!/usr/bin/env python3
"""Step 09 - analysis of the profiling runs (paper Section V-E, RQ2).

Usage:  python analysis/profiles.py results/profiling results/analysis/table6_resources.csv

For every results/profiling/<framework>/<endpoint>/ it reads
  Node.js : *.cpuprofile (V8 sampling profiler, one per worker)
  FastAPI : pyspy_raw.txt (py-spy folded stacks, all workers)
and writes into results/profiling/:
  <fw>_<ep>.folded       folded stacks (root;...;leaf count), the input of any flame-graph tool
  <fw>_<ep>.svg          flame graph (width = share of the sampled CPU time)
  layers.csv             sampled CPU time per request per layer (self time of the leaf frame:
                         sampled time / requests served in the profiled run), its share of the
                         sampled time, and "Not attributed by the profiler" = the API CPU time per
                         request measured in the same run minus everything the profiler sampled
  profiled_runs.csv      requests, measured and sampled CPU time per request of each profiled run
  inclusive.csv          share of samples whose stack contains a layer (e.g. all validation work)
  layers.txt             the same as a readable table
  fig4_layers.(png|pdf)  CPU time per request by layer, per framework and endpoint
Idle samples are excluded (V8 "(idle)"; for py-spy the Uvicorn supervisor process and
samples whose innermost frame is a blocking wait, because py-spy reported such threads
as active); garbage collection and V8's "(program)" are kept as own layers.
"""
import csv
import glob
import html
import json
import os
import re
import sys
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

FWS = ["express", "nestjs", "fastapi"]
FW_LABEL = {"express": "Express.js", "nestjs": "NestJS", "fastapi": "FastAPI"}
EPS = ["health", "user_by_id", "list_users", "create_user", "me"]
EP_LABEL = {"health": "GET /health", "user_by_id": "GET /users/:id", "list_users": "GET /users?page=",
            "create_user": "POST /users", "me": "GET /me"}

# --------------------------------------------------------------- layers
# Node.js: (layer, regex on "url functionName") - first match wins
NODE_RULES = [
    ("Profiler itself (inspector session)", r"^node:inspector |/prof/profiler\.js "),
    ("Garbage collection", r"^ \(garbage collector\)$"),
    ("V8 / native (program)", r"^ \(program\)$"),
    ("Validation library", r"node_modules/(express-validator|validator|lodash|class-validator|class-transformer|libphonenumber-js)/"),
    ("NestJS framework", r"node_modules/(@nestjs/(core|common|platform-express)|rxjs|reflect-metadata|tslib|iterare|uid|fast-safe-stringify)/"),
    ("JWT", r"node_modules/(@nestjs/jwt|jsonwebtoken|jws|jwa|safe-buffer|ecdsa-sig-formatter|buffer-equal-constant-time|lodash\.[a-z]+|semver|ms)/"),
    ("Database driver", r"node_modules/(pg|pg-protocol|pg-pool|pg-types|pg-connection-string|pgpass|postgres-[a-z]+|pg-int8|split2|obuf|packet-reader)/"),
    ("Password hashing", r"node_modules/(bcrypt|node-gyp-build|node-addon-api)/"),
    ("Express / HTTP middleware", r"node_modules/(express|router|body-parser|raw-body|bytes|qs|finalhandler|send|serve-static|on-finished|on-headers|iconv-lite|media-typer|type-is|content-type|content-disposition|mime-types|mime-db|accepts|negotiator|vary|etag|fresh|range-parser|parseurl|encodeurl|escape-html|depd|statuses|http-errors|setprototypeof|inherits|toidentifier|merge-descriptors|cookie|cookie-signature|debug|ms|proxy-addr|forwarded|ipaddr\.js|utils-merge|methods|path-to-regexp|safer-buffer|side-channel[a-z-]*|object-inspect|call-bind[a-z-]*|get-intrinsic|es-[a-z-]+|has-[a-z-]+|function-bind|gopd|hasown|math-intrinsics|dunder-proto|get-proto|once|wrappy|unpipe|ee-first|destroy|is-promise|router)/"),
    ("Application code", r"/app/(src|dist)/"),
    ("JSON (V8 built-in)", r"^ (stringify|parse|JSONStringify|JSONParse)$"),
    ("Node.js HTTP / net / streams", r"^node:|^internal/|^(_http|net|stream|events|buffer)"),
    ("V8 / native (program)", r"^ "),            # other built-ins without a script url
]
# Python: (layer, regex on the frame's file path)
PY_RULES = [
    ("Validation / serialisation (Pydantic)", r"(^|/)(pydantic|pydantic_core|annotated_types|typing_inspection)/"),
    ("Validation library", r"(^|/)(email_validator|idna|dns)/"),
    ("FastAPI framework", r"(^|/)fastapi/"),
    ("Starlette (ASGI toolkit)", r"(^|/)(starlette|anyio|sniffio)/"),
    ("HTTP server (Uvicorn, httptools)", r"(^|/)(uvicorn|httptools|h11)/"),
    ("Database driver", r"(^|/)asyncpg/"),
    ("JWT", r"(^|/)jwt/"),
    ("Password hashing", r"(^|/)bcrypt/"),
    ("Thread pool (sync dependencies, bcrypt)", r"(^|/)(anyio/to_thread\.py|anyio/_backends/|threading\.py|queue\.py|concurrent/futures/)"),
    # leaf = the loop itself: work done in C (uvloop, httptools, asyncpg protocol, kernel
    # I/O) that has no Python frame of its own is attributed to the outermost loop frame
    ("Event loop and C extensions (no Python frame)", r"(^|/)(uvloop|asyncio)/"),
    ("JSON (stdlib)", r"(^|/)json/"),
    ("Application code", r"(^|/)app/(main|auth|db|errors|models|queries|config)\.py"),
    ("Python stdlib / other", r"."),
]
NODE_RE = [(n, re.compile(r)) for n, r in NODE_RULES]
PY_RE = [(n, re.compile(r)) for n, r in PY_RULES]


def node_layer(url, fn):
    key = f"{url} {fn}"
    for name, rx in NODE_RE:
        if rx.search(key):
            return name
    return "Other"


def py_layer(frame):
    m = re.search(r"\(([^()]*):\d+\)\s*$", frame)
    path = m.group(1) if m else frame
    for name, rx in PY_RE:
        if rx.search(path):
            return name
    return "Other"


# --------------------------------------------------------------- readers
def read_cpuprofile(path):
    """-> Counter{tuple(frames root..leaf): samples}, frame = (label, layer); idle removed"""
    p = json.load(open(path))
    nodes = {n["id"]: n for n in p["nodes"]}
    parent = {}
    for n in p["nodes"]:
        for c in n.get("children", []):
            parent[c] = n["id"]
    cache = {}

    def stack(i):
        if i in cache:
            return cache[i]
        out = []
        j = i
        while j is not None:
            cf = nodes[j]["callFrame"]
            fn, url = cf.get("functionName") or "(anonymous)", cf.get("url", "")
            if fn != "(root)":
                short = re.sub(r"^.*node_modules/", "", url).replace("file:///app/", "")
                label = f"{fn} ({short}:{cf.get('lineNumber', 0) + 1})" if url else fn
                out.append((label, node_layer(url, fn)))
            j = parent.get(j)
        cache[i] = tuple(reversed(out))
        return cache[i]

    c = Counter()                       # microseconds of sampled CPU time per stack
    deltas = p.get("timeDeltas") or [1000] * len(p["samples"])
    for s, dt in zip(p["samples"], deltas):
        st = stack(s)
        if st and st[-1][0] == "(idle)":
            continue
        c[st] += max(int(dt), 0)
    return c


# py-spy's idle detection is not reliable for threads blocked in a wait (it reported
# the supervisor's Event.wait as "active"), so samples whose innermost frame is a
# blocking wait (idle thread-pool threads etc.) are removed explicitly.
PY_WAIT_LEAF = re.compile(r"^(Condition\.wait|Event\.wait|Queue\.get|Thread\.join|"
                          r"Thread\._wait_for_tstate_lock|_wait_for_tstate_lock|sleep|select|poll|"
                          r"Connection\._recv_bytes|Connection\._recv|Connection\.recv|_recv_bytes) \(")
# A sample whose innermost frame is the event loop itself (asyncio Runner.run with
# uvloop) is either waiting in epoll or running C code (uvloop, httptools, asyncpg's
# protocol); py-spy cannot tell the two apart for this Python version (its idle
# detection reported both worker main threads as busy 100 % of the time), so these
# samples are not attributed and end up in "Not attributed by the profiler".
PY_LOOP_LEAF = re.compile(r"^(Runner\.run|run|run_until_complete|run_forever) \((asyncio|uvloop)/")
PY_DROPPED = Counter()
PYSPY_HZ = 250                          # sampling rate used in scripts/profile_one.sh


PROC_RE = re.compile(r'process (\d+):"([^"]*)";?')


def read_pyspy(path):
    """Only the Uvicorn WORKER processes (started with --multiprocessing-fork) are kept.
    py-spy also samples the supervisor and multiprocessing's resource tracker, and it
    reported them as active although they only wait, so they are removed. Within the
    workers only Python-level work is attributed (see PY_WAIT_LEAF and PY_LOOP_LEAF)."""
    c = Counter()
    for line in open(path):
        line = line.rstrip("\n")
        if not line:
            continue
        stack, n = line.rsplit(" ", 1)
        n = int(n)
        procs = PROC_RE.findall(stack)
        if not procs or "--multiprocessing-fork" not in procs[-1][1]:
            PY_DROPPED[(path, "not a worker process (supervisor, resource tracker)")] += n
            continue
        rest = PROC_RE.sub("", stack)
        frames = [f for f in rest.split(";") if f and not f.startswith("thread ")]
        if frames and PY_WAIT_LEAF.search(frames[-1]):
            PY_DROPPED[(path, "blocking wait")] += n
            continue
        if not frames or PY_LOOP_LEAF.search(frames[-1]):
            PY_DROPPED[(path, "event loop leaf: epoll wait or C code, not separable")] += n
            continue
        c[tuple((f, py_layer(f)) for f in frames)] += n * 1_000_000 // PYSPY_HZ
    return c


# --------------------------------------------------------------- flame graph (SVG)
def flamegraph_svg(stacks, title, path, width=1200, row=16):
    root = {"n": 0, "c": {}}
    for st, n in stacks.items():
        root["n"] += n
        node = root
        for f in st:
            node = node["c"].setdefault(f[0], {"n": 0, "c": {}, "layer": f[1]})
            node["n"] += n
    depth = [0]

    def walk(node, d):
        depth[0] = max(depth[0], d)
        for ch in node["c"].values():
            walk(ch, d + 1)
    walk(root, 0)
    total = root["n"] or 1
    h = (depth[0] + 3) * row
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{h}" font-family="Verdana" font-size="11">',
           f'<rect width="100%" height="100%" fill="#ffffff"/>',
           f'<text x="{width / 2}" y="14" text-anchor="middle" font-size="13">{html.escape(title)}</text>']
    palette = {}
    colors = ["#e45756", "#f58518", "#eeca3b", "#54a24b", "#4c78a8", "#b279a2", "#ff9da6", "#9d755d",
              "#72b7b2", "#bab0ac", "#88d27a", "#d6a5c9", "#ffbf79"]

    def draw(node, x, d):
        for name, ch in sorted(node["c"].items()):
            w = ch["n"] / total * width
            if w >= 0.3:
                col = palette.setdefault(ch["layer"], colors[len(palette) % len(colors)])
                y = h - (d + 1) * row
                pct = 100 * ch["n"] / total
                out.append(f'<g><title>{html.escape(name)} [{html.escape(ch["layer"])}] {pct:.2f}%</title>'
                           f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{row - 1}" fill="{col}"/>')
                if w > 40:
                    txt = name[: int(w / 6.5)]
                    out.append(f'<text x="{x + 2:.2f}" y="{y + row - 4}">{html.escape(txt)}</text>')
                out.append("</g>")
                draw(ch, x, d + 1)
            x += w
    draw(root, 0, 0)
    out.append("</svg>")
    open(path, "w").write("\n".join(out))


UNATTRIBUTED = "Not attributed by the profiler"


def profiled_run(d):
    """requests served and measured API CPU time per request (us) in the profiled 60 s"""
    try:
        m = json.load(open(f"{d}/measure.json"))["metrics"]
        req = m["iterations"]["values"]["count"]
    except Exception:
        return 0, float("nan")
    try:
        rows = [r for r in csv.DictReader(open(f"{d}/measure.res.csv")) if all(r.values())]
        cpu_s = (int(rows[-1]["api_cpu_usec"]) - int(rows[0]["api_cpu_usec"])) / 1e6
        return req, cpu_s * 1e6 / req
    except Exception:
        return req, float("nan")


# --------------------------------------------------------------- main
def main():
    pdir, res_csv = sys.argv[1], sys.argv[2]
    cpu_req = {}
    for r in csv.DictReader(open(res_csv)):
        if r["level"] == "50%":
            cpu_req[(r["framework"], r["endpoint"])] = float(r["api_cpu_ms_per_req_med"])

    rows, incl_rows, meta = [], [], []
    for fw in FWS:
        for ep in EPS:
            d = f"{pdir}/{fw}/{ep}"
            if not os.path.isdir(d):
                continue
            stacks = Counter()
            if fw == "fastapi":
                stacks = read_pyspy(f"{d}/pyspy_raw.txt")
            else:
                for f in glob.glob(f"{d}/*.cpuprofile"):
                    stacks += read_cpuprofile(f)
            total = sum(stacks.values())
            with open(f"{pdir}/{fw}_{ep}.folded", "w") as fo:
                for st, n in sorted(stacks.items()):
                    fo.write(";".join(f[0] for f in st) + f" {n}\n")
            flamegraph_svg(stacks, f"{FW_LABEL[fw]} - {EP_LABEL[ep]} ({total} samples)", f"{pdir}/{fw}_{ep}.svg")
            self_ = Counter()
            incl = Counter()
            for st, n in stacks.items():
                self_[st[-1][1]] += n
                for layer in {f[1] for f in st}:
                    incl[layer] += n
            req, prof_cpu_us = profiled_run(d)
            for layer, n in self_.items():
                rows.append(dict(framework=fw, endpoint=ep, layer=layer, sampled_us=n,
                                 share_pct=100 * n / total, us_per_req=n / req if req else float("nan")))
            if req and prof_cpu_us == prof_cpu_us:
                rest = max(prof_cpu_us - total / req, 0.0)
                rows.append(dict(framework=fw, endpoint=ep, layer=UNATTRIBUTED, sampled_us=0,
                                 share_pct=float("nan"), us_per_req=rest))
            meta.append(dict(framework=fw, endpoint=ep, requests=req, sampled_us_per_req=total / req if req else float("nan"),
                             measured_cpu_us_per_req_profiled_run=prof_cpu_us,
                             measured_cpu_us_per_req_main_50pct=1000 * cpu_req.get((fw, ep), float("nan"))))
            for layer, n in incl.items():
                incl_rows.append(dict(framework=fw, endpoint=ep, layer=layer, share_pct=100 * n / total))

    for name, data in (("layers.csv", rows), ("inclusive.csv", incl_rows), ("profiled_runs.csv", meta)):
        with open(f"{pdir}/{name}", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
            w.writeheader()
            for r in sorted(data, key=lambda r: (FWS.index(r["framework"]), EPS.index(r["endpoint"]), -r.get("share_pct", 0) if r.get("share_pct") == r.get("share_pct") else 1)):
                w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in r.items()})

    with open(f"{pdir}/layers.txt", "w") as t:
        for fw in FWS:
            for ep in EPS:
                sel = sorted([r for r in rows if r["framework"] == fw and r["endpoint"] == ep], key=lambda r: -r["share_pct"])
                if not sel:
                    continue
                mm = [x for x in meta if x["framework"] == fw and x["endpoint"] == ep][0]
                t.write(f"\n{FW_LABEL[fw]} {EP_LABEL[ep]}: {mm['requests']} requests; measured API CPU "
                        f"{mm['measured_cpu_us_per_req_profiled_run']:.0f} us/request in the profiled run "
                        f"({mm['measured_cpu_us_per_req_main_50pct']:.0f} in the main experiment), "
                        f"sampled by the profiler {mm['sampled_us_per_req']:.0f}\n")
                for r in sorted(sel, key=lambda r: (r["layer"] == UNATTRIBUTED, -r["us_per_req"])):
                    share = "" if r["layer"] == UNATTRIBUTED else f"{r['share_pct']:5.1f} % of sampled"
                    t.write(f"   {r['layer']:47} {r['us_per_req']:7.1f} us/request  {share}\n")
        if PY_DROPPED:
            t.write("\npy-spy samples removed as not CPU work:\n")
            for (path, why), n in sorted(PY_DROPPED.items()):
                t.write(f"   {path}: {n} ({why})\n")
    print(open(f"{pdir}/layers.txt").read())

    # figure: CPU time per request by layer (stacked), one panel per endpoint
    layers = sorted({r["layer"] for r in rows} - {UNATTRIBUTED},
                    key=lambda L: -sum(r["us_per_req"] for r in rows if r["layer"] == L)) + [UNATTRIBUTED]
    cmap = plt.get_cmap("tab20")
    col = {L: cmap(i % 20) for i, L in enumerate(layers)}
    col[UNATTRIBUTED] = "#d9d9d9"
    eps = [e for e in EPS if any(r["endpoint"] == e for r in rows)]
    fig, axes = plt.subplots(1, len(eps), figsize=(2.3 * len(eps) + 2.5, 3.6), sharey=False)
    if len(eps) == 1:
        axes = [axes]
    for ax, ep in zip(axes, eps):
        for j, fw in enumerate(FWS):
            bottom = 0.0
            for L in layers:
                v = sum(r["us_per_req"] for r in rows if r["framework"] == fw and r["endpoint"] == ep and r["layer"] == L)
                if v > 0:
                    ax.bar(j, v, 0.7, bottom=bottom, color=col[L], label=L)
                    bottom += v
        ax.set_xticks(range(3))
        ax.set_xticklabels([FW_LABEL[f] for f in FWS], rotation=45, fontsize=7)
        ax.set_title(EP_LABEL[ep], fontsize=9)
        ax.tick_params(axis="y", labelsize=7)
    axes[0].set_ylabel("API CPU time per request (µs)", fontsize=8)
    handles, labels = [], []
    for ax in axes:
        for hd, lb in zip(*ax.get_legend_handles_labels()):
            if lb not in labels:
                handles.append(hd)
                labels.append(lb)
    fig.legend(handles, labels, loc="center right", fontsize=6.5, frameon=False)
    fig.tight_layout(rect=(0, 0, 0.78, 1))
    for ext in ("png", "pdf"):
        fig.savefig(f"{pdir}/fig4_layers.{ext}", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    main()
