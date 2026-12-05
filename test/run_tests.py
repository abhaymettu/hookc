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
import re
import shlex
import shutil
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
        self.env.pop("CLAUDE_CONFIG_DIR", None)
        os.makedirs(self.env["HOME"])

    def check(self, ok, label, detail=""):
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


# Corpus name prefixes -> the decision-order claim they exercise.
CATEGORY_CLAIMS = {
    "C9": "field paths: command, file_path and prompt payloads",
    "C16": "invalid UTF-8 runs the hook",
    "C17": "non-RFC-8259 JSON runs the hook",
    "C18": "a non-object top level runs the hook",
    "C19": "nesting past 64 runs the hook, 64 is decided normally",
    "C20": "lone surrogates run the hook, pairs decode",
    "C21": "a repeated key on the read path runs the hook",
    "C24": "tool_name checks against tools",
    "C25": "a missing, non-string or NUL-holding field runs the hook",
    "C26": "triggers match the decoded field",
}
PREFIXES = {
    "C9": ("bash-", "path-", "prompt-", "post-"),
    "C16": ("bytes-",),
    "C17": ("struct-nan", "struct-infinity", "struct-trailing-comma", "struct-single-quotes", "struct-comment",
            "struct-leading-zero", "struct-plus-number", "struct-dot-number", "struct-bad-escape", "struct-short-u",
            "struct-raw-", "struct-truncated", "struct-trailing-garbage", "struct-two-objects", "struct-empty",
            "struct-whitespace-only", "struct-true-typo", "fuzz-"),
    "C18": ("struct-top-",),
    "C19": ("depth-",),
    "C20": ("struct-lone-", "struct-reversed-pair", "escaped-emoji"),
    "C21": ("struct-dup-",),
    "C24": ("struct-tool-name-", "path-"),
    "C25": ("struct-tool-input-", "struct-command-", "struct-prompt-", "struct-path-", "escaped-nul"),
    "C26": ("escaped-", "bash-trigger-"),
}


def claims_for(name, want):
    return [c for c, prefixes in PREFIXES.items() if name.startswith(prefixes)]


def differential(s):
    """T1 (C1, C45) and T3 (C47): every payload x every reference hook, direct vs through hookc, and the sentinel
    against the oracle's run/skip prediction (C14 to C26)."""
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
                s.check(gated == (0, b"", b""), f"C27 skip writes nothing: {name} x {hook}", repr(gated))
            s.check(direct == gated, f"C1/C45 differential {name} x {hook}",
                    f"direct={direct[0]} {direct[1][:80]!r} {direct[2][-120:]!r}\n     hookc={gated[0]} "
                    f"{gated[1][:80]!r} {gated[2][-120:]!r}")
            s.check(reached == (want == "run"), f"C47 sentinel {name} x {hook}",
                    f"oracle says {want}, real hook {'ran' if reached else 'did not run'}")
    for claim, label in CATEGORY_CLAIMS.items():
        total, good = agree.get(claim, [0, 0])
        s.check(total > 0 and good == total, f"{claim} {label}", f"{good}/{total} pairs agree")
    s.check(len(corpus) >= 200, "C45 corpus size", f"{len(corpus)} payloads")
    s.check(runs >= 60, "C47 run floor", f"{runs} run pairs")
    skips = len(jobs) - runs
    s.check(skips >= 200, "C47 skip floor (the fast path is exercised)", f"{skips} skip pairs")
    print(f"differential: {len(corpus)} payloads x {len(REFERENCE)} hooks = {len(jobs)} pairs, "
          f"{runs} run, {skips} skip")


RT_CONFIG = os.path.join(HERE, "runtimes.toml")


def load_runtime_fixture():
    with open(os.path.join(HERE, "runtimes.jsonl")) as f:
        return [(d["name"], d["runtime"], base64.b64decode(d["b64"])) for d in map(json.loads, f)]


def runtime_differential(s):
    """T15 (C101 to C104) and T16 (C105): every runtime's golden payloads x every runtime's reference hooks, direct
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
                claim = "C101 C102" if own else "C105"
                s.check(direct == gated, f"{claim} runtime differential ({tag}) {name} x {entry}",
                        f"direct={direct!r:.200}\n     hookc={gated!r:.200}")
                s.check(reached == (want == "run"), f"C103 runtime sentinel ({tag}) {name} x {entry}",
                        f"oracle says {want}, real hook {'ran' if reached else 'did not run'}")
    for rt in sorted({r for _, r, _ in fixture}):
        skips = sum(1 for n, r, raw in fixture if r == rt for e in entries
                    if e.endswith(rt) and oracle.decide(raw, entries[e]) == "skip")
        s.check(skips >= 20, f"C104 {rt}: the fast path is exercised", f"{skips} skip pairs")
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
    """T2 (C46, C2, C15 to C23, C30): every doubt runs the real hook with byte-identical stdin."""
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
            s.check(ran and out == digest_line(raw) and code == 0 and err == b"", f"C46 fail-open {label}",
                    f"ran={ran} code={code} out={out[:90]!r} err={err[:200]!r}")
        else:
            s.check(not ran and (code, out, err) == (0, b"", b""), f"C46 control {label}",
                    f"ran={ran} code={code} out={out[:90]!r} err={err[:200]!r}")

    probe("control-valid-no-match", cfg, benign.encode(), expect_run=False)
    for label, raw in payloads.items():
        probe(label, cfg, raw)
    for label, path in corrupt.items():
        probe(label, path, benign.encode())
    # C15: the 4 MiB boundary. Exactly 4 MiB is decided normally (skip); one byte more runs.
    head = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "p": ""})
    exact = (head[:-2] + "z" * (4 * 1024 * 1024 - len(head)) + '"}').encode()
    s.check(len(exact) == 4 * 1024 * 1024, "C15 boundary payload size")
    probe("at-4MiB", cfg, exact, expect_run=False)
    probe("over-4MiB-by-1", cfg, exact[:-2] + b'z"}')
    # C30 exit code and stderr pass through; argv after -- reaches execvp unchanged (C28).
    code, out, err = s.run([s.hookc, "-c", corrupt["missing-config"], "x", "--", "sh", "-c", "echo out; echo err >&2; exit 3"],
                           b"{}")
    s.check((code, out, err) == (3, b"out\n", b"err\n"), "C30 exit and stderr passthrough", f"{code} {out!r} {err!r}")
    code, out, _ = s.run([s.hookc, "-c", corrupt["missing-config"], "x", "--", "printf", "%s|", "a", "b c", "-c", "--"])
    s.check(out == b"a|b c|-c|--|", "C28 argv passthrough", repr(out))
    # C2: arguments hookc cannot read still run the hook after --.
    for label, argv in {"no-name": [s.hookc, "--"], "dangling-c": [s.hookc, "-c", "--"],
                        "extra-word": [s.hookc, "-c", cfg, "digest", "extra", "--"]}.items():
        sent = os.path.join(s.tmp, "fo", f"sent-args-{label}")
        code, out, _ = s.run(argv + hook_cmd("digest"), benign.encode(), env=dict(s.env, HOOKC_SENTINEL=sent))
        s.check(os.path.exists(sent) and out == digest_line(benign.encode()), f"C2 malformed args {label}")
    # C29 usage; C31 exec failure.
    code, out, err = s.run([s.hookc, "name"])
    s.check(code == 1 and b"usage" in err and out == b"", "C29 no -- exits 1 with usage", f"{code} {err!r}")
    code, out, err = s.run([s.hookc, "name", "--"])
    s.check(code == 1 and b"usage" in err, "C29 nothing after -- exits 1 with usage")
    code, out, err = s.run([s.hookc, "-c", cfg, "digest", "--", "/nonexistent/hook-binary"], b"{}")
    s.check(code == 127 and b"hookc:" in err, "C31 exec failure exits 127", f"{code} {err!r}")


def config_paths(s):
    """C4 precedence (-c, then $HOOKC_CONFIG, then ~/.claude/hookc.toml) and C5 exact entry names."""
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
    s.check(not ran([], {}), "C4 ~/.claude/hookc.toml is the default")
    s.check(ran([], {"HOOKC_CONFIG": run_cfg}), "C4 $HOOKC_CONFIG beats ~/.claude/hookc.toml")
    s.check(not ran(["-c", skip_cfg], {"HOOKC_CONFIG": run_cfg}), "C4 -c beats $HOOKC_CONFIG")
    s.check(ran(["-c", skip_cfg], {}, name="E"), "C5 entry names match exactly (case)")
    s.check(ran(["-c", skip_cfg], {}, name="e2"), "C5 entry names match exactly (prefix)")
    os.unlink(home_cfg)
    s.check(ran([], {}), "C22 no config anywhere runs the hook")


BAD_CLAIMS = {"event-other": "C6", "event-number": "C6", "tools-string": "C7", "tools-number-item": "C7",
              "field-missing": "C8 C10", "field-other": "C8", "no-triggers": "C10 C11", "empty-triggers": "C11",
              "contains-string": "C10", "regex-bad": "C13", "empty-contains-item": "C10"}


def config_strictness(s):
    """C6 to C13, C36: `hookc check` accepts the subset and rejects everything else."""
    ok = {
        "minimal": '[a]\nfield = "command"\ncontains = ["x"]\n',
        "all-keys": '[a]\nevent = "PreToolUse"\ntools = ["Bash", "Edit"]\nfield = "file_path"\ncontains = ["x"]\nregex = ["^y$"]\n',
        "quoted-name": '["my hook"]\nfield = "prompt"\nregex = [\'a|b\']\n',
        "literal-and-escapes": "[a]\nfield = 'command'\ncontains = [\"tab\\there\", 'C:\\path', \"\\u00e9\", \"\\U0001F680\"]\n",
        "multiline-array": '[a]\nfield = "command"\ncontains = [\n  "x",  # one\n  "y",\n]\n',
        "comments-blank": '# top\n\n[a]  # entry\nfield = "command"   # f\ncontains = ["x"]\n\n',
        "event-user-prompt": '[a]\nevent = "UserPromptSubmit"\nfield = "prompt"\ncontains = ["x"]\n',
        "empty-file": "",
        "crlf": '[a]\r\nfield = "command"\r\ncontains = ["x"]\r\n',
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
        "inline-table": '[a]\nfield = "command"\ncontains = [{x = 1}]\n',
    }
    for label, text in ok.items():
        path = write(os.path.join(s.tmp, "cs", label + ".toml"), text)
        code, out, err = s.run([s.hookc, "check", "-c", path])
        s.check(code == 0 and b"ok" in out, f"C6 C7 C12 C36 check accepts {label}", err.decode(errors="replace"))
    for label, text in bad.items():
        path = write(os.path.join(s.tmp, "cs", label + ".toml"), text)
        code, out, err = s.run([s.hookc, "check", "-c", path])
        s.check(code == 1 and err.strip(), f"{BAD_CLAIMS.get(label, 'C13')} C36 check rejects {label}",
                f"code={code} out={out!r}")
    code, _, err = s.run([s.hookc, "check", "-c", os.path.join(s.tmp, "cs", "absent.toml")])
    s.check(code == 1 and err.strip(), "C36 check rejects a missing file")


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
    """C3, C32 to C35, C37: hookc init writes a starter config and prints the settings lines; never edits settings."""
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
    s.check(code == 0 and os.path.exists(cfg), "C32 init writes the config", err.decode())
    s.check([open(p, "rb").read() for p in settings] == before, "C35 init leaves settings.json untouched")
    entries = oracle.load_entries(cfg) if os.path.exists(cfg) else {}
    by_note = {e: v for e, v in entries.items() if e.startswith("star") or e in ("regex", "paths", "mixed")}
    s.check("tools" not in entries.get("star", {"tools": 1}) and "tools" not in entries.get("regex", {"tools": 1}),
            "C52 no tools for a * or regex matcher", repr(by_note))
    s.check(entries.get("paths", {}).get("tools") == ["Read", "NotebookEdit"], "C52 tools from a plain matcher list")
    s.check(entries.get("guard_rm", {}).get("event") == "PreToolUse" and entries.get("star", {}).get("event") == "PostToolUse",
            "C52 event from the settings event")
    s.check(entries.get("paths", {}).get("field") == "file_path" and entries.get("mixed", {}).get("field") == "command"
            and entries.get("star", {}).get("field") == "command", "C53 field from the listed tools", repr(by_note))
    for k in ("star", "regex", "paths", "mixed"):
        entries.pop(k, None)
    s.check(sorted(entries) == ["guard_rm", "guard_rm-2", "guard_rm-3", "prompt_tag", "protect_paths"],
            "C32/C37 one entry per distinct gated hook, none for Stop or already gated hooks", repr(sorted(entries)))
    s.check(all(not e.get("contains") and not e.get("regex") for e in entries.values()), "C32 starter triggers are empty")
    s.check(entries.get("guard_rm", {}).get("tools") == ["Bash"] and entries["guard_rm"]["field"] == "command",
            "C37 Bash matcher gives tools and field command")
    s.check(entries.get("protect_paths", {}).get("field") == "file_path"
            and entries["protect_paths"]["tools"] == ["Edit", "Write"], "C37 Edit|Write gives field file_path")
    s.check(entries.get("prompt_tag", {}).get("field") == "prompt", "C37 UserPromptSubmit gives field prompt")
    plus = [json.loads(l.split(":", 1)[1]) for l in out.decode().splitlines() if l.startswith('+  "command":')]
    minus = [json.loads(l.split(":", 1)[1]) for l in out.decode().splitlines() if l.startswith('-  "command":')]
    s.check(len(plus) == len(minus) == 10, "C34 one -/+ pair per ungated gated-event hook", out.decode())
    wrapped = dict(zip(minus, plus))
    s.check(wrapped.get(guard, "").endswith(f" guard_rm -- {guard}"), "C3 simple command is prefixed, not wrapped",
            wrapped.get(guard, ""))
    for cmd in (chained, assign):
        s.check(f"-- sh -c {shlex.quote(cmd)}" in wrapped.get(cmd, ""), f"C3 wraps {cmd[:24]!r} in sh -c",
                wrapped.get(cmd, ""))
    # The printed lines work: run each through sh with a trigger payload, with the starter config (always runs).
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                          "tool_input": {"command": "rm -rf /"}}).encode()
    for cmd in (guard, chained, assign):
        direct = s.run(["sh", "-c", cmd], payload, env=env)
        gated = s.run(["sh", "-c", wrapped.get(cmd, "false")], payload, env=dict(env, HOOKC_CONFIG=cfg))
        s.check(direct == gated and direct[0] == 2, f"C34 printed line runs the hook: {cmd[:24]!r}", repr(gated))
    mtime = os.stat(cfg).st_mtime_ns
    code, _, err = s.run([s.hookc, "init", "-c", cfg], env=env, cwd=proj)
    s.check(code == 1 and os.stat(cfg).st_mtime_ns == mtime, "C33 init refuses to overwrite", err.decode())


def bench(s, latency):
    """C38 to C44, C49: hook-bench times real hooks, refuses failing ones, and catches wrapped mismatches."""
    guard = shlex.join(hook_cmd("guard_rm"))
    counter = os.path.join(s.tmp, "bench-count")
    count_hook = f"echo x >> {shlex.quote(counter)}"
    env, proj = settings_home(s, "bench-ok", {"PreToolUse": [group("Bash", guard)]},
                              {"PreToolUse": [group("Read", count_hook)]})
    write(os.path.join(env["HOME"], ".claude", "hookc.toml"), open(CONFIG).read())
    code, out, err = s.run([s.bench, "-n", "20", "--wrap"], env=env, cwd=proj, timeout=300)
    text = out.decode()
    s.check(code == 0 and "guard_rm" in text and "hookc" in text and "REFUSED" not in text and "MISMATCH" not in text,
            "C38/C42 bench --wrap times direct and through hookc", text + err.decode())
    m = re.search(r"guard_rm  claude-code PreToolUse Bash\n  direct +([\d.]+) ms +([\d.]+) ms\n  hookc +([\d.]+) ms +([\d.]+) ms", text)
    s.check(m is not None, "bench prints p50 and p95 rows", text)
    if m and latency:
        p50 = float(m.group(3))
        s.check(p50 < 10.0, "C49 hookc p50 for a no-match Bash call < 10 ms", f"p50 {p50} ms")
        print(f"latency: guard_rm direct p50 {m.group(1)} ms, through hookc p50 {m.group(3)} ms")
    # C39 -n, C44 --payload, C38 the project settings file is read: the Read hook runs 1 warm-up + n per sample.
    if os.path.exists(counter):
        os.unlink(counter)
    extra = write(os.path.join(s.tmp, "bench-ok", "read.json"), json.dumps(
        {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": "/x"}}))
    code, out, _ = s.run([s.bench, "-n", "3", "--payload", extra], env=env, cwd=proj, timeout=120)
    n = len(open(counter).read().split()) if os.path.exists(counter) else 0
    s.check(code == 0 and n == 2 * (1 + 3), "C39/C44 -n 3 with one built-in and one --payload Read sample",
            f"code={code} runs={n}")
    # C41 refusals: non-zero exit, timeout (settings timeout), killed by a signal.
    for label, cmd, timeout, reason in (("exit", f"{PY} /nonexistent/hook.py", None, "REFUSED  exit 2"),
                                        ("timeout", "sleep 5", 1, "REFUSED  timed out"),
                                        ("signal", "kill -9 $$", None, "REFUSED  killed by signal 9")):
        env2, proj2 = settings_home(s, f"bench-{label}", {"PreToolUse": [group("Bash", cmd, timeout=timeout)]})
        code, out, _ = s.run([s.bench, "-n", "2"], env=env2, cwd=proj2, timeout=60)
        text = out.decode()
        s.check(code == 1 and reason in text, f"C41 bench refuses a hook that fails by {label}, with the reason", text)
        s.check(not re.search(r"p50/p95 +[\d.]+ ms", text), f"C41 a refused hook is not timed ({label})", text)
    # C43 a wrapped hook whose output differs: the hook prints on every call, the config skips it.
    noisy = f"{PY} -c 'print(1)'"
    env3, proj3 = settings_home(s, "bench-mismatch", {"PreToolUse": [group("Bash", f"hookc noisy -- {noisy}")]})
    write(os.path.join(env3["HOME"], ".claude", "hookc.toml"), '[noisy]\nfield = "command"\ncontains = ["zzz"]\n')
    code, out, _ = s.run([s.bench, "-n", "2", "--wrap", "--hookc", s.hookc], env=env3, cwd=proj3, timeout=60)
    s.check(code == 1 and "MISMATCH stdout" in out.decode(), "C43 bench reports a wrapped mismatch", out.decode())
    # C43 output that varies run to run is never waved through: the config always runs the hook, so each wrapped
    # run prints a fresh value that cannot match the direct run.
    # The first two calls agree, so the first comparison passes; later calls vary.
    count = os.path.join(s.tmp, "varies-count")
    varying = (f"sh -c 'n=$(cat {count} 2>/dev/null || echo 0); echo $((n+1)) > {count}; "
               f"if [ $n -lt 2 ]; then echo same; else echo $n; fi'")
    env4, proj4 = settings_home(s, "bench-varies", {"PreToolUse": [group("Read", f"hookc varies -- {varying}")]})
    write(os.path.join(env4["HOME"], ".claude", "hookc.toml"), '[varies]\nfield = "command"\nregex = ["."]\n')
    code, out, _ = s.run([s.bench, "-n", "2", "--wrap", "--hookc", s.hookc], env=env4, cwd=proj4, timeout=60)
    s.check(code == 1 and "MISMATCH" in out.decode(), "C43 varying output through hookc is a mismatch", out.decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=".")
    ap.add_argument("--fail-fast", action="store_true")
    ap.add_argument("--no-latency", action="store_true")
    ap.add_argument("--steps", choices=("all", "layers", "runtimes"), default="all")
    a = ap.parse_args()
    s = Suite(a.bin, a.fail_fast)
    try:
        if a.steps == "runtimes":
            runtime_differential(s)
            return
        if a.steps == "all":
            for step in (fail_open, config_strictness, config_paths, init_mode, differential, runtime_differential):
                step(s)
            bench(s, not a.no_latency)
        layers.compat_suite(s, write)
        layers.compact_suite(s, not a.no_latency)
        layers.audit_suite(s, not a.no_latency)
    finally:
        shutil.rmtree(s.tmp, ignore_errors=True)
        print(f"{s.passed} passed, {s.failures} failed")
    sys.exit(1 if s.failures else 0)


if __name__ == "__main__":
    main()
