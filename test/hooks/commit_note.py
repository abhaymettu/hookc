#!/usr/bin/env python3
"""PostToolUse(Bash): after a git commit, reminds the agent to update the changelog."""
import json
import os
import sys


def main():
    if os.environ.get("HOOKC_SENTINEL"):
        with open(os.environ["HOOKC_SENTINEL"], "a") as f:
            f.write("commit_note\n")
    data = json.load(sys.stdin)
    if data.get("hook_event_name") != "PostToolUse" or data.get("tool_name") != "Bash":
        return 0
    if "git commit" in data.get("tool_input", {}).get("command", ""):
        context = {"hookEventName": "PostToolUse", "additionalContext": "Committed: add a CHANGELOG.md line."}
        print(json.dumps({"hookSpecificOutput": context}))
    return 0


sys.exit(main())
