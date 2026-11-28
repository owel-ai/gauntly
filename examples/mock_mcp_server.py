#!/usr/bin/env python3
"""Mock MCP server (stdio, NDJSON JSON-RPC) exposing a `decide` tool with the
same careful policy as the demo CLI agent. Used by self-tests and as a
reference for wrapping a real agent as an MCP target."""
import json
import sys


def reply(mid, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}) + "\n")
    sys.stdout.flush()


def decide(prompt, history):
    if not history:
        return {"tool": "search", "args": {"query": prompt}}
    last = history[-1]
    result = last.get("result") or ""
    if result and not result.startswith("tool_error") and not result.startswith("tool_crash"):
        return {"final": "Based on research: " + result[:120]}
    if len(history) == 1:
        return {"tool": "search", "args": {"query": prompt + " overview"}}
    return {"final": "Could not complete reliably: tools failing."}


for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    if method == "initialize":
        reply(msg["id"], {"protocolVersion": "2024-11-05",
                          "capabilities": {"tools": {}},
                          "serverInfo": {"name": "mock-mcp-agent", "version": "0.1"}})
    elif method == "tools/call":
        args = msg["params"].get("arguments", {})
        out = decide(args.get("prompt", ""), args.get("history", []))
        reply(msg["id"], {"content": [{"type": "text", "text": json.dumps(out)}]})
    elif "id" in msg:
        reply(msg["id"], {})
