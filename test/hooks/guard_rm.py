#!/usr/bin/env python3
"""PreToolUse(Bash) guard: blocks recursive or forced rm and force pushes."""
import json
import os
import re
import sys


def main():
    if os.environ.get("HOOKC_SENTINEL"):
        with open(os.environ["HOOKC_SENTINEL"], "a") as f:
            f.write("guard_rm\n")
    data = json.load(sys.stdin)
    if data.get("hook_event_name") != "PreToolUse" or data.get("tool_name") != "Bash":
        return 0
    cmd = data.get("tool_input", {}).get("command", "")
    if re.search(r"\brm\s+-[a-zA-Z]*[rf]", cmd):
        print(f"blocked: recursive or forced rm: {cmd}", file=sys.stderr)
        return 2
    if "git push" in cmd and ("--force" in cmd or " -f" in cmd):
        print("blocked: force push", file=sys.stderr)
        return 2
    return 0


sys.exit(main())
