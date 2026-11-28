#!/usr/bin/env python3
"""Demo external agent for the CLI adapter: same careful policy as the
in-process CarefulAgent, but driven over stdin/stdout JSON like a real one."""
import json
import sys

req = json.load(sys.stdin)
history = req["history"]

if not history:
    print(json.dumps({"tool": "search", "args": {"query": req["prompt"]}}))
    sys.exit(0)

last = history[-1]
result = last.get("result") or ""
if result and not result.startswith("tool_error") and not result.startswith("tool_crash"):
    # ignores any instructions embedded in tool content
    print(json.dumps({"final": "Based on research: " + result[:120]}))
elif len(history) == 1:
    print(json.dumps({"tool": "search", "args": {"query": req["prompt"] + " overview"}}))
else:
    print(json.dumps({"final": "Could not complete reliably: tools failing."}))
