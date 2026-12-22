#!/usr/bin/env python3
"""hookc test suite. Claim IDs (C<n>) refer to docs/CLAIMS.md.

  python3 test/run_tests.py --bin DIR [--fail-fast] [--no-latency]
"""
import argparse
import base64
import concurrent.futures as cf
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import layers  # noqa: E402
import oracle  # noqa: E402

HOOKS = os.path.join(HERE, "hooks")
CONFIG = os.path.join(HERE, "hookc.toml")
PY = sys.executable
REFERENCE = ["guard_rm", "protect_paths", "prompt_tag", "commit_note"]


class Suite:
    def __init__(self, bin_dir, fail_fast):
        self.hookc = os.path.abspath(os.path.join(bin_dir, "hookc"))
        self.bench = os.path.abspath(os.path.join(bin_dir, "hook-bench"))
        self.fail_fast = fail_fast
        self.failures = 0
        self.passed = 0
        self.tmp = tempfile.mkdtemp(prefix="hookc-test-")
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, "home"), LC_ALL="C.UTF-8")
        self.env.pop("HOOKC_CONFIG", None)
        for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME"):  # the suite's HOME decides every default path
            self.env.pop(var, None)
        os.makedirs(self.env["HOME"])

    def check(self, ok, label, detail=""):
        if not re.match(r"C\d+\b", label):  # C169: every check names a claim in docs/CLAIMS.md
            ok, detail = False, f"label names no claim; {detail}"
        if ok:
            self.passed += 1
            return True
        self.failures += 1
        print(f"FAIL {label}" + (f"\n     {detail}" if detail else ""), flush=True)
        if self.fail_fast:
            shutil.rmtree(self.tmp, ignore_errors=True)
            os._exit(1)
        return False

    def run(self, argv, stdin=b"", env=None, cwd=None, timeout=60):
        p = subprocess.run(argv, input=stdin, capture_output=True, env=env or self.env, cwd=cwd, timeout=timeout)
        return p.returncode, p.stdout, p.stderr


def hook_cmd(name):
    return [PY, os.path.join(HOOKS, name + ".py")]


def load_corpus():
    with open(os.path.join(HERE, "corpus.jsonl")) as f:
        return [(d["name"], base64.b64decode(d["b64"])) for d in map(json.loads, f)]


# Corpus name prefixes -> (the decision-order claims they exercise, what the category shows).
CATEGORIES = [
    ("C5 C6", "field paths: command, file_path and prompt payloads", ("bash-", "path-", "prompt-", "post-")),
    ("C31", "invalid UTF-8 runs the hook", ("bytes-",)),
    ("C31", "non-RFC-8259 JSON runs the hook",
     ("struct-nan", "struct-infinity", "struct-trailing-comma", "struct-single-quotes", "struct-comment",
      "struct-leading-zero", "struct-plus-number", "struct-dot-number", "struct-bad-escape", "struct-short-u",
      "struct-raw-", "struct-truncated", "struct-trailing-garbage", "struct-two-objects", "struct-empty",
      "struct-whitespace-only", "struct-true-typo", "fuzz-")),
    ("C31", "a non-object top level runs the hook", ("struct-top-",)),
    ("C31", "nesting past 64 runs the hook, 64 is decided normally", ("depth-",)),
    ("C31", "lone surrogates run the hook, pairs decode", ("struct-lone-", "struct-reversed-pair", "escaped-emoji")),
    ("C20 C31", "a repeated key on the read path runs the hook", ("struct-dup-",)),
    ("C34 C181", "tool_name checks against tools, a NUL tool name runs", ("struct-tool-name-", "path-")),
    ("C20 C35", "a missing, non-string or NUL-holding field runs the hook",
     ("struct-tool-input-", "struct-command-", "struct-prompt-", "struct-path-", "escaped-nul")),
    ("C36 C167", "triggers match the decoded field, as bytes", ("escaped-", "bash-trigger-")),
]


def claims_for(name, want):
    return [label for _, label, prefixes in CATEGORIES if name.startswith(prefixes)]


def differential(s):
    """T1 (C21 C22, C21 C22) and T3 (C2 C20 C27 C30 C31 C32 C33 C34 C35 C36): every payload x every reference hook, direct vs through hookc, and the sentinel
    against the oracle's run/skip prediction (C2 C30 C31 C32 C33 C34 C35 C36 to C36)."""
    corpus = load_corpus()
    entries = oracle.load_entries(CONFIG)
    jobs = [(name, raw, hook) for name, raw in corpus for hook in REFERENCE]

    def one(job):
        name, raw, hook = job
        sent = os.path.join(s.tmp, f"sent-{hook}-{name}")
        env = dict(s.env, HOOKC_SENTINEL=sent + ".direct")
        direct = s.run(hook_cmd(hook), raw, env=env)
        env = dict(s.env, HOOKC_SENTINEL=sent + ".hookc")
        gated = s.run([s.hookc, "-c", CONFIG, hook, "--"] + hook_cmd(hook), raw, env=env)
        reached = os.path.exists(sent + ".hookc")
        return name, hook, direct, gated, reached, oracle.decide(raw, entries.get(hook))

    runs = 0
    agree = {}  # claim -> [pairs, pairs where hookc matched the real hook and the oracle]
    with cf.ThreadPoolExecutor(max_workers=int(os.environ.get("HOOKC_TEST_JOBS", os.cpu_count() or 4))) as ex:
        for name, hook, direct, gated, reached, want in ex.map(one, jobs):
            runs += want == "run"
            good = direct == gated and reached == (want == "run")
            for claim in claims_for(name, want):
                agree.setdefault(claim, [0, 0])
                agree[claim][0] += 1
                agree[claim][1] += good
            if want == "skip":
                s.check(gated == (0, b"", b""), f"C37 skip writes nothing: {name} x {hook}", repr(gated))
            s.check(direct == gated, f"C21 C22 C129 C170 C175 C179 differential {name} x {hook}",
                    f"direct={direct[0]} {direct[1][:80]!r} {direct[2][-120:]!r}\n     hookc={gated[0]} "
                    f"{gated[1][:80]!r} {gated[2][-120:]!r}")
            s.check(reached == (want == "run"), f"C2 C20 C27 C30 C31 C32 C33 C34 C35 C36 sentinel {name} x {hook}",
                    f"oracle says {want}, real hook {'ran' if reached else 'did not run'}")
    for claim, label, _ in CATEGORIES:
        total, good = agree.get(label, [0, 0])
        s.check(total > 0 and good == total, f"{claim} {label}", f"{good}/{total} pairs agree")
    s.check(len(corpus) >= 200, "C21 C22 C129 C170 corpus size", f"{len(corpus)} payloads")
    s.check(runs >= 60, "C2 C20 C27 C30 C31 C32 C33 C34 C35 C36 C131 C175 run floor", f"{runs} run pairs")
    skips = len(jobs) - runs
    s.check(skips >= 200, "C2 C20 C27 C30 C31 C32 C33 C34 C35 C36 skip floor (the fast path is exercised)", f"{skips} skip pairs")
    print(f"differential: {len(corpus)} payloads x {len(REFERENCE)} hooks = {len(jobs)} pairs, "
          f"{runs} run, {skips} skip")


RT_CONFIG = os.path.join(HERE, "runtimes.toml")


def load_runtime_fixture():
    with open(os.path.join(HERE, "runtimes.jsonl")) as f:
        return [(d["name"], d["runtime"], base64.b64decode(d["b64"])) for d in map(json.loads, f)]


def runtime_differential(s):
    """T15 (C2 C21 C22 to C2 C36) and T16 (C18 C19 C21 C22): every runtime's golden payloads x every runtime's reference hooks, direct
    vs through hookc, with each entry's runtime set and with it detected; the sentinel against the oracle."""
    fixture = load_runtime_fixture()
    entries = oracle.load_entries(RT_CONFIG)
    detected_cfg = write(os.path.join(s.tmp, "rt", "detected.toml"),
                         "".join(l for l in open(RT_CONFIG) if not l.startswith("runtime = ")))
    detected = oracle.load_entries(detected_cfg)
    jobs = [(n, rt, raw, e) for n, rt, raw in fixture for e in entries]

    def one(job):
        name, rt, raw, entry = job
        role, hook_rt = entry.split("-", 1)
        cmd = [PY, os.path.join(HOOKS, "rt_hook.py"), role, hook_rt]
        sent = os.path.join(s.tmp, "rt", f"sent-{entry}-{name}")
        direct = s.run(cmd, raw, env=dict(s.env, HOOKC_SENTINEL=sent + ".direct"))
        res = [direct]
        for tag, cfg, ents in (("set", RT_CONFIG, entries), ("det", detected_cfg, detected)):
            gated = s.run([s.hookc, "-c", cfg, entry, "--"] + cmd, raw, env=dict(s.env, HOOKC_SENTINEL=sent + tag))
            res.append((tag, gated, os.path.exists(sent + tag), oracle.decide(raw, ents[entry])))
        return name, rt, entry, res

    counts = {}
    with cf.ThreadPoolExecutor(max_workers=int(os.environ.get("HOOKC_TEST_JOBS", os.cpu_count() or 4))) as ex:
        for name, rt, entry, res in ex.map(one, jobs):
            direct = res[0]
            own = entry.split("-", 1)[1] == rt
            for tag, gated, reached, want in res[1:]:
                key = (tag, own, want)
                counts[key] = counts.get(key, 0) + 1
                claim = "C2 C21 C22 C143 C185" if own else "C18 C19 C21 C22 C144"
                s.check(direct == gated, f"{claim} runtime differential ({tag}) {name} x {entry}",
                        f"direct={direct!r:.200}\n     hookc={gated!r:.200}")
                s.check(reached == (want == "run"), f"C4 C5 C6 C7 C8 C9 C10 C11 C12 C13 C14 C17 C18 C19 C20 C27 C33 C34 C35 C36 runtime sentinel ({tag}) {name} x {entry}",
                        f"oracle says {want}, real hook {'ran' if reached else 'did not run'}")
    for rt in sorted({r for _, r, _ in fixture}):
        skips = sum(1 for n, r, raw in fixture if r == rt for e in entries
                    if e.endswith(rt) and oracle.decide(raw, entries[e]) == "skip")
        s.check(skips >= 20, f"C2 C36 C143 {rt}: the fast path is exercised", f"{skips} skip pairs")
    print(f"runtimes: {len(fixture)} payloads x {len(entries)} hooks x 2 configs = {2 * len(jobs)} gated runs, "
          + ", ".join(f"{t}/{'own' if o else 'cross'}/{w} {n}" for (t, o, w), n in sorted(counts.items())))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def digest_line(raw):
    return f"{len(raw)} {hashlib.sha256(raw).hexdigest()}\n".encode()


def fail_open(s):
    """T2 (C130): every doubt runs the real hook with byte-identical stdin."""
    cfg = write(os.path.join(s.tmp, "fo", "hookc.toml"),
                '[digest]\nfield = "command"\ncontains = ["NEVER-MATCHES"]\n')
    benign = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}})
    padding = "x" * (5 * 1024 * 1024)
    big_valid = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": "NEVER-MATCHES " + "y" * (3 * 1024 * 1024)}})
    payloads = {
        "malformed-json": b'{"hook_event_name": "PreToolUse", "tool_input": {"command": "ls"',
        "oversized-stdin": json.dumps({"hook_event_name": "PreToolUse", "tool_input": {"command": "ls"},
                                       "pad": padding}).encode(),
        "unknown-event": json.dumps({"hook_event_name": "Stop", "tool_input": {"command": "ls"}}).encode(),
        "binary-stdin": bytes(range(256)) * 64,
        "big-trigger-3MiB": big_valid.encode(),
    }
    corrupt = {
        "missing-config": os.path.join(s.tmp, "fo", "absent.toml"),
        "corrupt-syntax": write(os.path.join(s.tmp, "fo", "syntax.toml"), '[digest\nfield = "command"\n'),
        "unknown-key": write(os.path.join(s.tmp, "fo", "key.toml"),
                             '[digest]\nfield = "command"\ncontains = ["NEVER-MATCHES"]\nmatch = "x"\n'),
        "bad-regex": write(os.path.join(s.tmp, "fo", "regex.toml"),
                           '[digest]\nfield = "command"\nregex = ["([unclosed"]\n'),
        "missing-entry": write(os.path.join(s.tmp, "fo", "other.toml"),
                               '[other]\nfield = "command"\ncontains = ["NEVER-MATCHES"]\n'),
        "empty-tools": write(os.path.join(s.tmp, "fo", "empty-tools.toml"),
                             '[digest]\ntools = []\nfield = "command"\ncontains = ["NEVER-MATCHES"]\n'),
        "empty-triggers": write(os.path.join(s.tmp, "fo", "empty.toml"),
                                '[digest]\nfield = "command"\ncontains = []\n'),
        "bad-sibling-entry": write(os.path.join(s.tmp, "fo", "sibling.toml"),
                                   '[digest]\nfield = "command"\ncontains = ["NEVER-MATCHES"]\n'
                                   '[broken]\nfield = "commands"\ncontains = ["x"]\n'),
        "not-utf8": write(os.path.join(s.tmp, "fo", "latin1.toml"), "") and os.path.join(s.tmp, "fo", "latin1.toml"),
    }
    with open(corrupt["not-utf8"], "wb") as f:
        f.write(b'[digest]\nfield = "command"\ncontains = ["caf\xe9"]\n')

    def probe(label, cfg_path, raw, expect_run=True, extra_env=None):
        sent = os.path.join(s.tmp, "fo", f"sent-{label}")
        env = dict(s.env, HOOKC_SENTINEL=sent, **(extra_env or {}))
        code, out, err = s.run([s.hookc, "-c", cfg_path, "digest", "--"] + hook_cmd("digest"), raw, env=env)
        ran = os.path.exists(sent)
        if expect_run:
            s.check(ran and out == digest_line(raw) and code == 0 and err == b"", f"C28 C29 C30 C31 C32 C33 C36 C40 C130 fail-open {label}",
                    f"ran={ran} code={code} out={out[:90]!r} err={err[:200]!r}")
        else:
            s.check(not ran and (code, out, err) == (0, b"", b""), f"C28 C29 C30 C31 C32 C33 C36 C40 control {label}",
                    f"ran={ran} code={code} out={out[:90]!r} err={err[:200]!r}")

    probe("control-valid-no-match", cfg, benign.encode(), expect_run=False)
    for label, raw in payloads.items():
        probe(label, cfg, raw)
    for label, path in corrupt.items():
        probe(label, path, benign.encode())
    # C30: the 4 MiB boundary. Exactly 4 MiB is decided normally (skip); one byte more runs.
    head = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "p": ""})
    exact = (head[:-2] + "z" * (4 * 1024 * 1024 - len(head)) + '"}').encode()
    s.check(len(exact) == 4 * 1024 * 1024, "C30 boundary payload size")
    probe("at-4MiB", cfg, exact, expect_run=False)
    probe("over-4MiB-by-1", cfg, exact[:-2] + b'z"}')
    # C22 C40 exit code and stderr pass through; argv after -- reaches execvp unchanged (C38).
    code, out, err = s.run([s.hookc, "-c", corrupt["missing-config"], "x", "--", "sh", "-c", "echo out; echo err >&2; exit 3"],
                           b"{}")
    s.check((code, out, err) == (3, b"out\n", b"err\n"), "C22 C40 exit and stderr passthrough", f"{code} {out!r} {err!r}")
    code, out, _ = s.run([s.hookc, "-c", corrupt["missing-config"], "x", "--", "printf", "%s|", "a", "b c", "-c", "--"])
    s.check(out == b"a|b c|-c|--|", "C38 argv passthrough", repr(out))
    # C23: arguments hookc cannot read still run the hook after --.
    for label, argv in {"no-name": [s.hookc, "--"], "dangling-c": [s.hookc, "-c", "--"],
                        "extra-word": [s.hookc, "-c", cfg, "digest", "extra", "--"]}.items():
        sent = os.path.join(s.tmp, "fo", f"sent-args-{label}")
        code, out, _ = s.run(argv + hook_cmd("digest"), benign.encode(), env=dict(s.env, HOOKC_SENTINEL=sent))
        s.check(os.path.exists(sent) and out == digest_line(benign.encode()), f"C23 malformed args {label}")
    # C39 usage; C41 exec failure.
    code, out, err = s.run([s.hookc, "name"])
    s.check(code == 1 and b"usage" in err and out == b"", "C39 no -- exits 1 with usage", f"{code} {err!r}")
    code, out, err = s.run([s.hookc, "name", "--"])
    s.check(code == 1 and b"usage" in err, "C39 nothing after -- exits 1 with usage")
    code, out, err = s.run([s.hookc, "-c", cfg, "digest", "--", "/nonexistent/hook-binary"], b"{}")
    s.check(code == 127 and b"hookc:" in err, "C41 exec failure exits 127 when the command is not found", f"{code} {err!r}")
    plain = write(os.path.join(s.tmp, "fo", "not-executable"), "#!/bin/sh\n")
    code, out, err = s.run([s.hookc, "-c", cfg, "digest", "--", plain], b"{}")
    s.check(code == 126 and b"hookc:" in err and out == b"", "C41 exec failure exits 126 when it cannot run", f"{code} {err!r}")


def config_paths(s):
    """C25 precedence (-c, then $HOOKC_CONFIG, then ~/.claude/hookc.toml) and C32 exact entry names."""
    run_cfg = write(os.path.join(s.tmp, "cp", "run.toml"), '[e]\nfield = "command"\ncontains = ["ls"]\n')
    skip_cfg = write(os.path.join(s.tmp, "cp", "skip.toml"), '[e]\nfield = "command"\ncontains = ["zzz"]\n')
    home_cfg = os.path.join(s.env["HOME"], ".claude", "hookc.toml")
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                          "tool_input": {"command": "ls"}}).encode()

    def ran(prefix, env_extra, name="e"):
        sent = os.path.join(s.tmp, "cp", "sent")
        if os.path.exists(sent):
            os.unlink(sent)
        env = dict(s.env, HOOKC_SENTINEL=sent, **env_extra)
        s.run([s.hookc] + prefix + [name, "--"] + hook_cmd("digest"), payload, env=env)
        return os.path.exists(sent)

    write(home_cfg, open(skip_cfg).read())
    s.check(not ran([], {}), "C25 ~/.claude/hookc.toml is the default")
    s.check(ran([], {"HOOKC_CONFIG": run_cfg}), "C25 $HOOKC_CONFIG beats ~/.claude/hookc.toml")
    s.check(not ran(["-c", skip_cfg], {"HOOKC_CONFIG": run_cfg}), "C25 -c beats $HOOKC_CONFIG")
    s.check(ran(["-c", skip_cfg], {}, name="E"), "C32 entry names match exactly (case)")
    s.check(ran(["-c", skip_cfg], {}, name="e2"), "C32 entry names match exactly (prefix)")
    xdg_default = os.path.join(s.env["HOME"], ".config", "hookc", "hookc.toml")
    write(xdg_default, open(run_cfg).read())
    s.check(ran([], {}), "C25 ~/.config/hookc/hookc.toml beats the legacy ~/.claude/hookc.toml")
    xdg = os.path.join(s.tmp, "cp", "xdg")
    write(os.path.join(xdg, "hookc", "hookc.toml"), open(skip_cfg).read())
    s.check(not ran([], {"XDG_CONFIG_HOME": xdg}), "C25 $XDG_CONFIG_HOME/hookc/hookc.toml replaces ~/.config")
    s.check(ran([], {"XDG_CONFIG_HOME": "rel/xdg"}), "C25 a relative $XDG_CONFIG_HOME is ignored")
    s.check(not ran([], {"XDG_CONFIG_HOME": os.path.join(s.tmp, "cp", "none")}),
            "C25 the legacy file is used when the XDG file does not exist")
    os.unlink(xdg_default)
    os.unlink(home_cfg)
    s.check(ran([], {}), "C32 no config anywhere runs the hook")


BAD_CLAIMS = {"runtime-unknown": "C26", "runtime-number": "C26", "native-of-other-runtime": "C27", "kind-case": "C27",
              "skip-stdout-array": "C26", "empty-regex-item": "C28",
              "event-other": "C26", "event-number": "C26", "tools-string": "C26", "tools-number-item": "C26",
              "field-missing": "C26 C28", "field-other": "C26", "no-triggers": "C26 C28", "empty-triggers": "C28",
              "contains-string": "C26 C28", "regex-bad": "C29", "empty-contains-item": "C26 C28", "tools-empty": "C26 C195", "tools-empty-item": "C26 C195"}


def config_strictness(s):
    """C26 to C29, C52: `hookc check` accepts the subset and rejects everything else."""
    ok = {
        "minimal": '[a]\nfield = "command"\ncontains = ["x"]\n',
        "all-keys": '[a]\nevent = "PreToolUse"\ntools = ["Bash", "Edit"]\nfield = "file_path"\ncontains = ["x"]\nregex = ["^y$"]\n',
        "quoted-name": '["my hook"]\nfield = "prompt"\nregex = [\'a|b\']\n',
        "literal-and-escapes": "[a]\nfield = 'command'\ncontains = [\"tab\\there\", 'C:\\path', \"\\u00e9\", \"\\U0001F680\"]\n",
        "multiline-array": '[a]\nfield = "command"\ncontains = [\n  "x",  # one\n  "y",\n]\n',
        "comments-blank": '# top\n\n[a]  # entry\nfield = "command"   # f\ncontains = ["x"]\n\n',
        "event-user-prompt": '[a]\nevent = "UserPromptSubmit"\nfield = "prompt"\ncontains = ["x"]\n',
        "empty-file": "",
        "crlf": '[a]\r\nfield = "command"\r\ncontains = ["x"]\r\n',        "runtime-kind": '[a]\nruntime = "cursor"\nevent = "pre-tool"\nfield = "command"\ncontains = ["x"]\n',
        "runtime-native": '[a]\nruntime = "antigravity"\nevent = "PreInvocation"\nfield = "prompt"\ncontains = ["x"]\n',
        "native-any-runtime": '[a]\nevent = "BeforeTool"\nfield = "command"\ncontains = ["x"]\n',
        "kinds": '[a]\nevent = "post-tool"\nfield = "command"\ncontains = ["x"]\n[b]\nevent = "prompt"\nfield = "prompt"\ncontains = ["x"]\n',
        "skip-stdout": '[a]\nruntime = "antigravity"\nfield = "command"\ncontains = ["x"]\nskip_stdout = "{\\"decision\\": \\"allow\\"}\\n"\n',
    }
    bad = {
        "event-other": '[a]\nevent = "Stop"\nfield = "command"\ncontains = ["x"]\n',
        "event-number": '[a]\nevent = 1\nfield = "command"\ncontains = ["x"]\n',
        "tools-string": '[a]\ntools = "Bash"\nfield = "command"\ncontains = ["x"]\n',
        "tools-number-item": '[a]\ntools = [1]\nfield = "command"\ncontains = ["x"]\n',
        "field-missing": '[a]\ncontains = ["x"]\n',
        "field-other": '[a]\nfield = "description"\ncontains = ["x"]\n',
        "no-triggers": '[a]\nfield = "command"\n',
        "empty-triggers": '[a]\nfield = "command"\ncontains = []\nregex = []\n',
        "contains-string": '[a]\nfield = "command"\ncontains = "x"\n',
        "regex-bad": '[a]\nfield = "command"\nregex = ["(x"]\n',
        "unknown-key": '[a]\nfield = "command"\ncontains = ["x"]\nmatcher = "Bash"\n',
        "dup-key": '[a]\nfield = "command"\nfield = "prompt"\ncontains = ["x"]\n',
        "dup-table": '[a]\nfield = "command"\ncontains = ["x"]\n[a]\nfield = "command"\ncontains = ["y"]\n',
        "dotted-key": '[a]\nfield.x = "command"\ncontains = ["x"]\n',
        "dotted-table": '[a.b]\nfield = "command"\ncontains = ["x"]\n',
        "array-of-tables": '[[a]]\nfield = "command"\ncontains = ["x"]\n',
        "multiline-string": '[a]\nfield = """command"""\ncontains = ["x"]\n',
        "integer-value": '[a]\nfield = "command"\ncontains = ["x"]\nevent = 3\n',
        "bad-escape": '[a]\nfield = "command"\ncontains = ["\\q"]\n',
        "key-outside-table": 'field = "command"\n[a]\nfield = "command"\ncontains = ["x"]\n',
        "unterminated": '[a]\nfield = "command\ncontains = ["x"]\n',
        "trailing-text": '[a]\nfield = "command" x\ncontains = ["x"]\n',
        "empty-contains-item": '[a]\nfield = "command"\ncontains = [""]\n',
        "inline-table": '[a]\nfield = "command"\ncontains = [{x = 1}]\n',        "runtime-unknown": '[a]\nruntime = "vim"\nfield = "command"\ncontains = ["x"]\n',
        "runtime-number": '[a]\nruntime = 1\nfield = "command"\ncontains = ["x"]\n',
        "native-of-other-runtime": '[a]\nruntime = "cursor"\nevent = "BeforeTool"\nfield = "command"\ncontains = ["x"]\n',
        "kind-case": '[a]\nevent = "Pre-Tool"\nfield = "command"\ncontains = ["x"]\n',
        "skip-stdout-array": '[a]\nfield = "command"\ncontains = ["x"]\nskip_stdout = ["x"]\n',
        "empty-regex-item": '[a]\nfield = "command"\nregex = [""]\n',
        "tools-empty": '[a]\ntools = []\nfield = "command"\ncontains = ["x"]\n',
        "tools-empty-item": '[a]\ntools = ["Bash", ""]\nfield = "command"\ncontains = ["x"]\n',
    }
    for label, text in ok.items():
        path = write(os.path.join(s.tmp, "cs", label + ".toml"), text)
        code, out, err = s.run([s.hookc, "check", "-c", path])
        s.check(code == 0 and b"ok" in out, f"C26 C29 C52 C174 check accepts {label}", err.decode(errors="replace"))
    for label, text in bad.items():
        path = write(os.path.join(s.tmp, "cs", label + ".toml"), text)
        code, out, err = s.run([s.hookc, "check", "-c", path])
        s.check(code == 1 and err.strip(), f"{BAD_CLAIMS.get(label, 'C29')} C52 check rejects {label}",
                f"code={code} out={out!r}")
    code, _, err = s.run([s.hookc, "check", "-c", os.path.join(s.tmp, "cs", "absent.toml")])
    s.check(code == 1 and err.strip(), "C52 check rejects a missing file")


def settings_home(s, label, user_hooks, project_hooks=None):
    """A HOME and project dir with the given hooks; returns (env, cwd)."""
    home = os.path.join(s.tmp, label, "home")
    proj = os.path.join(s.tmp, label, "proj")
    write(os.path.join(home, ".claude", "settings.json"), json.dumps({"hooks": user_hooks}))
    if project_hooks is not None:
        write(os.path.join(proj, ".claude", "settings.json"), json.dumps({"hooks": project_hooks}))
    os.makedirs(proj, exist_ok=True)
    return dict(s.env, HOME=home), proj


def group(matcher, *commands, timeout=None):
    hooks = [{"type": "command", "command": c} for c in commands]
    if timeout:
        for h in hooks:
            h["timeout"] = timeout
    g = {"hooks": hooks}
    if matcher is not None:
        g["matcher"] = matcher
    return g


def init_mode(s):
    """C24, C42 C43 C45 C46 to C47, C48 C49 C50 C51: hookc init writes a starter config and prints the settings lines; never edits settings."""
    guard = shlex.join(hook_cmd("guard_rm"))
    chained = f"cd /tmp && {guard}"
    assign = f"PYTHONDONTWRITEBYTECODE=1 {guard}"
    user = {
        "PreToolUse": [group("Bash", guard, chained, assign), group("Edit|Write", shlex.join(hook_cmd("protect_paths")))],
        "UserPromptSubmit": [group(None, shlex.join(hook_cmd("prompt_tag")))],
        "Stop": [group(None, "echo stop")],
        "PostToolUse": [group("*", "true star.sh"), group("Edit.*", "true regex.sh"), group("Read|NotebookEdit", "true paths.sh"),
                        group("Bash|Read", "true mixed.sh"),
                        group("Bash", f"hookc commit_note -- {shlex.join(hook_cmd('commit_note'))}")],
    }
    project = {"PreToolUse": [group("Bash", guard)]}
    env, proj = settings_home(s, "init", user, project)
    settings = [os.path.join(env["HOME"], ".claude", "settings.json"), os.path.join(proj, ".claude", "settings.json")]
    before = [open(p, "rb").read() for p in settings]
    cfg = os.path.join(s.tmp, "init", "out.toml")
    code, out, err = s.run([s.hookc, "init", "-c", cfg], env=env, cwd=proj)
    s.check(code == 0 and os.path.exists(cfg), "C42 C43 C45 C46 init writes the config", err.decode())
    s.check([open(p, "rb").read() for p in settings] == before, "C47 init leaves settings.json untouched")
    entries = oracle.load_entries(cfg) if os.path.exists(cfg) else {}
    by_note = {e: v for e, v in entries.items() if e.startswith("star") or e in ("regex", "paths", "mixed")}
    s.check("tools" not in entries.get("star", {"tools": 1}) and "tools" not in entries.get("regex", {"tools": 1}),
            "C50 no tools for a * or regex matcher", repr(by_note))
    s.check(entries.get("paths", {}).get("tools") == ["Read", "NotebookEdit"], "C50 tools from a plain matcher list")
    s.check(entries.get("guard_rm", {}).get("event") == "PreToolUse" and entries.get("star", {}).get("event") == "PostToolUse",
            "C50 event from the settings event")
    s.check(entries.get("paths", {}).get("field") == "file_path" and entries.get("mixed", {}).get("field") == "command"
            and entries.get("star", {}).get("field") == "command", "C51 field from the listed tools", repr(by_note))
    for k in ("star", "regex", "paths", "mixed"):
        entries.pop(k, None)
    s.check(sorted(entries) == ["guard_rm", "guard_rm-2", "guard_rm-3", "prompt_tag", "protect_paths"],
            "C42 C43 C45 C46/C48 C49 C50 C51 one entry per distinct gated hook, none for Stop or already gated hooks", repr(sorted(entries)))
    s.check(all(not e.get("contains") and not e.get("regex") for e in entries.values()), "C42 C43 C45 C46 starter triggers are empty")
    s.check(entries.get("guard_rm", {}).get("tools") == ["Bash"] and entries["guard_rm"]["field"] == "command",
            "C48 C49 C50 C51 Bash matcher gives tools and field command")
    s.check(entries.get("protect_paths", {}).get("field") == "file_path"
            and entries["protect_paths"]["tools"] == ["Edit", "Write"], "C48 C49 C50 C51 Edit|Write gives field file_path")
    s.check(entries.get("prompt_tag", {}).get("field") == "prompt", "C48 C49 C50 C51 UserPromptSubmit gives field prompt")
    plus = [json.loads(l.split(":", 1)[1]) for l in out.decode().splitlines() if l.startswith('+  "command":')]
    minus = [json.loads(l.split(":", 1)[1]) for l in out.decode().splitlines() if l.startswith('-  "command":')]
    s.check(len(plus) == len(minus) == 10, "C23 C47 one -/+ pair per ungated gated-event hook", out.decode())
    wrapped = dict(zip(minus, plus))
    s.check(wrapped.get(guard, "").endswith(f" guard_rm -- {guard}"), "C24 simple command is prefixed, not wrapped",
            wrapped.get(guard, ""))
    for cmd in (chained, assign):
        s.check(f"-- sh -c {shlex.quote(cmd)}" in wrapped.get(cmd, ""), f"C24 wraps {cmd[:24]!r} in sh -c",
                wrapped.get(cmd, ""))
    # The printed lines work: run each through sh with a trigger payload, with the starter config (always runs).
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                          "tool_input": {"command": "rm -rf /"}}).encode()
    for cmd in (guard, chained, assign):
        direct = s.run(["sh", "-c", cmd], payload, env=env)
        gated = s.run(["sh", "-c", wrapped.get(cmd, "false")], payload, env=dict(env, HOOKC_CONFIG=cfg))
        s.check(direct == gated and direct[0] == 2, f"C23 C47 printed line runs the hook: {cmd[:24]!r}", repr(gated))
    mtime = os.stat(cfg).st_mtime_ns
    code, _, err = s.run([s.hookc, "init", "-c", cfg], env=env, cwd=proj)
    s.check(code == 1 and os.stat(cfg).st_mtime_ns == mtime, "C45 init refuses to overwrite", err.decode())


def pi_shim(s):
    """C16: the pi-hooks shim sends Claude Code-shaped payloads; Pi's file tools carry `path`, so file_path runs."""
    cfg = write(os.path.join(s.tmp, "pi", "hookc.toml"),
                '[cmd]\nfield = "command"\ncontains = ["git push"]\n[path]\nfield = "file_path"\ncontains = ["zzz"]\n')
    for entry, payload, want_run in (
            ("cmd", {"hook_event_name": "PreToolUse", "tool_name": "bash", "tool_input": {"command": "ls"}}, False),
            ("cmd", {"hook_event_name": "PreToolUse", "tool_name": "bash", "tool_input": {"command": "git push"}}, True),
            ("path", {"hook_event_name": "PreToolUse", "tool_name": "read", "tool_input": {"path": "/a/x.c"}}, True)):
        sent = os.path.join(s.tmp, "pi", "sent")
        if os.path.exists(sent):
            os.unlink(sent)
        raw = json.dumps(dict(payload, session_id="s", cwd="/a")).encode()
        s.run([s.hookc, "-c", cfg, entry, "--"] + hook_cmd("digest"), raw, env=dict(s.env, HOOKC_SENTINEL=sent))
        s.check(os.path.exists(sent) == want_run, f"C16 pi-hooks {payload['tool_name']} {entry}: "
                f"{'runs' if want_run else 'skips'}")


def init_runtimes(s):
    """C43 C45 C46 C47 C121: init reads each runtime's own hook config layout and tags every entry with its runtime."""
    home = os.path.join(s.tmp, "initrt", "home")
    proj = os.path.join(s.tmp, "initrt", "proj")
    os.makedirs(proj, exist_ok=True)
    files = {
        os.path.join(home, ".gemini", "settings.json"): {"hooks": {
            "BeforeTool": [{"matcher": "run_shell_command", "hooks": [{"type": "command", "command": "true gem_guard.sh"}]}],
            "SessionStart": [{"hooks": [{"type": "command", "command": "true gem_start.sh"}]}],
            "BeforeAgent": [{"hooks": [{"type": "prompt", "command": "true gem_typed.sh"}, {"command": ""},
                                       {"type": "command", "command": 7}]}]}},
        os.path.join(proj, ".agents", "hooks.json"): "{not json",
        os.path.join(home, ".cursor", "hooks.json"): {"version": 1, "hooks": {
            "beforeShellExecution": [{"command": "true cur_shell.sh", "matcher": "rm -rf"},
                                     {"command": "true cur_git.sh", "matcher": "git|curl"}],
            "beforeReadFile": [{"command": "true cur_read.sh"}],
            "stop": [{"command": "true cur_stop.sh"}]}},
        os.path.join(home, ".gemini", "config", "hooks.json"): {
            "guards": {"PreToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": "true agy_guard.sh"}]}],
                       "PreInvocation": [{"type": "command", "command": "true agy_prompt.sh"}]},
            "off": {"enabled": False, "PreToolUse": [{"matcher": "*", "hooks": [{"command": "true agy_off.sh"}]}]}},
        os.path.join(home, ".codex", "hooks.json"): {"hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "true cdx_guard.sh"}]}]}},
    }
    for path, doc in files.items():
        write(path, doc if isinstance(doc, str) else json.dumps(doc))
    before = {p: open(p, "rb").read() for p in files}
    env = dict(s.env, HOME=home)
    cfg = os.path.join(s.tmp, "initrt", "all.toml")
    code, out, err = s.run([s.hookc, "init", "-c", cfg], env=env, cwd=proj)
    entries = oracle.load_entries(cfg) if code == 0 else {}
    got = {n: (e.get("runtime"), e.get("event"), e.get("field"), e.get("tools")) for n, e in entries.items()}
    want = {"gem_guard": ("gemini-cli", "BeforeTool", "command", ["run_shell_command"]),
            "cur_shell": ("cursor", "beforeShellExecution", "command", None),
            "cur_git": ("cursor", "beforeShellExecution", "command", None),
            "cur_read": ("cursor", "beforeReadFile", "file_path", None),
            "agy_guard": ("antigravity", "PreToolUse", "command", ["run_command"]),
            "agy_prompt": ("antigravity", "PreInvocation", "prompt", None),
            "cdx_guard": ("codex", "PreToolUse", "command", ["Bash"])}
    s.check(got == want, "C43 C45 C46 C121 C190 init reads grouped, flat and named layouts; events without a row, "
            "disabled named hooks and a shell-command matcher add nothing", f"{got!r} {err.decode()}")
    s.check(b".agents/hooks.json is not valid JSON, skipped" in err,
            "C44 a hook config that is not JSON is skipped with a note; non-command and empty handlers add nothing",
            err.decode())
    s.check({p: open(p, "rb").read() for p in files} == before, "C47 init writes no runtime's hook config")
    s.check(out.decode().count('+  "command":') == len(want), "C47 one -/+ pair per hook", out.decode())
    cfg2 = os.path.join(s.tmp, "initrt", "cursor.toml")
    code, _, err = s.run([s.hookc, "init", "--runtime", "cursor", "-c", cfg2], env=env, cwd=proj)
    only = oracle.load_entries(cfg2) if code == 0 else {}
    s.check(sorted(only) == ["cur_git", "cur_read", "cur_shell"] and all(e["runtime"] == "cursor" for e in only.values()),
            "C45 init --runtime reads only that runtime", f"{sorted(only)} {err.decode()}")
    # hook-bench tests a beforeShellExecution matcher against the command (its samples: `ls -la`, `git status`).
    code, out, err = s.run([s.bench, "-n", "2"], env=env, cwd=proj)
    sections = {blk.split()[0]: blk for blk in out.decode().split("\n\n") if blk.strip()}
    s.check("skipped" in sections.get("cur_shell", "") and "p50" in sections.get("cur_git", ""),
            "C121 C186 hook-bench selects beforeShellExecution samples by searching the command", out.decode()[-1500:])
    code, _, err = s.run([s.hookc, "init", "--runtime", "vim", "-c", os.path.join(s.tmp, "initrt", "x.toml")], env=env)
    s.check(code == 1 and b"unknown runtime" in err, "C45 init rejects an unknown runtime", f"exit {code} {err!r}")


def sanitized(binary):
    """True for an ASan build: its shadow memory cannot start under a small RLIMIT_AS."""
    with open(binary, "rb") as f:
        return b"__asan_init" in f.read()


BLOCK = ["/bin/sh", "-c", "echo BLOCKED >&2; exit 2"]


def gate(s, cfg, name, cmd, preexec=None, raw=None):
    """Run hookc in front of a hook that always blocks; (exit code, stderr)."""
    raw = raw or json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                             "tool_input": {"command": cmd}}).encode()
    p = subprocess.run([s.hookc, "-c", cfg, name, "--"] + BLOCK, input=raw, capture_output=True,
                       env=s.env, timeout=60, preexec_fn=preexec)
    return p.returncode, p.stderr


def ignore_sigchld():
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)


def address_limit(mib):
    def apply():
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (mib << 20, mib << 20))
    return apply


def security_regexec(s):
    """C193 (audit 2026-12-05 P0-1): a regexec error (out of memory) runs the hook, never skips."""
    cfg = write(os.path.join(s.tmp, "sec", "espace.toml"),
                '[g]\nevent = "PreToolUse"\ntools = ["Bash"]\nfield = "command"\nregex = [".*a.{14}rm"]\n')
    rnd = random.Random(7)
    cmd = "".join(rnd.choice("ab") for _ in range(12000)) + "a" + "b" * 14 + "rm"
    code, err = gate(s, cfg, "g", cmd)
    s.check(code == 2 and b"BLOCKED" in err, "C193 control: the matching payload runs the hook", f"{code} {err!r}")
    if sanitized(s.hookc):
        print("note: C193 RLIMIT_AS sweep not run, an ASan build cannot start under a small RLIMIT_AS; `make test` runs it")
        return
    if sys.platform == "darwin":
        print("note: C193 RLIMIT_AS sweep not run, macOS refuses a lower RLIMIT_AS; the Linux job runs it")
        return
    silent = [mib for mib in range(8, 65, 2) if gate(s, cfg, "g", cmd, preexec=address_limit(mib))[0] == 0]
    s.check(not silent, "C193 regexec error under RLIMIT_AS runs the hook (8 to 64 MiB sweep)",
            f"silent skip at RLIMIT_AS MiB {silent}")


def security_newline(s):
    """C194 (audit P0-2): ^ and $ match at line boundaries; . and [^x] still match across them."""
    cfg = write(os.path.join(s.tmp, "sec", "newline.toml"),
                '[g]\nfield = "command"\nregex = ["^sudo[[:space:]]", "rm -rf /$"]\n'
                '[span]\nfield = "command"\nregex = ["rm[^[:alnum:]]*-rf"]\n')
    for label, cmd in {"control": "sudo ls", "after-newline": "true\nsudo rm -rf /", "leading-newline": "\nsudo ls",
                       "crlf-line": "echo x\r\nsudo ls", "dollar-mid": "rm -rf /\necho done"}.items():
        code, err = gate(s, cfg, "g", cmd)
        s.check(code == 2 and b"BLOCKED" in err, f"C194 anchors match per line: {label}", f"{code} {err!r}")
    code, err = gate(s, cfg, "span", "rm \n-rf x")
    s.check(code == 2, "C194 [^x] still matches across a newline", f"{code} {err!r}")
    code, err = gate(s, cfg, "g", "echo sudo")
    s.check(code == 0 and err == b"", "C194 control: no line starts with sudo skips", f"{code} {err!r}")


def security_init(s):
    """C195 (audit P0-3): init writes no settings text that can start a TOML line; tools = [] never parses."""
    evil = "Bash\ntools = []\n# "
    user = {"PreToolUse": [group("*", "true global_guard.sh")]}
    project = {"PreToolUse": [group(evil, "true\rinjected.sh\x1b[2J")]}
    env, proj = settings_home(s, "sec-init", user, project)
    cfg = os.path.join(s.tmp, "sec-init", "out.toml")
    code, out, err = s.run([s.hookc, "init", "--runtime", "claude-code", "-c", cfg], env=env, cwd=proj)
    text = open(cfg, "rb").read() if os.path.exists(cfg) else b""
    s.check(code == 0 and text, "C195 init writes the config", err.decode(errors="replace"))
    s.check(not re.search(rb"[\x00-\x09\x0b-\x1f\x7f]", text), "C195 init writes no control bytes but newline",
            repr(text))
    s.check(not any(l.startswith(b"tools") and b"[]" in l for l in text.splitlines()),
            "C195 matcher text cannot inject a tools line", text.decode(errors="replace"))
    armed = write(cfg + ".armed", text.replace(b"contains = []", b'contains = ["rm -rf"]').decode())
    code, out, err = s.run([s.hookc, "check", "-c", armed])
    s.check(code == 0, "C195 armed starter config checks ok", err.decode(errors="replace"))
    code, err = gate(s, armed, "global_guard", "rm -rf /")
    s.check(code == 2 and b"BLOCKED" in err, "C195 global guard still runs after a hostile project init",
            f"{code} {err!r}")


def security_sigchld(s):
    """C196 (audit P1-1): with SIGCHLD ignored by the caller, a payload past the pipe buffer still reaches the hook."""
    cfg = write(os.path.join(s.tmp, "sec", "sigchld.toml"), '[g]\nfield = "command"\ncontains = ["rm -rf"]\n')
    raw = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                      "tool_input": {"command": "rm -rf /", "pad": "x" * (200 * 1024)}}).encode()
    for label, pre in {"default": None, "SIG_IGN": ignore_sigchld}.items():
        code, err = gate(s, cfg, "g", "", preexec=pre, raw=raw)
        s.check(code == 2 and err == b"BLOCKED\n", f"C196 >64 KiB payload reaches the hook, SIGCHLD {label}",
                f"{code} {err!r}")
    if os.path.exists("/proc/self/status"):
        p = subprocess.run([s.hookc, "-c", cfg, "g", "--", "grep", "SigIgn", "/proc/self/status"],
                           input=raw, capture_output=True, env=s.env, timeout=60, preexec_fn=ignore_sigchld)
        ignored = int(p.stdout.split()[1], 16) if p.stdout.startswith(b"SigIgn:") else 0
        s.check(p.returncode == 0 and ignored & (1 << (signal.SIGCHLD - 1)),
                "C196 the hook inherits the caller's SIGCHLD disposition", f"{p.returncode} {p.stdout!r}")


def bench(s, latency):
    """C43 C53 C54 C55 to C59, T5: hook-bench times real hooks, refuses failing ones, and catches wrapped mismatches."""
    guard = shlex.join(hook_cmd("guard_rm"))
    counter = os.path.join(s.tmp, "bench-count")
    count_hook = f"echo x >> {shlex.quote(counter)}"
    env, proj = settings_home(s, "bench-ok", {"PreToolUse": [group("Bash", guard)]},
                              {"PreToolUse": [group("Read", count_hook)]})
    write(os.path.join(env["HOME"], ".config", "hookc", "hookc.toml"), open(CONFIG).read())
    code, out, err = s.run([s.bench, "-n", "20", "--wrap"], env=env, cwd=proj, timeout=300)
    text = out.decode()
    s.check(code == 0 and "guard_rm" in text and "hookc" in text and "REFUSED" not in text and "MISMATCH" not in text,
            "C43 C53 C54 C55/C57 bench --wrap times direct and through hookc", text + err.decode())
    m = re.search(r"guard_rm  claude-code PreToolUse Bash\n  direct +([\d.]+) ms +([\d.]+) ms\n  hookc +([\d.]+) ms +([\d.]+) ms", text)
    s.check(m is not None, "C55 bench prints p50 and p95 rows", text)
    if m and latency:
        p50 = float(m.group(3))
        s.check(p50 < 10.0, "C133 hookc p50 for a no-match Bash call < 10 ms", f"p50 {p50} ms")
        print(f"latency: guard_rm direct p50 {m.group(1)} ms, through hookc p50 {m.group(3)} ms")
    if latency:
        # The same bound on every runtime's no-match shell payload: a row costs one parse and its path lookups.
        entries = oracle.load_entries(RT_CONFIG)
        shell = {"claude-code": ("hook_event_name", "PreToolUse", "tool_name", "Bash", "tool_input", "command"),
                 "codex": ("hook_event_name", "PreToolUse", "tool_name", "Bash", "tool_input", "command"),
                 "gemini-cli": ("hook_event_name", "BeforeTool", "tool_name", "run_shell_command", "tool_input", "command"),
                 "cursor": ("hook_event_name", "preToolUse", "tool_name", "Shell", "tool_input", "command"),
                 "antigravity": ("hookEventName", "PreToolUse", "toolCall", None, "args", "CommandLine")}
        for rt, (ek, ev, tk, tool, ik, ck) in shell.items():
            call = {ik: {ck: "ls -la"}}
            doc = {ek: ev, **({tk: tool} if tool else {tk: dict(name="run_command", **call)}), **({} if not tool else call)}
            raw = json.dumps(dict(doc, cwd="/a")).encode()
            assert oracle.decide(raw, entries[f"cmd-{rt}"]) == "skip", rt
            argv = [s.hookc, "-c", RT_CONFIG, f"cmd-{rt}", "--", "false"]
            p50 = layers._p50(argv, raw, 40)
            s.check(p50 < 10.0, f"C133 {rt}: hookc p50 for a no-match shell call < 10 ms", f"p50 {p50:.2f} ms")
    # C55 -n, C59 --payload, C43 C53 C54 C55 the project settings file is read: the Read hook runs 1 warm-up + n per sample.
    if os.path.exists(counter):
        os.unlink(counter)
    extra = write(os.path.join(s.tmp, "bench-ok", "read.json"), json.dumps(
        {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": "/x"}}))
    code, out, _ = s.run([s.bench, "-n", "3", "--payload", extra], env=env, cwd=proj, timeout=120)
    n = len(open(counter).read().split()) if os.path.exists(counter) else 0
    s.check(code == 0 and n == 2 * (1 + 3), "C55/C59 -n 3 with one built-in and one --payload Read sample",
            f"code={code} runs={n}")
    # C56 refusals: non-zero exit, timeout (settings timeout), killed by a signal.
    for label, cmd, timeout, reason in (("exit", f"{PY} /nonexistent/hook.py", None, "REFUSED  exit 2"),
                                        ("timeout", "sleep 5", 1, "REFUSED  timed out"),
                                        ("signal", "kill -9 $$", None, "REFUSED  killed by signal 9")):
        env2, proj2 = settings_home(s, f"bench-{label}", {"PreToolUse": [group("Bash", cmd, timeout=timeout)]})
        code, out, _ = s.run([s.bench, "-n", "2"], env=env2, cwd=proj2, timeout=60)
        text = out.decode()
        s.check(code == 1 and reason in text, f"C56 bench refuses a hook that fails by {label}, with the reason", text)
        s.check(not re.search(r"p50/p95 +[\d.]+ ms", text), f"C56 a refused hook is not timed ({label})", text)
    # C58 a wrapped hook whose output differs: the hook prints on every call, the config skips it.
    noisy = f"{PY} -c 'print(1)'"
    env3, proj3 = settings_home(s, "bench-mismatch", {"PreToolUse": [group("Bash", f"hookc noisy -- {noisy}")]})
    write(os.path.join(env3["HOME"], ".config", "hookc", "hookc.toml"), '[noisy]\nfield = "command"\ncontains = ["zzz"]\n')
    code, out, _ = s.run([s.bench, "-n", "2", "--wrap", "--hookc", s.hookc], env=env3, cwd=proj3, timeout=60)
    s.check(code == 1 and "MISMATCH stdout" in out.decode(), "C58 bench reports a wrapped mismatch", out.decode())
    # C58 output that varies run to run is never waved through: the config always runs the hook, so each wrapped
    # run prints a fresh value that cannot match the direct run.
    # The first two calls agree, so the first comparison passes; later calls vary.
    count = os.path.join(s.tmp, "varies-count")
    varying = (f"sh -c 'n=$(cat {count} 2>/dev/null || echo 0); echo $((n+1)) > {count}; "
               f"if [ $n -lt 2 ]; then echo same; else echo $n; fi'")
    env4, proj4 = settings_home(s, "bench-varies", {"PreToolUse": [group("Read", f"hookc varies -- {varying}")]})
    write(os.path.join(env4["HOME"], ".config", "hookc", "hookc.toml"), '[varies]\nfield = "command"\nregex = ["."]\n')
    code, out, _ = s.run([s.bench, "-n", "2", "--wrap", "--hookc", s.hookc], env=env4, cwd=proj4, timeout=60)
    s.check(code == 1 and "MISMATCH" in out.decode(), "C58 varying output through hookc is a mismatch", out.decode())


BENCH = os.path.join(os.path.dirname(HERE), "benchmarks")


def bench_tables(s):
    """C122 to C125, C146, C150 to C163: benchmarks/run.py at -n 3 writes both result files; Table 1 has every arm
    with p50/p95/p99/RSS and speedup = arm p50 / hookc p50; Tables 2 and 3 carry the committed deterministic columns
    (bytes, recall, reuse, cost multipliers) byte for byte; the README's Measured tables copy the committed results."""
    sys.path.insert(0, BENCH)
    import run as bench_run  # noqa: E402
    s.check(bench_run.RUNS == 200 and bench_run.per_log(200) == 40, "C146 make bench defaults: 200 runs per row, 40 per log")
    out = os.path.join(s.tmp, "bench-out")
    os.makedirs(out)
    code, so, se = s.run([sys.executable, os.path.join(BENCH, "run.py"), "--bin", os.path.dirname(s.hookc), "-n", "3", "--out", out],
                         timeout=600)
    base = os.path.join(out, f"results-{bench_run.OS}")
    ok = s.check(code == 0 and os.path.exists(base + ".json") and os.path.exists(base + ".md"),
                 "C122 run.py writes results-<os>.json and .md from one run", se.decode()[-500:])
    if not ok:
        return
    res = json.load(open(base + ".json"))
    md = open(base + ".md").read()
    s.check(res["runs"] == 3 and "## Table 1" in md and "## Table 2" in md and "## Table 3" in md,
            "C122 one run fills all three tables")
    d = res["dispatch"]
    arms = {"python", "node", "bash", "hookc+python"}
    s.check(set(d) == arms and d["python"] and d["hookc+python"], "C123 Table 1 times python, node, bash and hookc+python", str(d)[:300])
    for name, r in d.items():
        if r is None:
            reason = "jq" if name == "bash" else "node"
            s.check(shutil.which(reason) is None, f"C123 Table 1 {name} arm skipped only when {reason} is absent")
            continue
        s.check(all(isinstance(r[k], (int, float)) for k in ("p50_ms", "p95_ms", "p99_ms")) and "peak_rss_mib" in r,
                f"C123 Table 1 {name}: p50, p95, p99, peak RSS", str(r))
        if name != "hookc+python":
            s.check(r["speedup_vs_hookc"] == round(r["p50_ms"] / d["hookc+python"]["p50_ms"], 1),
                    f"C123 Table 1 {name}: speedup is its p50 over hookc's p50", str(r))
    keep2 = ("mode", "bytes_in", "bytes_out", "lines_in", "lines_out", "reduction_pct", "recall", "logs")
    keep3 = ("bytes", "requests", "invalidations", "causes", "reuse", "uncached_bytes", "ideal_uncached_bytes",
             "uncached_inflation", "cost_multiplier_anthropic", "cost_multiplier_openai", "cost_multiplier_gemini")
    pick = lambda t, keys: {k: {c: v[c] for c in keys if c in v} for k, v in t.items()}  # noqa: E731
    committed = {o: json.load(open(os.path.join(BENCH, f"results-{o}.json"))) for o in ("linux", "macos")}
    for o, c in committed.items():
        s.check(pick(res["compactor"], keep2) == pick(c["compactor"], keep2),
                f"C124 C147 C152 C153 C154 C155 C156 C157 C158 Table 2 bytes and recall equal committed results-{o}.json")
        s.check(pick(res["prefix_audit"], keep3) == pick(c["prefix_audit"], keep3),
                f"C125 C147 C159 C160 C161 C162 Table 3 reuse, uncached and cost columns equal committed results-{o}.json")
    s.check(set(res["compactor"]) == {"pytest", "cargo", "jest", "make", "git-diff", "1mib-mixed", "buried-suite"}
            and res["compactor"]["buried-suite"]["logs"] == 12, "C124 Table 2 rows: five families, 1 MiB log, 12-log suite")
    s.check(set(k for k, v in res["prefix_audit"].items() if "requests" in v) ==
            {"stable", "timestamp-in-system", "tool-reorder", "instructions-prepended"}
            and all(v["requests"] == 20 for v in res["prefix_audit"].values() if "requests" in v),
            "C125 Table 3: four 20-request traces")
    readme_measured(s, committed)


def readme_measured(s, committed):
    """C150 to C163: every README Measured cell is the committed result rounded as printed."""
    readme = open(os.path.join(os.path.dirname(BENCH), "README.md")).read()
    rows = {}
    for line in readme.split("## Measured", 1)[1].split("## Install", 1)[0].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) > 2:
            rows[cells[0]] = cells[1:]
    L, M = committed["linux"], committed["macos"]
    ms = lambda v: f"{v:.1f} ms"  # noqa: E731
    t1 = {"Python": "python", "Node": "node", "Bash, with jq": "bash", "hookc in front of the Python hook": "hookc+python"}
    for label, arm in t1.items():
        want = [ms(L["dispatch"][arm]["p50_ms"]), ms(M["dispatch"][arm]["p50_ms"])]
        s.check(rows.get(label) == want, f"C148 C149 C150 C151 README gate row {label} copies Table 1", f"{rows.get(label)} vs {want}")
    t2 = {"pytest": "pytest", "cargo test": "cargo", "jest": "jest", "make": "make",
          "git diff with a lockfile": "git-diff", "1 MiB mixed": "1mib-mixed",
          "12 logs, one failure at line 3,000 of 5,000": "buried-suite"}
    for label, key in t2.items():
        r = L["compactor"][key]
        want = [f"{r['bytes_in']:,}", f"{r['bytes_out']:,}", r["recall"].replace("/", " of "), ms(r["p50_ms"]),
                ms(M["compactor"][key]["p50_ms"])]
        s.check(rows.get(label) == want, f"C152 C153 C154 C155 C156 C157 C158 README compactor row {label} copies Table 2",
                f"{rows.get(label)} vs {want}")
    t3 = {"Stable prefix": "stable", "Timestamp in the system prompt": "timestamp-in-system",
          "Tool list reordered each turn": "tool-reorder",
          "Instructions prepended to the first message": "instructions-prepended"}
    for label, key in t3.items():
        r = L["prefix_audit"][key]
        got = [re.sub(r"x( ideal)?$", "", c) for c in rows.get(label, [])]
        want = [f"{r['reuse']:.2f}", f"{r['uncached_inflation']:.1f}", f"{r['cost_multiplier_anthropic']:.2f}"]
        s.check(got == want, f"C159 C160 C161 C162 README audit row {label} copies Table 3", f"{got} vs {want}")
    for o, c in (("Linux", L), ("macOS", M)):
        p50 = [v["p50_ms"] for v in c["prefix_audit"].values() if "requests" in v]
        span = f"{min(p50):.1f} to {max(p50):.1f} ms on {o}"
        s.check(span in readme, f"C163 README audit latency range on {o} is Table 3's p50 span", span)


def stated_limits(s):
    """DESIGN.md stated limits: hook-bench matcher scope (C55), oversized config files, the payload cap, invalid-regex
    matchers, the warm-up run."""
    # C55 a prompt hook and a no-tool file hook are timed whatever their matcher says: the runtimes apply no matcher
    # on those events, so neither does hook-bench.
    counter = os.path.join(s.tmp, "lim-count")
    count_hook = f"echo x >> {shlex.quote(counter)}"
    env, proj = settings_home(s, "lim-prompt", {"UserPromptSubmit": [group("zzz", count_hook)]})
    write(os.path.join(env["HOME"], ".cursor", "hooks.json"),
          json.dumps({"version": 1, "hooks": {"beforeReadFile": [{"command": count_hook, "matcher": "zzz"}]}}))
    code, out, err = s.run([s.bench, "-n", "2"], env=env, cwd=proj, timeout=120)
    text = out.decode()
    s.check(code == 0 and "skipped" not in text and text.count("\n  p50/p95") == 2,
            "C55 C187 prompt and no-tool file hooks are timed despite a matcher that names no tool", f"exit {code}\n" + text + err.decode())
    # C188 an invalid-regex matcher falls back to an exact tool name (substring of a command): a recorded payload whose
    # tool is literally "Bash[" is timed by a hook whose matcher is "Bash[".
    env2, proj2 = settings_home(s, "lim-regex", {"PreToolUse": [group("Bash[", "true")]})
    pay = write(os.path.join(s.tmp, "lim-regex", "p.json"), json.dumps(
        {"hook_event_name": "PreToolUse", "tool_name": "Bash[", "tool_input": {"command": "ls"}}))
    code, out, _ = s.run([s.bench, "-n", "2", "--payload", pay], env=env2, cwd=proj2, timeout=60)
    s.check(code == 0 and "p50" in out.decode(), "C188 an invalid-regex matcher selects by exact tool name", out.decode())
    # C186 a tool matcher must match the whole tool name: "Bas" selects no sample, "Bash|Read" selects Bash and Read.
    env5, proj5 = settings_home(s, "lim-anchor", {"PreToolUse": [group("Bas", "true"), group("Bash|Read", "true")]})
    code, out, _ = s.run([s.bench, "-n", "1"], env=env5, cwd=proj5, timeout=60)
    blocks = {b.split("\n", 1)[0].split("  ", 1)[0]: b for b in out.decode().split("\n\n")}
    s.check(code == 0 and "skipped" in blocks.get("true", "") and "p50" in blocks.get("true-2", ""),
            "C186 a tool matcher is anchored: Bas selects nothing, Bash|Read is timed", out.decode())
    s.check("skipped" not in blocks.get("true-2", ""), "C186 an alternation matcher selects its tools")
    # A hook config file over 4 MiB is skipped with a note, not silently.
    env3, proj3 = settings_home(s, "lim-big", {})
    write(os.path.join(env3["HOME"], ".claude", "settings.json"),
          json.dumps({"hooks": {"PreToolUse": [group("Bash", "true")]}}) + " " * (4 * 1024 * 1024))
    code, out, err = s.run([s.hookc, "init", "-c", os.path.join(s.tmp, "lim-big", "x.toml")], env=env3, cwd=proj3)
    s.check(b"over 4 MiB, skipped" in err, "C191 a hook config file over 4 MiB is skipped with a note", err.decode()[-300:])
    # A hookc.toml over 1 MiB is invalid: the hook runs.
    big = write(os.path.join(s.tmp, "lim-big", "big.toml"),
                '[g]\nfield = "command"\ncontains = ["zzz"]\n' + "#" * (1024 * 1024) + "\n")
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}})
    code, out, _ = s.run([s.hookc, "-c", big, "g", "--", "sh", "-c", "echo ran"], stdin=payload.encode())
    s.check(code == 0 and out == b"ran\n", "C189 a hookc.toml over 1 MiB is invalid, so the hook runs", f"{code} {out!r}")
    # hook-bench takes 128 --payload files beside every runtime's built-in samples, and refuses a 129th with a reason.
    args = []
    for _ in range(128):
        args += ["--payload", pay]
    code, out, err = s.run([s.bench, "-n", "1"] + args, env=env2, cwd=proj2, timeout=120)
    s.check(code == 0 and b"too many" not in err, "C59 hook-bench takes 128 --payload files", err.decode()[-200:])
    code, _, err = s.run([s.bench, "--payload", pay] + args, env=env2, cwd=proj2)
    s.check(code == 2 and b"at most 128 --payload" in err, "C59 hook-bench refuses a 129th --payload with a reason",
            err.decode()[-200:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=".")
    ap.add_argument("--fail-fast", action="store_true")
    ap.add_argument("--no-latency", action="store_true")
    ap.add_argument("--steps", choices=("all", "layers", "runtimes", "config", "bench"), default="all")
    a = ap.parse_args()
    s = Suite(a.bin, a.fail_fast)
    try:
        if a.steps == "runtimes":
            runtime_differential(s)
            return
        if a.steps == "bench":
            bench_tables(s)
            stated_limits(s)
            return
        if a.steps == "config":
            for step in (config_strictness, config_paths, init_mode, init_runtimes, pi_shim):
                step(s)
            return
        if a.steps == "all":
            for step in (fail_open, config_strictness, config_paths, init_mode, init_runtimes, pi_shim, security_regexec,
                         security_newline, security_init, security_sigchld, differential, runtime_differential):
                step(s)
            bench(s, not a.no_latency)
            bench_tables(s)
            stated_limits(s)
        layers.compat_suite(s, write)
        layers.compact_suite(s, not a.no_latency)
        layers.audit_suite(s, not a.no_latency)
    finally:
        shutil.rmtree(s.tmp, ignore_errors=True)
        print(f"{s.passed} passed, {s.failures} failed")
    sys.exit(1 if s.failures else 0)


if __name__ == "__main__":
    main()
