#!/usr/bin/env python3
"""Writes the golden runtime fixture (JSONL: name, runtime, base64 stdin bytes) to stdout. Deterministic.

Every payload is in one runtime's documented shape (docs/RUNTIMES.md): its base fields, event names, tool names and
argument keys, serialized the way that runtime writes stdin where the source says (compact JSON for Gemini CLI and
Codex). Values are illustrative; keys and nesting follow the contracts."""
import base64
import json

out = []
COMPACT = {"gemini-cli", "codex"}


def add(name, rt, doc_or_raw):
    if isinstance(doc_or_raw, (bytes, str)):
        raw = doc_or_raw.encode() if isinstance(doc_or_raw, str) else doc_or_raw
    elif rt in COMPACT:
        raw = json.dumps(doc_or_raw, separators=(",", ":"), ensure_ascii=False).encode()
    else:
        raw = json.dumps(doc_or_raw).encode()
    out.append({"name": f"{rt}-{name}", "runtime": rt, "b64": base64.b64encode(raw).decode()})


def base(rt, event):
    if rt == "claude-code":
        return {"session_id": "4b9e2f7a", "transcript_path": "/home/dev/.claude/projects/app/4b9e2f7a.jsonl",
                "cwd": "/home/dev/app", "permission_mode": "default", "hook_event_name": event}
    if rt == "codex":
        return {"session_id": "thr_123", "turn_id": "turn_1", "transcript_path": None, "cwd": "/home/dev/app",
                "hook_event_name": event, "model": "MODEL_SLUG", "permission_mode": "default"}
    if rt == "gemini-cli":
        return {"session_id": "s1", "transcript_path": "", "cwd": "/home/dev/app", "hook_event_name": event,
                "timestamp": "2026-12-04T21:00:00.000Z"}
    if rt == "cursor":
        return {"conversation_id": "c1", "generation_id": "g1", "model": "default", "hook_event_name": event,
                "cursor_version": "3.1.0", "workspace_roots": ["/home/dev/app"], "transcript_path": None}
    return {"conversationId": "ec33ebf9", "workspacePaths": ["/home/dev/app"],
            "transcriptPath": "/home/dev/app/.gemini/antigravity-cli/transcript.jsonl",
            "artifactDirectoryPath": "/home/dev/app/.gemini/antigravity-cli/artifacts", "modelName": "auto",
            "lastUserInput": "fix the failing test", "hookEventName": event, "cwd": "/home/dev/app"}


PRE = {"claude-code": "PreToolUse", "codex": "PreToolUse", "gemini-cli": "BeforeTool", "cursor": "preToolUse",
       "antigravity": "PreToolUse"}
POST = {"claude-code": "PostToolUse", "codex": "PostToolUse", "gemini-cli": "AfterTool", "cursor": "postToolUse",
        "antigravity": "PostToolUse"}
PROMPT = {"claude-code": "UserPromptSubmit", "codex": "UserPromptSubmit", "gemini-cli": "BeforeAgent",
          "cursor": "beforeSubmitPrompt", "antigravity": "PreInvocation"}
SHELL = {"claude-code": "Bash", "codex": "Bash", "gemini-cli": "run_shell_command", "cursor": "Shell",
         "antigravity": "run_command"}


def tool_call(rt, event, tool, args, post=False):
    d = base(rt, event)
    if rt == "antigravity":
        d.update(toolCall={"id": "toolu_01", "name": tool, "args": args}, stepIdx=19)
        if post:
            d["error"] = "exit status 1"
        return d
    d.update(tool_name=tool, tool_input=args)
    if rt in ("claude-code", "codex", "cursor"):
        d["tool_use_id"] = "call_abc"
    if post:
        d.update({"claude-code": {"tool_response": {"stdout": "ok\n", "stderr": "", "interrupted": False}},
                  "codex": {"tool_response": "ok"},
                  "gemini-cli": {"tool_response": {"llmContent": "ok", "returnDisplay": ""}},
                  "cursor": {"tool_output": "{\"exitCode\":0,\"stdout\":\"ok\"}", "duration": 12}}[rt])
    return d


def shell(rt, cmd, post=False):
    if rt == "antigravity":
        args = {"CommandLine": cmd}
    elif rt == "cursor":
        args = {"command": cmd, "working_directory": "/home/dev/app"}
    elif rt == "claude-code":
        args = {"command": cmd, "description": "run a command"}
    else:
        args = {"command": cmd}
    return tool_call(rt, (POST if post else PRE)[rt], SHELL[rt], args, post)


BENIGN = ["ls -la", "git status", "npm test", "cargo build --release", "python3 -m pytest -q", "grep -rn TODO src",
          "echo 'rm is dangerous'", "man rm", "git log --oneline -20", "farm -rf", "rm-tool --dry-run", "echo café"]
TRIGGER = ["rm -rf build", "rm -f stale.lock", "git push --force", "git push origin main", "sudo rm -rf /var/tmp/x",
           "echo done; rm -fr tmp", "rm\t-rf out", "rm\n-rf build"]
PATHS = ["/home/dev/app/src/main.c", "/home/dev/app/.env", "/home/dev/app/config/.env.production",
         "/home/dev/app/secrets/api_key.txt", "/home/dev/app/docs/env.md", "/home/dev/app/not.env",
         "/home/dev/app/secretsx/y", "/home/dev/app/README.md"]
PROMPTS = ["what does this function return", "deploy the staging build", "is production healthy?", "Deploy now",
           "summarize the diff", "", "部署 production", "line1\nline2"]
FILE_CALLS = {  # (tool, args builder) per runtime, from the documented tool names and keys
    "claude-code": [("Edit", lambda p: {"file_path": p, "old_string": "a", "new_string": "b"}),
                    ("Write", lambda p: {"file_path": p, "content": "x = 1\n"}), ("Read", lambda p: {"file_path": p})],
    "gemini-cli": [("replace", lambda p: {"file_path": p, "old_string": "a", "new_string": "b"}),
                   ("write_file", lambda p: {"file_path": p, "content": "x = 1\n"}),
                   ("read_file", lambda p: {"file_path": p})],
    "antigravity": [("view_file", lambda p: {"AbsolutePath": p, "StartLine": 1}),
                    ("write_to_file", lambda p: {"TargetFile": p, "CodeContent": "x = 1\n", "Overwrite": True})],
    "codex": [("apply_patch", lambda p: {"command": f"*** Begin Patch\n*** Update File: {p}\n@@\n-a\n+b\n*** End Patch"})],
}

for rt in PRE:
    for i, c in enumerate(BENIGN):
        add(f"shell-benign-{i}", rt, shell(rt, c))
    for i, c in enumerate(TRIGGER):
        add(f"shell-trigger-{i}", rt, shell(rt, c))
    for i, c in enumerate(["git status", "rm -rf build", "git push"]):
        add(f"shell-post-{i}", rt, shell(rt, c, post=True))
    for i, p in enumerate(PROMPTS):
        d = base(rt, PROMPT[rt])
        if rt == "antigravity":
            d.update(lastUserInput=p, invocationNum=3, initialNumSteps=10)
        else:
            d["prompt"] = p
            if rt == "cursor":
                d["attachments"] = []
        add(f"prompt-{i}", rt, d)
    for i, p in enumerate(PATHS):
        if rt == "cursor":
            d = base(rt, "beforeReadFile")
            d.update(file_path=p, content="x", attachments=[])
            add(f"path-read-{i}", rt, d)
            d = base(rt, "afterFileEdit")
            d.update(file_path=p, edits=[{"old_string": "a", "new_string": "b"}])
            add(f"path-edit-{i}", rt, d)
            continue
        tool, args = FILE_CALLS[rt][i % len(FILE_CALLS[rt])]
        add(f"path-{i}", rt, tool_call(rt, PRE[rt], tool, args(p)))
    # A tool the cmd entries do not list, carrying a trigger in the command key.
    other = {"claude-code": "Glob", "codex": "apply_patch", "gemini-cli": "glob", "cursor": "Grep",
             "antigravity": "grep_search"}[rt]
    key = "CommandLine" if rt == "antigravity" else "command"
    add("other-tool", rt, tool_call(rt, PRE[rt], other, {key: "rm -rf build"}))
    # Structure the gate must not trust.
    ev_key = "hookEventName" if rt == "antigravity" else "hook_event_name"
    d = shell(rt, "ls")
    add("unknown-event", rt, dict(d, **{ev_key: "Stop"}))
    add("event-lowercase", rt, dict(d, **{ev_key: PRE[rt].lower()}))
    add("event-number", rt, dict(d, **{ev_key: 7}))
    both = dict(d)
    both["hookEventName" if ev_key == "hook_event_name" else "hook_event_name"] = PRE[rt]
    add("both-event-members", rt, both)
    if rt == "antigravity":
        add("tool-name-number", rt, dict(d, toolCall={"name": 5, "args": {"CommandLine": "ls"}}))
        add("args-string", rt, dict(d, toolCall={"name": "run_command", "args": "ls"}))
        add("command-missing", rt, dict(d, toolCall={"name": "run_command", "args": {"Cwd": "/"}}))
        add("command-number", rt, dict(d, toolCall={"name": "run_command", "args": {"CommandLine": 3}}))
        add("command-nul", rt, dict(d, toolCall={"name": "run_command", "args": {"CommandLine": "ls\u0000rm -rf /"}}))
        add("toolcall-array", rt, dict(d, toolCall=["run_command"]))
        add("dup-arg", rt, json.dumps(d).replace('"CommandLine": "ls"', '"CommandLine": "ls", "CommandLine": "rm -rf /"'))
        # The row reads TargetFile, then AbsolutePath; a trigger on either one runs the hook.
        v = tool_call(rt, PRE[rt], "view_file", {"AbsolutePath": "/a/src/x.c", "TargetFile": "/a/.env"})
        add("two-paths-first-hits", rt, v)
        v = tool_call(rt, PRE[rt], "view_file", {"AbsolutePath": "/a/.env", "TargetFile": "/a/src/x.c"})
        add("two-paths-second-hits", rt, v)
        v = tool_call(rt, PRE[rt], "view_file", {"AbsolutePath": "/a/src/x.c", "TargetFile": 4})
        add("two-paths-one-doubt", rt, v)
        v = tool_call(rt, PRE[rt], "view_file", {"StartLine": 1})
        add("no-path", rt, v)
        continue
    if rt == "cursor":
        d2 = base(rt, "beforeShellExecution")
        for i, c in enumerate(BENIGN[:6] + TRIGGER[:4]):
            add(f"before-shell-{i}", rt, dict(d2, command=c, cwd="/home/dev/app", sandbox=False))
        add("before-shell-missing", rt, dict(d2, cwd="/home/dev/app"))
        add("before-shell-number", rt, dict(d2, command=1))
        add("mcp-string-input", rt, dict(base(rt, "beforeMCPExecution"), tool_name="t", tool_input="{\"a\":1}",
                                         mcp_server_name="srv"))
    add("tool-name-number", rt, dict(d, tool_name=5))
    add("tool-name-missing", rt, {k: v for k, v in d.items() if k != "tool_name"})
    add("args-string", rt, dict(d, tool_input="ls"))
    add("command-missing", rt, dict(d, tool_input={"timeout": 1}))
    add("command-number", rt, dict(d, tool_input={"command": 3}))
    add("command-nul", rt, dict(d, tool_input={"command": "ls\u0000rm -rf /"}))
    raw = json.dumps(d, separators=(",", ":")) if rt in COMPACT else json.dumps(d)
    sep = '"command":"ls"' if rt in COMPACT else '"command": "ls"'
    add("dup-arg", rt, raw.replace(sep, sep + "," + sep.replace("ls", "rm -rf /"), 1))

for line in out:
    print(json.dumps(line))
