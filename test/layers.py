"""Checks for `hookc compact` and `hookc prefix-audit`. Claim IDs (C<n>) refer to docs/CLAIMS.md.

The reference outputs come from test/compact_oracle.py and test/audit_oracle.py, written from DESIGN.md alone."""
import json
import math
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "benchmarks"))
import audit_oracle  # noqa: E402
import compact_oracle  # noqa: E402
import gen  # noqa: E402

MODES = ["auto", "pytest", "cargo", "jest", "make", "diff"]
MIB4 = 4 * 1024 * 1024

# Hand-made edge cases for the compactor steps (name, bytes).
EDGE = [
    ("empty", b""),
    ("one-newline", b"\n"),
    ("no-final-newline", b"a\nb\nc"),
    ("crlf", b"ok\r\nok\r\nok\r\nok\r\nok\r\n" * 20),
    ("cr-only-line", b"x\n\r\n\r\ny"),
    ("trailing-cr", b"a\n\r"),
    ("csi-colors", b"\x1b[1;31mFAILED\x1b[0m test\n\x1b[32mok\x1b[m\n"),
    ("csi-malformed", b"a\x1b[12\x01b\n\x1b[\n\x1b"),
    ("osc-link", b"see \x1b]8;;https://x.test\x07link\x1b]8;;\x07 here\n\x1b]0;title\x1b\\done\n"),
    ("osc-unterminated", b"\x1b]0;title never ends\nnext line\n" * 3),
    ("nf-and-fp", b"\x1b(Bplain\x1b7saved\x1b8\x1bMup\n"),
    ("esc-bracket-generic", b"\x1b[\x01x\n"),
    ("cr-pieces-guard", b"10%\rerror: disk full\r20%\rdone\n"),
    ("cr-pieces-plain", b"10%\r20%\r30%\rdone\n" * 6),
    ("location-guard", b"".join(b"   Compiling a%d v1\n" % i for i in range(8)) + b"  --> src/a.rs:3:5\n"),
    ("location-dot", b"".join(b"   Compiling a%d v1\n" % i for i in range(4)) + b"   Compiling b.rs:3 v1\n" +
     b"".join(b"   Compiling c%d v1\n" % i for i in range(4))),
    ("location-tab", b"".join(b"   Compiling a%d v1\n" % i for i in range(8)) + b"x\tsrc/a.rs:3\n"),
    ("no-location", b"".join(b"   Compiling a%d (at 10:30) v1\n" % i for i in range(8))),
    ("compile-flags", b"".join(b"gcc -Werror -Wno-error=x -c -o o%d.o s%d.c\n" % (i, i) for i in range(10))),
    ("compile-fatal", b"".join(b"gcc -Werror -c -o o%d.o s%d.c\n" % (i, i) for i in range(5)) +
     b"gcc -c -o x.o x.c: fatal error: x.h\n" + b"".join(b"cc -c -o p%d.o p%d.c\n" % (i, i) for i in range(5))),
    ("marker-not-shorter", b"ok\n" * 10),
    ("marker-shorter", b"ok\n" * 60),
    ("short-run", b"   Compiling a v1\n" * 3),
    ("guard-repeat", b"error: same\n" * 50),
    ("mixed-classes", b"".join(b"   Compiling c%d v1\ntest t%d ... ok\n" % (i, i) for i in range(10))),
    ("pytest-progress", b"tests/a.py ........ss.. [ 10%]\n" * 6 + b"tests/a.py ...F [ 20%]\n" +
     b"tests/b.py ....\n" * 6),
    ("pytest-pass-marks", b"".join(b"t.py::t%d PASSED [%3d%%]\n" % (i, i) for i in range(12)) +
     b"t.py::t PASSED [1000%]\n" + b"t.py::t PASSED[ 5%]\n" * 5),
    ("jest", "".join(f"  ✓ row {i}\n" for i in range(9)).encode() + b"PASS a.test.js\n" * 6 +
     "  ✕ bad\n".encode()),
    ("npm", b"".join(b"npm timing x%d done\n" % i for i in range(9)) + b"npm WARN deprecated x\n"),
    ("make-dir", b"".join(b"make[%d]: Entering directory '/b/%d'\n" % (i % 3, i) for i in range(9))),
    ("make-quiet", b"".join(b"  CC      a/%d.o\n" % i for i in range(9)) + b"  CC      bad.o: error\n"),
    ("pip", b"".join(b"Collecting p%d\n  Downloading p%d-1.0.whl\n" % (i, i) for i in range(9))),
    ("non-ascii-marks", "".join(f"  ✓ ok {i}\n" for i in range(6)).encode() + "× failed\n".encode() +
     "❌ x\n".encode() + "✘ y\n".encode() + "✗ z\n".encode()),
    ("guard-case", b"".join(b"   Compiling a%d TIMED OUT\n" % i for i in range(6))),
    ("diff-lock", b"diff --git a/web/yarn.lock b/web/yarn.lock\nindex 1..2\n--- a/web/yarn.lock\n+++ b/web/yarn.lock\n" +
     b"@@ -1 +1 @@\n" + b"-a error\n+b\n" * 10 + b"diff --git a/src/x.c b/src/x.c\n+++ b/src/x.c\n" + b"+x\n" * 6),
    ("diff-short", b"diff --git a/go.sum b/go.sum\n+++ b/go.sum\n+a\n-b\n+c\n"),
    ("diff-no-plus", b"diff --git a/Cargo.lock b/Cargo.lock\nBinary files differ\n" + b"x\n" * 5),
    ("diff-map", b"diff --git a/d/app.js.map b/d/app.js.map\n+++ b/d/app.js.map\n" + b"+m\n" * 9 +
     b"diff --git a/a.min.css b/a.min.css\n+++ b/a.min.css\n" + b"-c\n" * 9),
    ("diff-not-lock", b"diff --git a/package-lock.json.bak b/package-lock.json.bak\n+++ b/x\n" + b"+v\n" * 9),
    ("class-text-collision", b"cargo-progress\n" * 3 + b"   Compiling x v1\n" * 3),
]


def compact_suite(s, latency):
    run = lambda mode, data, extra=(): s.run([s.hookc, "compact", "--mode", mode, *extra], data)  # noqa: E731
    fams = gen.families()
    big, big_planted = gen.big_log()
    buried = gen.buried()
    shape = [(d.count(b"\n"), [i for x in p for i, ln in enumerate(compact_oracle.strip_escapes(d).split(b"\n"))
                                if x in ln]) for _, d, p in buried]
    s.check(len(buried) == 12 and all(n == 5000 and at == [2999] for n, at in shape),
            "C124 C125 the buried suite is 12 logs of 5,000 lines, each failure on line 3,000", repr(shape[:2]))
    s.check(all(len(t.splitlines()) == 20 for t in gen.traces().values()) and len(gen.traces()) == 4,
            "C124 C125 Table 3 traces are four logs of one 20-request session")
    inputs = [(f"family-{n}", d) for n, (d, _, _) in fams.items()] + [("1mib", big)]
    inputs += [(f"buried-{n}", d) for n, d, _ in buried] + [(f"edge-{n}", d) for n, d in EDGE]
    # C70 to C79, C70 C71 C72 C73 C74 C75 C76 C77 C78 C79 C80 C81 C82 C83 C84 C85 C86 C87 C88: byte-identical to the independent model, every input, every mode.
    same = total = 0
    for name, data in inputs:
        for mode in MODES:
            code, out, err = run(mode, data)
            ref = compact_oracle.compact(data, mode)
            total += 1
            same += s.check(code == 0 and out == ref and err == b"",
                            f"C70 C71 C72 C73 C74 C75 C76 C77 C78 C87 C80 C81 C82 C83 C84 C85 C86 C79 C88 compact differential {name} --mode {mode}",
                            f"exit {code}, {len(out)} bytes vs oracle {len(ref)}")
    s.check(total >= 300 and same == total, f"C70 C71 C72 C73 C74 C75 C76 C77 C78 C79 C80 C81 C82 C83 C84 C85 C86 C87 C88 C135 C171 C177 differential covered {same}/{total} input-mode pairs")
    # C60 C88, C60 C88: planted failure lines survive verbatim, and every run removes something.
    cases = [(f"family-{n}", d, p, m) for n, (d, p, m) in fams.items()] + [("1mib", big, big_planted, "auto")]
    cases += [(f"buried-{n}", d, p, "auto") for n, d, p in buried]
    for name, data, planted, mode in cases:
        for m in sorted({mode, "auto"}):
            out = run(m, data)[1]
            lines = set(out.split(b"\n"))
            missing = [p for p in planted if p not in lines]
            s.check(not missing, f"C60 C88 C136 recall {name} --mode {m}: {len(planted) - len(missing)}/{len(planted)}",
                    repr(missing[:2]))
            s.check(out.count(b"\n") < data.count(b"\n") and b"collapsed" in out,
                    f"C60 C88 vacuous-truth guard: {name} --mode {m} removed lines")
    # C60 C88: a line with a guard word is never removed unless an identical copy stays.
    for name, data in inputs:
        out_lines = set(run("auto", data)[1].split(b"\n"))
        clean = compact_oracle.strip_escapes(data) if hasattr(compact_oracle, "strip_escapes") else data
        guarded = [ln for ln in clean.replace(b"\r", b"\n").split(b"\n")
                   if ln and compact_oracle.has_guard(ln, ignore_flags=_compile_cmd(ln))
                   and not _in_generated_hunk(name)]
        missing = [ln for ln in guarded if ln not in out_lines]
        s.check(not missing, f"C60 C88 guarded lines kept: {name}", repr(missing[:2]))
    _compact_fail_open(s, run, fams)
    _compact_hook(s)
    if latency:
        for name, data in [(n, d) for n, (d, _, _) in fams.items()] + [("1mib", big)]:
            p50 = _p50([s.hookc, "compact"], data, 30)
            limit = 15.0 if name == "1mib" else 5.0
            s.check(p50 < limit, f"C142 compact p50 {name} {p50:.2f} ms < {limit:g} ms")


def _compile_cmd(line):
    t = line.lstrip(b" \t")
    return t.startswith((b"cc ", b"gcc ", b"clang ", b"c++ ", b"g++ ", b"clang++ ")) and (
        b" -c " in line or b" -o " in line)


def _in_generated_hunk(name):
    return name in ("family-git-diff", "edge-diff-lock", "edge-diff-map")


def _compact_fail_open(s, run, fams):
    over = fams["cargo"][0] * (MIB4 // len(fams["cargo"][0]) + 1)
    for label, data in (("over 4 MiB", over), ("invalid UTF-8", b"ok\n" * 50 + b"\xff\xfe\n" + b"ok\n" * 50),
                        ("overlong UTF-8", b"ok\n" * 50 + b"\xc0\xaf\n"), ("NUL byte", b"ok\n" * 50 + b"\x00\n"),
                        ("lone surrogate bytes", b"ok\n" * 50 + b"\xed\xa0\x80\n")):
        code, out, _ = run("auto", data)
        s.check(code == 0 and out == data, f"C61 C137 filter passes {label} through byte for byte",
                f"exit {code}, {len(out)} of {len(data)} bytes")
    code, out, err = s.run([s.hookc, "compact", "--mode", "nope"], b"ok\n" * 50)
    s.check(code == 2 and out == b"ok\n" * 50 and b"usage" in err, "C69 C176 a bad mode copies stdin and exits 2")
    code, out, err = s.run([s.hookc, "compact", "--bogus"], b"ok\n" * 50)
    s.check(code == 2 and out == b"ok\n" * 50 and b"usage" in err, "C69 an unknown argument copies stdin and exits 2")
    code, out, err = s.run([s.hookc, "compact", "--bogus", "--hook"], b"{}")
    s.check(code == 0 and out == b"" and err == b"", "C68 C69 --hook with a bad argument prints nothing and exits 0",
            f"exit {code}, stderr {err[:80]!r}")
    code, out, _ = s.run(["sh", "-c", f"'{s.hookc}' compact >&-"], b"x\n")
    s.check(code == 1, "C62 filter exits 1 when stdout cannot be written", f"exit {code}")
    code, out, _ = s.run([s.hookc, "compact"], fams["make"][0])
    s.check(code == 0, "C62 filter exits 0 on a clean write")


def _payload(resp, event="PostToolUse", tool="Bash"):
    return json.dumps({"session_id": "s", "hook_event_name": event, "tool_name": tool,
                       "tool_input": {"command": "cargo test"}, "tool_response": resp}).encode()


def _compact_hook(s):
    log = gen.families()["cargo"][0].decode()
    good = {"stdout": log, "stderr": "warning: x\n", "interrupted": False, "isImage": False, "n": 1.50e2}
    cases = [
        ("compacted reply", _payload(good)),
        ("stderr only", _payload({"stderr": log})),
        ("unchanged output", _payload({"stdout": "ok\n", "stderr": ""})),
        ("not Bash", _payload(good, tool="Read")),
        ("not PostToolUse", _payload(good, event="PreToolUse")),
        ("malformed JSON", _payload(good)[:-1]),
        ("trailing comma", b'{"hook_event_name":"PostToolUse","tool_name":"Bash","tool_response":{"stdout":"a"},}'),
        ("duplicate key in tool_response",
         _payload(good).replace(b'"stderr":', b'"stdout":"x","stderr":', 1)),
        ("duplicate top-level key", _payload(good).replace(b'"tool_name":', b'"tool_name":"Bash","tool_name":', 1)),
        ("NUL in stdout", _payload({"stdout": log + "\u0000"})),
        ("NUL in stdout, stderr compactable", _payload({"stdout": "a\u0000", "stderr": log})),
        ("tool_response a string", _payload(log)),
        ("no stdout or stderr", _payload({"output": log})),
        ("stdout not a string", _payload({"stdout": 5, "stderr": None})),
        ("lone surrogate", _payload(good).replace(b'"warning', b'"\\ud800warning', 1)),
        ("depth 65", _payload({"stdout": log, "x": json.loads("[" * 62 + "]" * 62)})),
        ("over 4 MiB", _payload({"stdout": log * (MIB4 // len(log) + 1)})),
        ("escapes survive", _payload({"stdout": log, "q": "a\"\\/\b\f\n\r\t\u0001é ", "k": [1, {"z": 0}]})),
        # Other runtimes' post-tool payloads: none lets a hook replace the output, so the reply is nothing.
        ("codex PostToolUse, tool_response a string",
         json.dumps({"session_id": "s", "turn_id": "t", "hook_event_name": "PostToolUse", "tool_name": "Bash",
                     "tool_input": {"command": "cargo test"}, "tool_response": log}).encode()),
        ("gemini-cli AfterTool", _payload(good, event="AfterTool", tool="run_shell_command")),
        ("cursor postToolUse", json.dumps({"hook_event_name": "postToolUse", "tool_name": "Shell",
                                           "tool_input": {"command": "cargo test"},
                                           "tool_output": json.dumps(good)}).encode()),
        ("antigravity PostToolUse", json.dumps({"hookEventName": "PostToolUse",
                                                "toolCall": {"name": "run_command",
                                                             "args": {"CommandLine": "cargo test"}}}).encode()),
    ]
    same = 0
    for label, raw in cases:
        code, out, err = s.run([s.hookc, "compact", "--hook"], raw)
        ref = compact_oracle.hook(raw)
        same += s.check(code == 0 and out == ref and err == b"", f"C63 C64 C120 C65 C66 C67 C68 hook: {label}",
                        f"exit {code}, {out[:120]!r} vs {ref[:120]!r}")
    code, out, _ = s.run([s.hookc, "compact", "--hook"], cases[0][1].replace(b'"n": 150.0', b'"n": 1.50e2'))
    reply = json.loads(out)["hookSpecificOutput"]
    r = reply["updatedToolOutput"]
    s.check(reply["hookEventName"] == "PostToolUse" and list(r) == list(good) and r["isImage"] is False and
            b'"n":1.50e2' in out and len(r["stdout"]) < len(log) // 10,
            "C65 C66 C67 C61 C63 C64 C68 C120 the reply keeps every tool_response member in order, numbers as written", out[:200].decode())
    s.check(same == len(cases), f"C61 C63 C64 C65 C66 C67 C68 C120 C137 hook fail-open cases agree with the model ({same}/{len(cases)})")


def _p50(argv, data, n):
    """Median wall ms of argv reading data from a file: a pipe fed by subprocess.communicate (512-byte writes
    through a poll loop) costs several ms per MiB on its own, which would time the harness, not hookc."""
    import subprocess
    import tempfile
    times = []
    with tempfile.TemporaryFile() as f:
        f.write(data)
        for _ in range(n):
            f.seek(0)
            t = time.perf_counter()
            subprocess.run(argv, stdin=f, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


# ---- prefix audit ----

def _req(msgs, tools=None, system=None, model=None, **extra):
    r = dict(extra)
    if model is not None:
        r["model"] = model
    if tools is not None:
        r["tools"] = tools
    if system is not None:
        r["system"] = system
    r["messages"] = msgs
    return json.dumps(r, ensure_ascii=False)


def _trace(*reqs):
    return ("\n".join(reqs) + "\n").encode()


U = lambda t: {"role": "user", "content": t}  # noqa: E731
A = lambda t: {"role": "assistant", "content": t}  # noqa: E731
T1, T2 = {"name": "Bash", "input_schema": {}}, {"name": "Read", "input_schema": {"cache_control": 1}}

TRACES = {
    "dup-key-first-line": b'{"messages":[],"model":"a","model":"b"}\n{"messages":[]}\n',
    "append-only": _trace(_req([U("a")], [T1], "sys"), _req([U("a"), A("b"), U("c")], [T1], "sys")),
    "cache-control-moves": _trace(
        _req([{"role": "user", "content": [{"type": "text", "text": "a", "cache_control": {"type": "ephemeral"}}]}]),
        _req([{"role": "user", "content": [{"type": "text", "text": "a"}]}, A("b"),
              {"role": "user", "content": [{"type": "text", "text": "c", "cache_control": {"type": "ephemeral"}}]}])),
    "model-change": _trace(_req([U("a")], model="m1"), _req([U("a"), A("b")], model="m2")),
    "model-nul": _trace(_req([U("a")], model="a\u0000x"), _req([U("a"), A("b")], model="a\u0000y")),
    "model-not-string": _trace(_req([U("a")], model=5), _req([U("a"), A("b")], model="m")),
    "model-one-side": _trace(_req([U("a")], model="m1"), _req([U("a"), A("b")])),
    "tool-reorder": _trace(_req([U("a")], [T1, T2]), _req([U("a"), A("b")], [T2, T1])),
    "tool-change": _trace(_req([U("a")], [T1, T2]), _req([U("a"), A("b")], [T1])),
    "tool-added": _trace(_req([U("a")], [T1]), _req([U("a"), A("b")], [T1, T2])),
    "system-edit": _trace(_req([U("a")], None, "rules at 2026-12-03T23:13:05"),
                          _req([U("a"), A("b")], None, "rules at 2026-12-03T23:14:41")),
    "system-added": _trace(_req([U("a")]), _req([U("a"), A("b")], None, "new")),
    "history-edit": _trace(_req([U("pid 4242 a"), A("b")]), _req([U("pid 4243 a"), A("b"), U("c")])),
    "truncated": _trace(_req([U("a"), A("b"), U("c")]), _req([U("a"), A("b")])),
    "gemini": _trace(json.dumps({"systemInstruction": {"parts": [{"text": "s"}]}, "contents": [U("a")]}),
                     json.dumps({"systemInstruction": {"parts": [{"text": "t"}]}, "contents": [U("a"), A("b")]})),
    "single": _trace(_req([U("a")])),
    "empty-messages": _trace(_req([])),
    "empty-lines": _trace(_req([U("a")]), "", _req([U("x")]), ""),
    "crlf": (_req([U("a")]) + "\r\n" + _req([U("a"), A("b")]) + "\r\n").encode(),
    "uuid-in-message": _trace(_req([U("id 4f1c2d3e-9a8b-4c7d-8e6f-0a1b2c3d4e5f")]),
                              _req([U("id 4f1c2d3e-9a8b-4c7d-8e6f-0a1b2c3d4e60"), A("b")])),
}
REFUSED = {
    "bad line 3": _trace(_req([U("a")]), _req([U("a")]), "{not json"),
    "duplicate key": _trace(_req([U("a")]), '{"messages":[],"messages":[]}'),
    "tools not array": _trace(_req([U("a")]), '{"messages":[],"tools":{}}'),
    "system null": _trace(_req([U("a")]), '{"messages":[],"system":null}'),
    "no messages": _trace(_req([U("a")]), '{"model":"m"}'),
    "whitespace line": _trace(_req([U("a")]), " "),
    "text over 4 MiB": b"# rules\n" + b"x" * MIB4,
    "text with NUL": b"# rules\x00\n",
    "text invalid UTF-8": b"# rules \xff\n",
}


def audit_suite(s, latency):
    run = lambda path, *a: s.run([s.hookc, "prefix-audit", *a, path])  # noqa: E731

    def audit_bytes(data, *a):
        return s.run([s.hookc, "prefix-audit", *a, "-"], data)

    fixtures = {f"trace-{n}": d for n, d in gen.traces().items()}
    fixtures.update({f"instructions-{n}": d for n, d in gen.instruction_files().items()})
    fixtures.update({f"edge-{n}": d for n, d in TRACES.items()})
    pricings = [("anthropic", None, None), ("openai", None, None), ("gemini", None, None), (None, 0.05, None),
                (None, 0.25, 2.0)]
    agree = total = 0
    for name, data in fixtures.items():
        for preset, r, w in pricings:
            args = ["--json"] + (["--pricing", preset] if preset else [])
            args += (["--read", str(r)] if r is not None else []) + (["--write", str(w)] if w is not None else [])
            code, out, err = audit_bytes(data, *args)
            want_code, want = audit_oracle.audit(data, preset or "anthropic", r, w)
            got = json.loads(out) if code != 2 else None
            total += 1
            agree += s.check(code == want_code and _same(got, want), f"C89 C90 C91 C104 C105 C106 C107 C93 C94 C95 C96 C97 C98 C99 C100 C101 C102 C108 C109 C110 C111 C113 C114 C116 C117 C118 C138 C171 C178 C180 C182 audit differential {name} {args[1:]}",
                             f"exit {code} vs {want_code}\n     C: {json.dumps(got)[:300]}\n     O: {json.dumps(want)[:300]}")
    s.check(agree == total and total >= 100, f"C89 C90 C91 C93 C94 C95 C96 C97 C98 C99 C100 C101 C102 C104 C105 C106 C107 C108 C109 C110 C111 C113 C114 C116 C117 C118 C138 C171 C178 C180 C182 audit differential agreed on {agree}/{total} runs")
    _audit_controls(s, audit_bytes, run)
    if latency:
        for name, data in gen.instruction_files().items():
            p50 = _p50([s.hookc, "prefix-audit", "--check", "-"], data, 20)
            s.check(p50 < 5.0, f"C142 prefix-audit --check p50 {name} {p50:.2f} ms < 5 ms")
        for name, data in gen.traces().items():
            p50, mib = _p50([s.hookc, "prefix-audit", "-"], data, 30), len(data) / (1 << 20)
            s.check(p50 / mib < 25.0, f"C142 prefix-audit p50 {name} {p50 / mib:.2f} ms per MiB < 25")


def _same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isclose(a, b, rel_tol=1e-9)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b and type(a) is type(b)


def _audit_controls(s, audit_bytes, run):
    tr = gen.traces()
    rep = lambda data, *a: json.loads(audit_bytes(data, "--json", *a)[1])  # noqa: E731
    stable = rep(tr["stable"])
    s.check(stable["invalidations"] == [] and stable["reuse"] == 1 and stable["cost_multiplier"] == 1,
            "C107 C108 C109 C110 C111 C118 a stable trace (cache_control moving every turn) has no invalidation, reuse 1", json.dumps(stable)[:300])
    expect = {"timestamp-in-system": ("system-edit", "timestamp", "system"),
              "tool-reorder": ("tool-reorder", None, "tools[0]"),
              "instructions-prepended": ("history-edit", "timestamp", "messages[0]")}
    for name, (cause, vol, seg) in expect.items():
        r = rep(tr[name])
        inv = r["invalidations"]
        s.check(len(inv) == r["requests"] - 1 and all(i["cause"] == cause and i["volatile"] == vol and
                                                       i["segment"] == seg for i in inv),
                f"C108 C109 C110 {name}: every turn invalidated, cause {cause}, volatile {vol}, segment {seg}")
        s.check(r["cost_multiplier"] > 1.5 and r["reuse"] < 0.8, f"C111 C117 {name} costs more than the stable trace",
                f"{r['cost_multiplier']} {r['reuse']}")
        c_stable = audit_bytes(tr["stable"], "--json")[0]
        s.check(audit_bytes(tr[name], "--json")[0] == 1 and c_stable == 0, f"C103 C118 C139 {name} exits 1, stable exits 0")
    r = rep(TRACES["model-change"])
    s.check(r["invalidations"][0]["offset"] == 0 and r["invalidations"][0]["cause"] == "model-change",
            "C107 C108 C109 a model change resets the prefix to 0")
    r = rep(TRACES["model-nul"])
    s.check([i["cause"] for i in r["invalidations"]] == ["model-change"] and r["invalidations"][0]["offset"] == 0,
            "C107 C192 models that differ only after a NUL byte are a model change", json.dumps(r)[:300])
    s.check(rep(TRACES["model-not-string"])["invalidations"] == [], "C192 a non-string model counts as absent")
    s.check(rep(TRACES["truncated"])["invalidations"] == [], "C107 a request that is a prefix of the last is no loss")
    r = rep(TRACES["system-edit"])
    s.check(r["invalidations"][0]["volatile"] == "timestamp", "C110 a changed timestamp is named as the cause")
    r = rep(TRACES["uuid-in-message"])
    s.check(r["invalidations"][0]["volatile"] == "uuid" and r["invalidations"][0]["cause"] == "history-edit",
            "C110 a changed uuid in history is named")
    r = rep(TRACES["single"])
    s.check(r["reuse"] is None and r["cost_multiplier"] == 1, "C111 C117 one request: reuse null, multiplier 1")
    s.check(rep(TRACES["empty-messages"])["cost_multiplier"] is None, "C111 C117 nothing to price: multiplier null")
    for label, data in REFUSED.items():
        code, out, err = audit_bytes(data, "--json")
        s.check(code == 2 and out == b"" and err, f"C92 C91 C102 C103 C118 refused input exits 2 with a reason: {label}",
                f"exit {code} {err[:120]!r}")
        code, out, err = audit_bytes(data, "--check")
        s.check(code == 0 and out == b"", f"C119 --check never exits 2: {label}", f"exit {code}")
    dup_first = b'{"messages":[],"model":"a","model":"b"}\n{"messages":[]}\n'
    r = rep(dup_first)
    s.check(r["mode"] == "text", "C89 C90 a first line repeating a top-level key is not a trace", json.dumps(r)[:200])
    edge = b"# rules\n" + b"x" * (MIB4 - 8)
    s.check(audit_bytes(edge, "--json")[0] == 0, "C92 an instruction file of exactly 4 MiB is audited")
    code, out, err = run("/nonexistent/CLAUDE.md")
    s.check(code == 2 and out == b"" and err, "C103 C118 an unreadable file exits 2, never a clean report")
    code, out, err = run("/nonexistent/CLAUDE.md", "--check")
    s.check(code == 0 and out == b"", "C119 C139 --check exits 0 on an unreadable file")
    files = gen.instruction_files()
    code, out, err = audit_bytes(files["timestamp"], "--check")
    s.check(code == 1 and out == b"" and b"volatile span" in err, "C119 --check: findings on stderr, exit 1", err)
    code, out, err = audit_bytes(files["clean"], "--check")
    s.check(code == 0 and out == b"" and err == b"", "C119 --check: a clean file is silent, exit 0")
    r = rep(files["clean"])
    s.check(r["findings"] == [] and r["stable_prefix_bytes"] == len(files["clean"]),
            "C94 C95 C96 C97 C98 C99 hand-written dates are not volatile")
    r = rep(files["tail-only"])
    s.check(r["stable_prefix_bytes"] == r["findings"][0]["offset"] > len(files["tail-only"]) // 2,
            "C93 C100 C101 stable_prefix_bytes is the first span's offset")
    for kind in ("timestamp", "uuid", "epoch", "pid", "tmp-path", "git-status"):
        r = rep(files[kind])
        want = 4 if kind == "git-status" else 3
        s.check(r["findings"] and r["findings"][0]["kind"] == kind and r["findings"][0]["line"] == want,
                f"C94 C95 C96 C97 C98 C99 C93 C100 C101 an injected {kind} is found on line {want}", json.dumps(r["findings"][:1]))
    code, out, _ = audit_bytes(files["uuid"])
    s.check(code == 1 and b"3:" in out and b"uuid" in out, "C115 C116 C117 C165 text report names line, kind and text")
    code, out, _ = audit_bytes(gen.traces()["tool-reorder"])
    s.check(code == 1 and b"tool-reorder" in out and b"cost" in out, "C115 C116 C117 C166 trace text report")
    _, js, _ = audit_bytes(gen.traces()["tool-reorder"], "--json")
    unc = json.loads(js)["uncached_bytes"]
    s.check(f"uncached {unc} bytes (~{unc // 4} tokens)".encode() in out,
            "C112 the token figure is bytes / 4, beside the byte count the ratios use", out[-300:].decode())
    for args in (["--pricing", "nope"], ["--read", "-1"], ["--write", "0"], ["--pricing", "openai", "--read", "1"],
                 ["--bogus"], []):
        code, out, err = s.run([s.hookc, "prefix-audit", *args] + (["-"] if args else []), b"x")
        s.check(code == 2 and b"usage" in err, f"C103 C118 bad arguments exit 2: {args}")
    r = rep(TRACES["append-only"], "--read", "0.2")
    s.check(r["pricing"] == {"name": "custom", "read": 0.2, "write": 1.25}, "C113 C114 --read alone keeps the anthropic write")
    for preset, rw in (("anthropic", (0.1, 1.25)), ("openai", (0.1, 1.0)), ("gemini", (0.1, 1.0))):
        p = rep(TRACES["append-only"], "--pricing", preset)["pricing"]
        s.check((p["name"], p["read"], p["write"]) == (preset,) + rw, f"C113 C114 preset {preset}")


def compat_suite(s, write):
    """C3 C140: an entry named like a subcommand still gates, because a run-mode line holds `--`."""
    cfg = os.path.join(s.tmp, "compat.toml")
    write(cfg, '[compact]\nfield = "command"\ncontains = ["rm "]\n[prefix-audit]\nfield = "command"\n'
               'contains = ["rm "]\n')
    sent = os.path.join(s.tmp, "compat-sentinel")
    hook = ["sh", "-c", f"cat > /dev/null; echo ran > {sent}; echo hook-out"]
    for name in ("compact", "prefix-audit"):
        for cmd, should_run in (("ls -la", False), ("rm -rf x", True)):
            if os.path.exists(sent):
                os.remove(sent)
            raw = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                              "tool_input": {"command": cmd}}).encode()
            env = dict(s.env, HOOKC_CONFIG=cfg)
            code, out, err = s.run([s.hookc, name, "--"] + hook, raw, env=env)
            ran = os.path.exists(sent)
            s.check(code == 0 and ran == should_run and out == (b"hook-out\n" if should_run else b""),
                    f"C3 entry named {name} still gates ({cmd!r} -> {'run' if should_run else 'skip'})")
    code, out, _ = s.run([s.hookc, "--version"])
    s.check(out == b"hookc 0.3.0\n", "C3 version 0.3.0")
