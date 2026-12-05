#!/usr/bin/env python3
"""Reference hooks written against each runtime's own payload shape (docs/RUNTIMES.md), independent of hookc's rows.

  rt_hook.py ROLE RUNTIME     ROLE: cmd (blocks rm -r/-f and git push), path (blocks .env and /secrets/ paths),
                              prompt (adds context to deploy prompts)

On every call it does not act on, it prints the runtime's usual ignore reply (Antigravity and Cursor hooks answer
allow; the others print nothing), so test/runtimes.toml sets skip_stdout to the same bytes."""
import json
import os
import re
import sys

ROLE, RT = sys.argv[1], sys.argv[2]
IGNORE = {"antigravity": '{"decision": "allow"}\n', "cursor": '{"permission": "allow"}\n'}
SHELL = {"claude-code": "Bash", "codex": "Bash", "gemini-cli": "run_shell_command", "cursor": "Shell",
         "antigravity": "run_command"}
FILE_TOOLS = {"claude-code": {"Edit", "Write", "MultiEdit", "Read", "NotebookEdit"},
              "gemini-cli": {"read_file", "write_file", "replace"}, "antigravity": {"view_file"}}


def get(d, *keys):
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def block(why):
    if RT == "antigravity":
        print(json.dumps({"decision": "deny", "reason": why}))
        return 0
    if RT == "cursor":
        print(json.dumps({"permission": "deny", "user_message": why}))
        return 0
    print(f"blocked: {why}", file=sys.stderr)
    return 2


def commands(d):
    if RT == "antigravity":
        if d.get("hookEventName") in ("PreToolUse", "PostToolUse") and get(d, "toolCall", "name") == SHELL[RT]:
            return [get(d, "toolCall", "args", "CommandLine")]
        return []
    ev = d.get("hook_event_name")
    if RT == "cursor" and ev == "beforeShellExecution":
        return [d.get("command")]
    tool_events = {"gemini-cli": ("BeforeTool", "AfterTool"), "cursor": ("preToolUse", "postToolUse")}
    if ev in tool_events.get(RT, ("PreToolUse", "PostToolUse")) and d.get("tool_name") == SHELL[RT]:
        return [get(d, "tool_input", "command")]
    return []


def paths(d):
    if RT == "antigravity":
        if d.get("hookEventName") in ("PreToolUse", "PostToolUse"):
            return [get(d, "toolCall", "args", "TargetFile"), get(d, "toolCall", "args", "AbsolutePath")]
        return []
    ev = d.get("hook_event_name")
    if RT == "cursor":
        return [d.get("file_path")] if ev in ("beforeReadFile", "afterFileEdit") else []
    tool_events = {"gemini-cli": ("BeforeTool", "AfterTool")}
    if ev in tool_events.get(RT, ("PreToolUse", "PostToolUse")) and d.get("tool_name") in FILE_TOOLS.get(RT, ()):
        return [get(d, "tool_input", "file_path")]
    return []


def prompt(d):
    if RT == "antigravity":
        return d.get("lastUserInput") if d.get("hookEventName") == "PreInvocation" else None
    names = {"gemini-cli": "BeforeAgent", "cursor": "beforeSubmitPrompt"}
    return d.get("prompt") if d.get("hook_event_name") == names.get(RT, "UserPromptSubmit") else None


def main():
    if os.environ.get("HOOKC_SENTINEL"):
        with open(os.environ["HOOKC_SENTINEL"], "a") as f:
            f.write(f"{ROLE} {RT}\n")
    d = json.load(sys.stdin)
    if not isinstance(d, dict):
        return 1
    if ROLE == "cmd":
        for c in commands(d):
            if isinstance(c, str) and (re.search(r"\brm\s+-[a-zA-Z]*[rf]", c) or "git push" in c):
                return block(f"command: {c}")
    elif ROLE == "path":
        for p in paths(d):
            if isinstance(p, str) and ("/secrets/" in p or re.search(r"(^|/)\.env", p)):
                return block(f"protected path: {p}")
    else:
        p = prompt(d)
        if isinstance(p, str) and re.search("deploy|production", p):
            print("context: deploy checklist applies")
            return 0
    sys.stdout.write(IGNORE.get(RT, ""))
    return 0


sys.exit(main())
