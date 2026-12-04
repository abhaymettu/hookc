#!/usr/bin/env python3
"""Deterministic inputs for the compactor and prefix-audit tests and benchmarks.

Every byte comes from a fixed seed through the xorshift64* generator below, so the logs, traces and planted failure
lines are identical on every machine and Python version.

  python3 benchmarks/gen.py OUTDIR     writes every input to OUTDIR for inspection
"""
import json
import os
import sys

ESC = "\x1b"
GREEN, RED, RESET = ESC + "[32m", ESC + "[31m", ESC + "[0m"


class Rng:
    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFFFFFFFFFF or 1

    def next(self):
        s = self.s
        s ^= s >> 12
        s ^= (s << 25) & 0xFFFFFFFFFFFFFFFF
        s ^= s >> 27
        self.s = s
        return (s * 0x2545F4914F6CDD1D) & 0xFFFFFFFFFFFFFFFF

    def below(self, n):
        return self.next() % n

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def shuffled(self, seq):
        v = list(seq)
        for i in range(len(v) - 1, 0, -1):
            j = self.below(i + 1)
            v[i], v[j] = v[j], v[i]
        return v


WORDS = ["parse", "cache", "token", "retry", "index", "route", "render", "store", "queue", "batch", "merge", "split",
         "encode", "decode", "flush", "watch", "load", "save", "sync", "scan"]


def ident(rng, n=2):
    return "_".join(rng.pick(WORDS) for _ in range(n))


def text(lines, planted):
    return ("\n".join(lines) + "\n").encode(), [p.encode() for p in planted]


def pytest_log(rng, tests=2000):
    lines = ["============================= test session starts ==============================",
             "platform linux -- Python 3.12.3, pytest-8.3.4, pluggy-1.5.0 -- /usr/bin/python3",
             "rootdir: /work/app", "configfile: pyproject.toml", f"collected {tests} items", ""]
    for i in range(30):
        lines.append(f"Requirement already satisfied: {ident(rng, 1)}-lib in ./venv/lib/python3.12/site-packages")
    fail_at = tests * 3 // 5
    for i in range(tests):
        pct = (i + 1) * 100 // tests
        name = f"tests/test_{WORDS[i % len(WORDS)]}.py::test_{ident(rng)}_{i}"
        if i == fail_at:
            lines.append(f"tests/test_io.py::test_read_partial_frame {RED}FAILED{RESET} [{pct:3d}%]")
        else:
            lines.append(f"{name} {GREEN}PASSED{RESET} [{pct:3d}%]")
    failure = ["_________________________ test_read_partial_frame __________________________",
               "    def test_read_partial_frame():",
               "        frame = read_frame(io.BytesIO(b'\\x00\\x05ab'))",
               ">       assert frame.payload == b'ab'",
               "E       AssertionError: assert b'a' == b'ab'",
               "E         Right contains one more item: 98",
               "tests/test_io.py:41: AssertionError",
               "FAILED tests/test_io.py::test_read_partial_frame - AssertionError: assert b'a' == b'ab'",
               f"======================= 1 failed, {tests - 1} passed in 18.42s ======================="]
    lines += ["", "=================================== FAILURES ==================================="] + failure
    planted = ["tests/test_io.py::test_read_partial_frame FAILED [ 60%]"] + failure[1:]
    return text(lines, planted)


def cargo_log(rng, crates=300, tests=1500):
    lines = ["    Updating crates.io index"]
    for i in range(crates):
        lines.append(f"  Downloaded {ident(rng, 1)}-{i} v0.{i % 9}.{i % 13}")
    for i in range(crates):
        lines.append(f"   Compiling {ident(rng, 1)}-{i} v0.{i % 9}.{i % 13}")
    warn = ["warning: unused variable: `frame_len`", "  --> src/codec.rs:57:13", "   |",
            "57 |         let frame_len = header.len();",
            "   |             ^^^^^^^^^ help: if this is intentional, prefix it with an underscore: `_frame_len`"]
    lines += warn
    lines += ["    Finished `test` profile [unoptimized + debuginfo] target(s) in 41.27s",
              "     Running unittests src/lib.rs (target/debug/deps/app-3f2a9c1d0e4b5a67)", "",
              f"running {tests} tests"]
    fail_at = tests * 2 // 3
    for i in range(tests):
        if i == fail_at:
            lines.append("test parser::tests::nested_depth_limit ... FAILED")
        else:
            lines.append(f"test {ident(rng, 1)}::tests::{ident(rng)}_{i} ... ok")
    failure = ["---- parser::tests::nested_depth_limit stdout ----",
               "thread 'parser::tests::nested_depth_limit' panicked at src/parser.rs:212:9:",
               "assertion `left == right` failed", "  left: 64", " right: 65",
               "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace",
               f"test result: FAILED. {tests - 1} passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 2.31s",
               "error: test failed, to rerun pass `--lib`"]
    lines += ["", "failures:", ""] + failure
    planted = [warn[0], warn[1], "test parser::tests::nested_depth_limit ... FAILED"] + failure
    return text(lines, planted)


def jest_log(rng, files=200, per=10):
    lines = ["> app@2.4.0 test", "> vitest run", ""]
    for i in range(40):
        lines.append(f"npm timing build:{ident(rng, 1)} Completed in {rng.below(90) + 1}ms")
    fail_file = files // 2
    failure = ["FAIL src/api/client.test.ts > client > retries on 503",
               "  ● client › retries on 503",
               "    expect(received).toBe(expected) // Object.is equality",
               "    Expected: 3", "    Received: 1",
               "      at Object.<anonymous> (src/api/client.test.ts:42:19)"]
    for f in range(files):
        if f == fail_file:
            lines += failure
            continue
        lines.append(f"{GREEN}PASS{RESET} src/components/{ident(rng)}_{f}.test.tsx")
        for t in range(per):
            lines.append(f"  {GREEN}✓{RESET} renders {ident(rng)} {t} ({rng.below(20) + 1} ms)")
    lines += ["", f"Tests:       1 failed, {files * per - 1} passed, {files * per} total",
              f"Test Suites: 1 failed, {files - 1} passed, {files} total", "Time:        14.218 s"]
    planted = failure + [f"Tests:       1 failed, {files * per - 1} passed, {files * per} total"]
    return text(lines, planted)


def make_log(rng, units=400):
    lines = []
    err = ["src/parse.c:77:9: error: implicit declaration of function 'scan_token' [-Wimplicit-function-declaration]",
           "   77 |         scan_token(p, &tok);", "      |         ^~~~~~~~~~",
           "make[1]: *** [Makefile:40: obj/parse.o] Error 1", "make: *** [Makefile:12: all] Error 2"]
    warn = "src/net.c:120:15: warning: unused variable 'n' [-Wunused-variable]"
    for d in range(4):
        lines.append(f"make[1]: Entering directory '/build/src/mod{d}'")
        for u in range(units // 4):
            k = d * units // 4 + u
            lines.append(f"gcc -O2 -g -Wall -Wextra -Werror -std=c11 -Iinclude -c -o obj/{ident(rng)}_{k}.o "
                         f"src/{ident(rng)}_{k}.c")
            if k == units // 3:
                lines.append(warn)
        lines.append(f"make[1]: Leaving directory '/build/src/mod{d}'")
    for u in range(units):
        lines.append(f"  CC      drivers/{ident(rng)}/{ident(rng, 1)}_{u}.o")
    lines += err
    return text(lines, [warn] + err)


def diff_log(rng):
    lines = []
    keep = []

    def section(path, hunks):
        lines.extend([f"diff --git a/{path} b/{path}", "index 3f2a9c1..8e4b5a6 100644", f"--- a/{path}",
                      f"+++ b/{path}"])
        lines.extend(hunks)

    src = ["@@ -40,7 +40,9 @@ export async function request(url, opts) {",
           "   const res = await fetch(url, opts);",
           "-  if (!res.ok) return null;",
           "+  if (res.status === 503 && opts.retries > 0) {",
           "+    return request(url, { ...opts, retries: opts.retries - 1 });",
           "+  }",
           "+  if (!res.ok) throw new HttpError(res.status, url);",
           "   return res.json();"]
    section("src/api/client.ts", src)
    keep += src
    lock = ["@@ -1,6 +1,6 @@"]
    for i in range(1500):
        name = ident(rng)
        lock += [f'     "node_modules/{name}-{i}": {{',
                 f'-      "version": "1.{i % 7}.{i % 11}",',
                 f'+      "version": "1.{i % 7}.{i % 11 + 1}",',
                 f'       "resolved": "https://registry.npmjs.org/{name}-{i}/-/{name}-{i}-1.{i % 7}.tgz",']
    section("package-lock.json", lock)
    mini = ["@@ -1 +1 @@", "-" + "var a=1;" * 200, "+" + "var a=2;" * 200, "\\ No newline at end of file",
            "@@ -2 +2 @@", "-x", "+y"]
    section("dist/app.min.js", mini)
    test = ["@@ -10,3 +10,8 @@ describe('client', () => {",
            "+  it('retries on 503', async () => {",
            "+    server.failNext(503, 2);",
            "+    expect(await request('/v1/items', { retries: 3 })).toEqual(items);",
            "+  });",
            "+"]
    section("src/api/client.test.ts", test)
    keep += test[:5]
    return text(lines, keep)


def families():
    """name -> (bytes, planted failure lines, mode)."""
    return {
        "pytest": pytest_log(Rng(11)) + ("pytest",),
        "cargo": cargo_log(Rng(12)) + ("cargo",),
        "jest": jest_log(Rng(13)) + ("jest",),
        "make": make_log(Rng(14)) + ("make",),
        "git-diff": diff_log(Rng(15)) + ("diff",),
    }


def big_log():
    """About 1 MiB of mixed build and test output, failures inside."""
    rng = Rng(21)
    parts, planted = [], []
    while sum(map(len, parts)) < 1 << 20:
        for gen in (cargo_log, pytest_log, make_log, jest_log):
            data, p = gen(rng)
            parts.append(data)
            planted += p
    return b"".join(parts), planted


# (name, noise line factory, buried line as written, the line that must survive)
BURIED = [
    ("cargo-failed", lambda i: f"test cache::tests::evict_{i} ... ok", "test parser::nested ... FAILED", None),
    ("pytest-failed", lambda i: f"tests/test_io.py::test_read_{i} PASSED [ 60%]",
     "tests/test_io.py::test_read_short FAILED [ 60%]", None),
    ("jest-cross", lambda i: f"  ✓ renders row {i} (2 ms)",
     f"  {RED}✕{RESET} rejects expired token (4 ms)", "  ✕ rejects expired token (4 ms)"),
    ("jest-bullet", lambda i: f"  ✓ renders row {i} (2 ms)", "  ● auth › rejects expired token", None),
    ("rust-location", lambda i: f"   Compiling dep-{i} v0.1.{i % 9}", "  --> src/lib.rs:88:9", None),
    ("progress-redraw", lambda i: f"Downloading pkg-{i} (1.2 MB)",
     "Downloading pkg-x 40%\rerror: disk quota exceeded\rDownloading pkg-x 41%", "error: disk quota exceeded"),
    ("compile-fatal", lambda i: f"gcc -O2 -Werror -c -o obj/u{i}.o src/u{i}.c",
     "gcc -O2 -Werror -c -o obj/net.o src/net.c: fatal error: net.h: No such file or directory", None),
    ("make-error", lambda i: f"make[2]: Entering directory '/build/m{i}'",
     "make[2]: *** [Makefile:40: obj/parse.o] Error 1", None),
    ("pytest-dots", lambda i: "tests/test_a.py .......... [ 50%]", "tests/test_a.py ....F..... [ 60%]", None),
    ("pytest-assert", lambda i: f"tests/test_m.py::test_{i} PASSED", "E       AssertionError: 3 != 4", None),
    ("repeat-unique", lambda i: "waiting for lock on /var/lib/app/state.db",
     "waiting for lock on /var/lib/app/state.db (held by worker 4242)", None),
    ("ansi-failed", lambda i: f"test io::tests::frame_{i} ... {GREEN}ok{RESET}",
     f"test io::tests::frame_short ... {RED}FAILED{RESET}", "test io::tests::frame_short ... FAILED"),
]


def buried():
    """5,000-line logs, one failure line at line 3,000 among noise lines: (name, bytes, [must-survive line])."""
    out = []
    for name, noise, line, survive in BURIED:
        lines = [noise(i) for i in range(5000)]
        lines[2999] = line
        out.append((name, ("\n".join(lines) + "\n").encode(), [(survive or line).encode()]))
    return out


# ---- traces ----

def _tools(rng, n=14):
    tools = []
    for k in range(n):
        props = {f"{w}_{j}": {"type": "string", "description": f"The {w} to use for step {j}."}
                 for j, w in enumerate(rng.shuffled(WORDS)[:6])}
        tools.append({"name": f"{WORDS[k % len(WORDS)].capitalize()}{k}",
                      "description": " ".join(rng.pick(WORDS) for _ in range(40)),
                      "input_schema": {"type": "object", "properties": props, "required": list(props)[:2]}})
    return tools


def _system(rng, stamp=None):
    head = "You are a coding agent working in a repository. Follow the project rules below.\n"
    if stamp:
        head += f"Current time: {stamp}\n"
    rules = "\n".join(f"- Rule {i}: " + " ".join(rng.pick(WORDS) for _ in range(18)) for i in range(60))
    return head + rules


def _session(rng, turns):
    msgs = []
    for t in range(turns):
        msgs.append({"role": "user", "content": [{"type": "text", "text": f"Step {t}: " +
                                                  " ".join(rng.pick(WORDS) for _ in range(60))}]})
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": " ".join(
            rng.pick(WORDS) for _ in range(120))}]})
    return msgs


def _stamp(t):
    return f"2026-12-03T23:{13 + t // 60:02d}:{(5 + 7 * t) % 60:02d}"


def traces(turns=20):
    """The same session logged four ways: name -> JSONL bytes."""
    out = {}
    for variant in ("stable", "timestamp-in-system", "tool-reorder", "instructions-prepended"):
        rng = Rng(31)
        tools, msgs = _tools(rng), _session(rng, turns)
        sys_rng_seed = 32
        reorder = Rng(33)
        lines = []
        for t in range(turns):
            hist = json.loads(json.dumps(msgs[:2 * t + 1]))
            hist[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
            stamp = _stamp(t) if variant == "timestamp-in-system" else None
            req = {"model": "claude-opus-5-5", "max_tokens": 8192,
                   "tools": reorder.shuffled(tools) if variant == "tool-reorder" else tools,
                   "system": [{"type": "text", "text": _system(Rng(sys_rng_seed), stamp),
                               "cache_control": {"type": "ephemeral"}}],
                   "messages": hist}
            if variant == "instructions-prepended":
                memo = (f"<system-reminder>Memory refreshed at {_stamp(t)}: {t + 3} notes, "
                        f"{' '.join(Rng(40 + t).pick(WORDS) for _ in range(30))}</system-reminder>")
                req["messages"][0]["content"].insert(0, {"type": "text", "text": memo})
            lines.append(json.dumps(req, ensure_ascii=False, separators=(",", ":")))
        out[variant] = ("\n".join(lines) + "\n").encode()
    return out


def instruction_files():
    """name -> bytes: a hand-written-style file (dates only) and one per volatile kind."""
    rng = Rng(51)
    body = "\n".join(f"- Rule {i} (decided 2026-11-{10 + i % 18:02d}): " + " ".join(rng.pick(WORDS) for _ in range(14))
                     for i in range(40)) + "\n"
    head = "# Project rules\n\n"
    out = {"clean": (head + body).encode()}
    inject = {
        "timestamp": "Session started 2026-12-03T23:13:05Z.\n",
        "clock": "Last sync: Thu Dec  3 23:13:05 PST 2026\n",
        "uuid": "Session id: 4f1c2d3e-9a8b-4c7d-8e6f-0a1b2c3d4e5f\n",
        "epoch": "Cache stamp 1764832385\n",
        "pid": "Agent PID: 48213\n",
        "tmp-path": "Scratch dir: /tmp/tmp.k3Jd9aQ1Zp/work\n",
        "git-status": "Working tree:\n M src/app.c\n?? notes.txt\n",
    }
    for name, line in inject.items():
        out[name] = (head + line + body).encode()
    out["tail-only"] = (head + body + "Generated 2026-12-03T23:13:05Z\n").encode()
    return out


def main():
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    for name, (data, _, _) in families().items():
        open(os.path.join(d, f"log-{name}.txt"), "wb").write(data)
    open(os.path.join(d, "log-1mib.txt"), "wb").write(big_log()[0])
    for name, data, _ in buried():
        open(os.path.join(d, f"buried-{name}.txt"), "wb").write(data)
    for name, data in traces().items():
        open(os.path.join(d, f"trace-{name}.jsonl"), "wb").write(data)
    for name, data in instruction_files().items():
        open(os.path.join(d, f"instructions-{name}.md"), "wb").write(data)


if __name__ == "__main__":
    main()
