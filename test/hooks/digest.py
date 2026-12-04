#!/usr/bin/env python3
"""Fail-open probe: records that it ran and prints the length and SHA-256 of the exact stdin bytes."""
import hashlib
import os
import sys

if os.environ.get("HOOKC_SENTINEL"):
    with open(os.environ["HOOKC_SENTINEL"], "a") as f:
        f.write("digest\n")
data = sys.stdin.buffer.read()
print(len(data), hashlib.sha256(data).hexdigest())
sys.exit(int(os.environ.get("DIGEST_EXIT", "0")))
