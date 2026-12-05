#!/usr/bin/env python3
"""make bench: Tables 1 to 3 (DESIGN.md, Benchmarks) into benchmarks/results-<os>.json and .md.

  python3 benchmarks/run.py [--bin DIR] [-n RUNS] [--out DIR]
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen  # noqa: E402

RUNS = 200  # per row; make test runs this file at -n 3 into a temp dir


def per_log(n):
    """Timed runs per log in the 12-log suite: 40 at the default."""
    return max(10, n // 5)


OS = "macos" if sys.platform == "darwin" else "linux"
PAYLOAD = json.dumps({"session_id": "bench", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                      "tool_input": {"command": "git status --short"}}).encode()


def rank(xs, q):
    s = sorted(xs)
    return s[max(0, -(-len(s) * q // 100) - 1)]


def spawn(argv, data):
    """Wall ms and peak RSS (MiB) of one run of argv with data on stdin."""
    t = time.perf_counter()
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p.stdin.write(data)
    p.stdin.close()
    _, status, ru = os.wait4(p.pid, 0)
    ms = (time.perf_counter() - t) * 1000
    p.returncode = os.waitstatus_to_exitcode(status)
    rss = ru.ru_maxrss / (1024 * 1024 if OS == "macos" else 1024)
    return ms, rss, p.returncode


GNU_TIME = "/usr/bin/time"


def linux_rss(argv, data, n=20):
    """Peak RSS (MiB) on Linux. ru_maxrss keeps the high-water mark from before exec, and a child of this process
    starts as a copy of it, so every arm would read as Python's size. GNU time forks from its own small process
    instead (floor about 1.1 MiB). None when GNU time is absent."""
    if not os.path.exists(GNU_TIME):
        return None
    import tempfile
    peak = 0
    with tempfile.NamedTemporaryFile() as f:
        for _ in range(n):
            subprocess.run([GNU_TIME, "-f", "%M", "-o", f.name] + argv, input=data, capture_output=True)
            f.seek(0)
            peak = max(peak, int(f.read().split()[-1]))
    return round(peak / 1024, 2)


def measure(argv, data, n, pool=None):
    """p50/p95/p99 over n timed runs after 5 untimed ones; each run's ms is also appended to pool when given."""
    for _ in range(5):
        spawn(argv, data)
    runs = [spawn(argv, data) for _ in range(n)]
    ms = [r[0] for r in runs]
    if pool is not None:
        pool.extend(ms)
    rss = round(max(r[1] for r in runs), 2) if OS == "macos" else linux_rss(argv, data)
    return {"p50_ms": round(rank(ms, 50), 3), "p95_ms": round(rank(ms, 95), 3), "p99_ms": round(rank(ms, 99), 3),
            "peak_rss_mib": rss, "exit_codes": sorted({r[2] for r in runs})}


def run_out(argv, data):
    return subprocess.run(argv, input=data, capture_output=True).stdout


def dispatch(hookc, n):
    hooks = os.path.join(HERE, "hooks")
    arms = {"python": ["python3", os.path.join(hooks, "guard.py")], "node": ["node", os.path.join(hooks, "guard.js")],
            "bash": ["bash", os.path.join(hooks, "guard.sh")]}  # bash: jq extracts the field
    arms["hookc+python"] = [hookc, "-c", os.path.join(HERE, "hookc.toml"), "guard", "--"] + arms["python"]
    rows = {}
    for name, argv in arms.items():
        if name == "bash" and not shutil.which("jq"):  # the Bash guard parses JSON with jq, as Bash hooks do
            rows[name] = None
            continue
        try:
            rows[name] = measure(argv, PAYLOAD, n)
        except FileNotFoundError:
            rows[name] = None
    base = rows["hookc+python"]["p50_ms"]
    for name, r in rows.items():
        if r and name != "hookc+python":
            r["speedup_vs_hookc"] = round(r["p50_ms"] / base, 1)
    return rows


def compactor(hookc, n):
    rows = {}
    cases = [(name, d, p, m) for name, (d, p, m) in gen.families().items()]
    big, planted = gen.big_log()
    cases.append(("1mib-mixed", big, planted, "auto"))
    for name, data, planted, mode in cases:
        out = run_out([hookc, "compact", "--mode", mode], data)
        lines = set(out.split(b"\n"))
        m = measure([hookc, "compact", "--mode", mode], data, n)
        rows[name] = {"mode": mode, "bytes_in": len(data), "bytes_out": len(out),
                      "lines_in": data.count(b"\n"), "lines_out": out.count(b"\n"),
                      "reduction_pct": round(100 * (1 - len(out) / len(data)), 2),
                      "recall": f"{sum(p in lines for p in planted)}/{len(planted)}",
                      "p50_ms": m["p50_ms"], "p95_ms": m["p95_ms"]}
    buried = gen.buried()
    found = bytes_in = bytes_out = 0
    times = []
    for name, data, planted in buried:
        out = run_out([hookc, "compact"], data)
        found += all(p in set(out.split(b"\n")) for p in planted)
        bytes_in, bytes_out = bytes_in + len(data), bytes_out + len(out)
        measure([hookc, "compact"], data, per_log(n), pool=times)  # percentiles over every run, all logs
    rows["buried-suite"] = {"mode": "auto", "logs": len(buried), "bytes_in": bytes_in, "bytes_out": bytes_out,
                            "reduction_pct": round(100 * (1 - bytes_out / bytes_in), 2),
                            "recall": f"{found}/{len(buried)}", "p50_ms": round(rank(times, 50), 3),
                            "p95_ms": round(rank(times, 95), 3)}
    return rows


def prefix(hookc, n):
    rows = {}
    for name, data in gen.traces().items():
        r = {"bytes": len(data)}
        for preset in ("anthropic", "openai", "gemini"):
            rep = json.loads(run_out([hookc, "prefix-audit", "--json", "--pricing", preset, "-"], data))
            r.update(requests=rep["requests"], invalidations=len(rep["invalidations"]), reuse=rep["reuse"],
                     uncached_bytes=rep["uncached_bytes"], ideal_uncached_bytes=rep["ideal_uncached_bytes"],
                     causes=sorted({i["cause"] for i in rep["invalidations"]}))
            r[f"cost_multiplier_{preset}"] = round(rep["cost_multiplier"], 4)
        r["uncached_inflation"] = round(r["uncached_bytes"] / r["ideal_uncached_bytes"], 3)
        m = measure([hookc, "prefix-audit", "-"], data, n)
        r.update(p50_ms=m["p50_ms"], p95_ms=m["p95_ms"])
        rows[name] = r
    files = gen.instruction_files()
    m = measure([hookc, "prefix-audit", "--check", "-"], files["timestamp"], n)
    rows["check-hook-path"] = {"bytes": len(files["timestamp"]), "p50_ms": m["p50_ms"], "p95_ms": m["p95_ms"]}
    return rows


def machine(hookc):
    cc = subprocess.run(["cc", "--version"], capture_output=True, text=True).stdout.splitlines()[:1]
    node = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    return {"os": OS, "platform": platform.platform(), "machine": platform.machine(), "cpus": os.cpu_count(),
            "python": platform.python_version(), "node": node, "cc": cc[0] if cc else "",
            "hookc": run_out([hookc, "--version"], b"").decode().strip()}


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def markdown(res):
    m, d, c, p = res["machine"], res["dispatch"], res["compactor"], res["prefix_audit"]
    md = [f"# hookc benchmarks ({m['os']}, {m['machine']})", "",
          f"{m['platform']}; {m['cpus']} CPUs; Python {m['python']}; Node {m['node']}; {m['cc']}; {m['hookc']}; "
          f"{res['runs']} runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. "
          + ("Peak RSS: ru_maxrss from wait4." if m["os"] == "macos" else
             "Peak RSS: GNU time over 20 runs (floor about 1.1 MiB, its own size)."), "",
          "## Table 1: dispatch, no-match pre-tool shell guard (Claude Code payload)", "",
          table(["Hook", "p50 ms", "p95 ms", "p99 ms", "Peak RSS MiB", "p50 / hookc p50"],
                [[k, v["p50_ms"], v["p95_ms"], v["p99_ms"], v["peak_rss_mib"], v.get("speedup_vs_hookc", "1")]
                 for k, v in d.items() if v]), "",
          "## Table 2: compactor", "",
          table(["Log", "Mode", "Bytes in", "Bytes out", "Reduction %", "Failure recall", "p50 ms", "p95 ms"],
                [[k, v["mode"], v["bytes_in"], v["bytes_out"], v["reduction_pct"], v["recall"], v["p50_ms"],
                  v["p95_ms"]] for k, v in c.items()]), "",
          "## Table 3: prefix audit, one 20-request session logged four ways", "",
          table(["Trace", "Invalidations", "Cause", "Reuse", "Uncached x ideal", "Cost x (Anthropic)",
                 "Cost x (OpenAI)", "Cost x (Gemini)", "p50 ms"],
                [[k, v["invalidations"], ", ".join(v["causes"]) or "none",
                  "n/a" if v["reuse"] is None else round(v["reuse"], 3), v["uncached_inflation"],
                  v["cost_multiplier_anthropic"], v["cost_multiplier_openai"], v["cost_multiplier_gemini"],
                  v["p50_ms"]] for k, v in p.items() if "requests" in v]), "",
          f"`prefix-audit --check` on an instruction file (the hook path): p50 {p['check-hook-path']['p50_ms']} ms.", ""]
    return "\n".join(md)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.dirname(HERE))
    ap.add_argument("-n", type=int, default=RUNS)
    ap.add_argument("--out", default=HERE, help="directory for results-<os>.json and .md")
    a = ap.parse_args()
    hookc = os.path.abspath(os.path.join(a.bin, "hookc"))
    res = {"machine": machine(hookc), "runs": a.n, "dispatch": dispatch(hookc, a.n),
           "compactor": compactor(hookc, a.n), "prefix_audit": prefix(hookc, a.n)}
    base = os.path.join(a.out, f"results-{OS}")
    with open(base + ".json", "w") as f:
        json.dump(res, f, indent=2)
        f.write("\n")
    with open(base + ".md", "w") as f:
        f.write(markdown(res))
    print(markdown(res))


if __name__ == "__main__":
    main()
