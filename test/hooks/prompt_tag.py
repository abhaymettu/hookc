#!/usr/bin/env python3
"""UserPromptSubmit: adds the release checklist to prompts about deploys."""
import json
import os
import re
import sys


def main():
    if os.environ.get("HOOKC_SENTINEL"):
        with open(os.environ["HOOKC_SENTINEL"], "a") as f:
            f.write("prompt_tag\n")
    data = json.load(sys.stdin)
    if data.get("hook_event_name") != "UserPromptSubmit":
        return 0
    if re.search(r"\bdeploy|production", data.get("prompt", "")):
        context = {"hookEventName": "UserPromptSubmit", "additionalContext": "Deploys follow docs/RELEASE.md."}
        print(json.dumps({"hookSpecificOutput": context}))
    return 0


sys.exit(main())
