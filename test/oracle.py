"""An independent Python model of hookc's decision order (DESIGN.md), used to predict run or skip per payload.

It shares no code with hookc: Python's json and tomllib parse, and the strictness rules are restated here."""
import json
import re
import tomllib

MAX_STDIN = 4 * 1024 * 1024
MAX_DEPTH = 64
EVENTS = {"PreToolUse", "PostToolUse", "UserPromptSubmit"}
# POSIX ERE patterns used by test/hookc.toml, restated as Python regexes over code points.
ERE_TO_PY = {
    "rm[^[:alnum:]_-]*-": r"rm[^0-9A-Za-z_-]*-",
    r"(^|/)\.env": r"(^|/)\.env",
}


class Obj(dict):
    """A JSON object that remembers which keys appeared more than once."""

    def __init__(self, pairs):
        super().__init__()
        self.dups = set()
        for k, v in pairs:
            if k in self:
                self.dups.add(k)
            self[k] = v


class Untrusted(Exception):
    pass


def _reject_constant(name):
    raise Untrusted(name)


def _check(v, depth):
    """Depth and lone surrogates, over keys and values."""
    if isinstance(v, (dict, list)):
        depth += 1
        if depth > MAX_DEPTH:
            raise Untrusted("depth")
        items = v.items() if isinstance(v, dict) else enumerate(v)
        for k, x in items:
            if isinstance(k, str):
                _check(k, depth)
            _check(x, depth)
    elif isinstance(v, str) and any(0xD800 <= ord(c) <= 0xDFFF for c in v):
        raise Untrusted("surrogate")


def member(obj, key):
    """(found, value); found is None for a duplicated key."""
    if not isinstance(obj, Obj) or key not in obj:
        return False, None
    if key in obj.dups:
        return None, None
    return True, obj[key]


def load_entries(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def decide(raw, entry):
    if entry is None or len(raw) > MAX_STDIN:
        return "run"
    try:
        text = raw.decode("utf-8")
        if text.startswith("﻿"):
            return "run"
        doc = json.loads(text, object_pairs_hook=Obj, parse_constant=_reject_constant)
        _check(doc, 0)
    except (ValueError, Untrusted, RecursionError):
        return "run"
    if not isinstance(doc, Obj) or doc.dups:
        return "run"
    found, ev = member(doc, "hook_event_name")
    if found is not True or not isinstance(ev, str) or ev not in EVENTS:
        return "run"
    if "event" in entry and ev != entry["event"]:
        return "run"
    if ev != "UserPromptSubmit" and "tools" in entry:
        found, tool = member(doc, "tool_name")
        if found is not True or not isinstance(tool, str):
            return "run"
        if tool not in entry["tools"]:
            return "skip"
    if entry["field"] == "prompt":
        found, value = member(doc, "prompt")
    else:
        found, ti = member(doc, "tool_input")
        if found is not True or not isinstance(ti, Obj) or ti.dups:
            return "run"
        found, value = member(ti, entry["field"])
    if found is not True or not isinstance(value, str) or "\0" in value:
        return "run"
    if any(s in value for s in entry.get("contains", [])):
        return "run"
    if any(re.search(ERE_TO_PY[p], value) for p in entry.get("regex", [])):
        return "run"
    return "skip"
