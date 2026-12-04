#!/usr/bin/env python3
"""Writes the synthetic hook payload corpus (JSONL: name, base64 stdin bytes) to stdout. Deterministic."""
import base64
import json
import random

SESSION = "4b9e2f7a-1c3d-4e5f-8a6b-0c1d2e3f4a5b"
BASE = {
    "session_id": SESSION,
    "transcript_path": f"/home/dev/.claude/projects/-home-dev-app/{SESSION}.jsonl",
    "cwd": "/home/dev/app",
    "permission_mode": "default",
}
out = []


def add(name, raw):
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    out.append({"name": name, "b64": base64.b64encode(raw).decode()})


def payload(event, extra, **dump):
    d = dict(BASE, hook_event_name=event)
    d.update(extra)
    return json.dumps(d, **dump)


def bash(cmd, event="PreToolUse", **dump):
    extra = {"tool_name": "Bash", "tool_input": {"command": cmd, "description": "run a command"}}
    if event == "PostToolUse":
        extra["tool_response"] = {"stdout": "ok\n", "stderr": "", "interrupted": False}
    return payload(event, extra, **dump)


BENIGN = [
    "ls -la", "git status", "git diff --stat", "npm test", "npm run build", "pnpm install", "cargo build --release",
    "cargo test", "make", "make -j8 test", "python3 -m pytest -q", "pytest tests/test_api.py -k login", "go test ./...",
    "grep -rn TODO src", "rg -n 'fn main' src", "cat README.md", "head -50 src/main.c", "wc -l src/*.c",
    "git log --oneline -20", "git add -A", "git checkout -b feature/login", "git fetch origin", "git pull --rebase",
    "docker compose up -d", "docker ps", "kubectl get pods", "terraform plan", "terraform fmt", "echo hello",
    "mkdir -p build", "cp config.example.toml config.toml", "mv old.txt new.txt", "touch notes.md", "chmod +x run.sh",
    "find . -name '*.py' -newer setup.py", "du -sh node_modules", "curl -s https://example.com/health",
    "jq '.items | length' data.json", "sed -n 1,20p src/app.ts", "awk '{print $1}' access.log", "tar czf out.tgz dist",
    "npx tsc --noEmit", "eslint src --fix", "ruff check .", "black --check .", "mypy src", "uv run pytest",
    "brew list", "apt list --installed", "node scripts/seed.js", "./gradlew test", "swift build", "zig build test",
    "printf 'a\\tb\\n'", "env | sort", "date -u", "uname -a", "whoami", "pwd", "history | tail", "format_disk_report",
    "git branch -d merged-branch", "git remote -v", "ls ./scripts", "echo 'rm is dangerous'", "man rm",
    "alarm-check --quiet", "firmware --list", "npm run lint -- --max-warnings 0", "git commit-tree HEAD^{tree}",
]
TRIGGER = [
    "rm -rf build", "rm -f stale.lock", "rm -r node_modules", "rm -rfv /tmp/cache", "sudo rm -rf /var/tmp/x",
    "cd build && rm -rf *", "git push --force", "git push -f origin main", "git push origin main",
    "git push --force-with-lease", "git push", "find . -name '*.o' -exec rm -f {} +", "rm  -rf  dist",
    "rm\t-rf out", "echo done; rm -fr tmp", "git push origin feature --force", "rm -i notes.txt",
    "rm -- -weird-name", "xargs rm -f < files.txt", "git push --tags", "rm -Rf old", "farm -rf",
    "rm-tool --dry-run", "rm\n-rf build",
]
for i, c in enumerate(BENIGN):
    add(f"bash-benign-{i}", bash(c))
for i, c in enumerate(TRIGGER):
    add(f"bash-trigger-{i}", bash(c))

# Escapes hookc must decode before matching, and Unicode a byte scanner gets wrong.
ESCAPED = {
    "u-escape-rm": '"\\u0072m -rf /tmp/x"',
    "u-escape-dash": '"rm \\u002drf build"',
    "u-escape-push": '"git\\u0020push --force"',
    "slash-escape": '"ls \\/tmp\\/logs"',
    "quote-escape": '"echo \\"rm -rf\\" is a phrase"',
    "newline-escape": '"ls\\nrm -rf build"',
    "tab-escape": '"rm\\t-rf build"',
    "nbsp-rm": '"rm\\u00a0-rf build"',
    "em-space-rm": '"rm\\u2003-rf build"',
    "nbsp-raw": json.dumps("rm -rf build", ensure_ascii=False),
    "emoji-pair": '"echo \\ud83d\\ude80 launched"',
    "emoji-raw": json.dumps("echo \U0001F680 launched", ensure_ascii=False),
    "cjk": json.dumps("echo 部署完成", ensure_ascii=False),
    "backslash-run": '"echo \\\\\\\\server\\\\share"',
    "nul-in-command": '"ls\\u0000rm -rf build"',
    "nul-benign": '"ls\\u0000"',
    "unicode-dash": '"rm \\u2013rf build"',
    "fullwidth-r": '"\\uff52m -rf build"',
}
for name, lit in ESCAPED.items():
    raw = bash("@@").replace('"@@"', lit)
    add(f"escaped-{name}", raw)

PATHS = [
    ("Edit", "/home/dev/app/src/main.c"), ("Edit", "/home/dev/app/.env"), ("Write", "/home/dev/app/.env.local"),
    ("Write", "/home/dev/app/config/.env.production"), ("Edit", "/home/dev/app/secrets/api_key.txt"),
    ("Write", "secrets/token"), ("Edit", "/home/dev/app/docs/env.md"), ("Edit", "/home/dev/app/.envrc"),
    ("MultiEdit", "/home/dev/app/.env"), ("MultiEdit", "/home/dev/app/src/lib.rs"), ("Read", "/home/dev/app/.env"),
    ("Read", "/home/dev/app/secrets/x"), ("Write", "/home/dev/app/README.md"), ("Edit", ".env"),
    ("Edit", "/home/dev/app/not.env"), ("Write", "/home/dev/app/a/secrets/b/c.txt"), ("Edit", "/home/dev/app/secretsx/y"),
    ("Write", "/home/dev/app/src/.environment.ts"), ("Edit", "/home/dev/app/tests/fixtures/.env.test"),
    ("Edit", "/home/dev/app/package.json"), ("Write", "/home/dev/app/dist/bundle.js"), ("Glob", "**/*.env"),
    ("NotebookEdit", "/home/dev/app/analysis.ipynb"), ("Edit", "/home/dev/app/.env/"), ("Write", "/.env"),
]
for i, (tool, path) in enumerate(PATHS):
    ti = {"file_path": path}
    if tool in ("Edit", "MultiEdit"):
        ti.update(old_string="a", new_string="b")
    if tool == "Write":
        ti["content"] = "x = 1\n"
    if tool == "Glob":
        ti = {"pattern": path}
    add(f"path-{i}", payload("PreToolUse", {"tool_name": tool, "tool_input": ti}))

PROMPTS = [
    "what does this function return", "fix the failing test in test_api.py", "deploy the staging build",
    "is production healthy?", "Deploy now", "redeploy the worker", "summarize the diff", "PRODUCTION outage notes",
    "write a haiku about deployment", "explain the retry logic", "how do I deploy?", "ship it to production today",
    "refactor auth.ts", "deployment checklist please", "we are not in production yet", "", "  ", "部署 production",
    "clean up the logs", "add a CHANGELOG entry", "re-deploy", "the word is deploy", "productionize this",
    "test deploy", "nothing to see", "Production", "deploy\nnow", "line1\nline2",
]
for i, p in enumerate(PROMPTS):
    add(f"prompt-{i}", payload("UserPromptSubmit", {"prompt": p}))

POST = [
    "git commit -m 'fix login'", "git commit --amend --no-edit", "git status", "npm test", "git commit",
    "git log", "echo git commit", "git commit-tree x", "git  commit -m x", "make install", "git add . && git commit -m wip",
    "ls", "GIT_EDITOR=true git commit", "git commits", "cargo build",
]
for i, c in enumerate(POST):
    add(f"post-{i}", bash(c, event="PostToolUse"))

# Shape variants: same meaning, different bytes.
add("shape-pretty-benign", bash("ls -la", indent=2))
add("shape-pretty-trigger", bash("rm -rf build", indent=4))
add("shape-compact", bash("git push --force", separators=(",", ":")))
add("shape-sorted", bash("rm -rf x", sort_keys=True))
add("shape-ascii-off", bash("echo café", ensure_ascii=False))
add("shape-extra-fields", payload("PreToolUse", {"tool_name": "Bash", "tool_input": {
    "command": "ls", "timeout": 120000, "run_in_background": False, "nested": {"a": [1, 2, {"b": None}]}}}))
add("shape-first-key-tool-input", '{"tool_input":{"command":"rm -rf b"},"tool_name":"Bash","hook_event_name":"PreToolUse"}')
add("shape-ws-everywhere", ' \n\t{ "hook_event_name" : "PreToolUse" ,\r\n "tool_name":"Bash", "tool_input" : { "command" : "ls" } } \n')
add("shape-numbers", payload("PreToolUse", {"tool_name": "Bash", "n": [0, -1, 1.5e10, -0.0, 12345678901234567890],
                                            "tool_input": {"command": "ls"}}))

# Structure hookc must not trust.
S = {
    "dup-command-last-trigger": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"ls","command":"rm -rf /"}}',
    "dup-command-first-trigger": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"rm -rf /","command":"ls"}}',
    "dup-event": '{"hook_event_name":"Stop","hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"rm -rf /"}}',
    "dup-tool-name": '{"hook_event_name":"PreToolUse","tool_name":"Read","tool_name":"Bash","tool_input":{"command":"rm -rf /"}}',
    "dup-tool-input": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"ls"},"tool_input":{"command":"rm -rf /"}}',
    "dup-off-path-input": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"ls","timeout":1,"timeout":2}}',
    "dup-off-path": '{"hook_event_name":"PreToolUse","tool_name":"Bash","x":1,"x":2,"tool_input":{"command":"ls"}}',
    "event-stop": payload("Stop", {"stop_hook_active": False}),
    "event-notification": payload("Notification", {"message": "rm -rf"}),
    "event-session-start": payload("SessionStart", {"source": "startup"}),
    "event-future": payload("FutureEvent", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
    "event-lowercase": payload("pretooluse", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
    "event-nul-suffix": '{"hook_event_name":"PreToolUse\\u0000x","tool_name":"Bash","tool_input":{"command":"ls"}}',
    "event-number": '{"hook_event_name":7,"tool_name":"Bash","tool_input":{"command":"ls"}}',
    "event-missing": '{"tool_name":"Bash","tool_input":{"command":"ls"}}',
    "tool-name-number": '{"hook_event_name":"PreToolUse","tool_name":5,"tool_input":{"command":"ls"}}',
    "tool-name-missing": '{"hook_event_name":"PreToolUse","tool_input":{"command":"ls"}}',
    "tool-name-nul": '{"hook_event_name":"PreToolUse","tool_name":"Bash\\u0000","tool_input":{"command":"ls"}}',
    "tool-input-string": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":"ls"}',
    "tool-input-array": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":["ls"]}',
    "tool-input-missing": '{"hook_event_name":"PreToolUse","tool_name":"Bash"}',
    "command-number": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":42}}',
    "command-null": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":null}}',
    "command-array": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":["rm","-rf"]}}',
    "command-missing": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"description":"x"}}',
    "prompt-number": '{"hook_event_name":"UserPromptSubmit","prompt":1}',
    "prompt-missing": '{"hook_event_name":"UserPromptSubmit"}',
    "path-number": '{"hook_event_name":"PreToolUse","tool_name":"Edit","tool_input":{"file_path":3}}',
    "lone-high-surrogate": bash("ls").replace('"run a command"', '"\\ud800"'),
    "lone-low-surrogate": bash("ls").replace('"run a command"', '"\\udc00x"'),
    "reversed-pair": bash("ls").replace('"run a command"', '"\\udc00\\ud800"'),
    "nan": bash("ls").replace('"run a command"', "NaN"),
    "infinity": bash("ls").replace('"run a command"', "-Infinity"),
    "trailing-comma": '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"ls"},}',
    "single-quotes": "{'hook_event_name':'PreToolUse','tool_name':'Bash','tool_input':{'command':'ls'}}",
    "comment": '{"hook_event_name":"PreToolUse",/* c */"tool_name":"Bash","tool_input":{"command":"ls"}}',
    "leading-zero": bash("ls").replace('"run a command"', "01"),
    "plus-number": bash("ls").replace('"run a command"', "+1"),
    "dot-number": bash("ls").replace('"run a command"', "1."),
    "bad-escape": bash("ls").replace('"run a command"', '"\\x41"'),
    "short-u-escape": bash("ls").replace('"run a command"', '"\\u12"'),
    "raw-tab-in-string": bash("ls").replace('"run a command"', '"a\tb"'),
    "raw-newline-in-string": bash("ls").replace('"run a command"', '"a\nb"'),
    "truncated": bash("ls")[:-7],
    "trailing-garbage": bash("ls") + "x",
    "two-objects": bash("ls") + bash("ls"),
    "empty": "",
    "whitespace-only": " \n",
    "top-array": "[" + bash("ls") + "]",
    "top-string": '"PreToolUse"',
    "top-number": "17",
    "top-null": "null",
    "true-typo": bash("ls").replace('"run a command"', "tru"),
}
for name, raw in S.items():
    add(f"struct-{name}", raw)

base = bash("ls -la").encode()
add("bytes-bom", b"\xef\xbb\xbf" + base)
add("bytes-invalid-utf8", base.replace(b"run a command", b"run \xff command"))
add("bytes-overlong-slash", base.replace(b"run a command", b"run \xc0\xaf command"))
add("bytes-encoded-surrogate", base.replace(b"run a command", b"\xed\xa0\x80"))
add("bytes-truncated-utf8", base.replace(b"run a command", b"run \xe2\x82"))
add("bytes-latin1-in-command", bash("ls").encode().replace(b'"ls"', b'"caf\xe9"'))


def nest(depth, inner):
    return "[" * (depth - 1) + inner + "]" * (depth - 1)


ok_nest = '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"ls"},"deep":%s}'
add("depth-64", ok_nest % nest(62, "0"))   # object (1) + 62 arrays: deepest container at depth 63... plus value
add("depth-65", ok_nest % nest(64, "0"))
add("depth-66", ok_nest % nest(65, "0"))

# Byte-level fuzz of real-shaped payloads, seeded.
rng = random.Random(20261204)
seeds = [bash("ls -la").encode(), bash("rm -rf build").encode(), payload("UserPromptSubmit", {"prompt": "deploy"}).encode(),
         payload("PreToolUse", {"tool_name": "Edit", "tool_input": {"file_path": "/a/.env"}}).encode()]
for i in range(40):
    b = bytearray(rng.choice(seeds))
    for _ in range(rng.randint(1, 3)):
        op, pos = rng.randint(0, 2), rng.randrange(len(b))
        if op == 0:
            b[pos] = rng.randrange(256)
        elif op == 1:
            del b[pos]
        else:
            b.insert(pos, rng.choice(b'{}[]",:\\ u0aZ\x00\xff'))
    add(f"fuzz-{i}", bytes(b))

for line in out:
    print(json.dumps(line))
