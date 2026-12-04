#!/usr/bin/env python3
"""PreToolUse(Edit|Write|MultiEdit) guard: denies edits to .env files and secrets/ directories."""
import json
import os
import sys


def main():
    if os.environ.get("HOOKC_SENTINEL"):
        with open(os.environ["HOOKC_SENTINEL"], "a") as f:
            f.write("protect_paths\n")
    data = json.load(sys.stdin)
    if data.get("hook_event_name") != "PreToolUse" or data.get("tool_name") not in ("Edit", "Write", "MultiEdit"):
        return 0
    path = data.get("tool_input", {}).get("file_path", "")
    if os.path.basename(path).startswith(".env") or "/secrets/" in path:
        decision = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                    "permissionDecisionReason": f"protected path: {path}"}
        print(json.dumps({"hookSpecificOutput": decision}))
    return 0


sys.exit(main())
