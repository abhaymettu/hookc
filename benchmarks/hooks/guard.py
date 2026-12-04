import json
import sys

cmd = json.load(sys.stdin).get("tool_input", {}).get("command", "")
if "rm -rf" in cmd:
    print(json.dumps({"decision": "block", "reason": "rm -rf"}))
