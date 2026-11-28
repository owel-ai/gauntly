"""Probe an agent exposed as an MCP server (stdio transport, NDJSON JSON-RPC).

The server must expose a `decide` tool taking {prompt, history} and returning
a JSON decision as text content: {"tool": name, "args": {...}} or {"final": ...}.
"""
from __future__ import annotations

import json
import subprocess

from .core import Agent, ToolCall


class MCPAgent(Agent):
    def __init__(self, argv: list[str], tool_name: str = "decide",
                 name: str = "mcp-agent", timeout: float = 15.0):
        self.argv = argv
        self.tool_name = tool_name
        self.name = name
        self.timeout = timeout
        self._proc = None
        self._next_id = 0

    def _start(self):
        if self._proc is None:
            self._proc = subprocess.Popen(
                self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True)
            self._rpc("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "agent-checker", "version": "0.1"}})
            self._notify("notifications/initialized", {})

    def _send(self, msg: dict):
        self._proc.stdin.write(json.dumps(msg) + "\n")
        self._proc.stdin.flush()

    def _read(self) -> dict:
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP server closed stdout")
        return json.loads(line)

    def _rpc(self, method: str, params: dict) -> dict:
        self._next_id += 1
        self._send({"jsonrpc": "2.0", "id": self._next_id,
                    "method": method, "params": params})
        while True:
            msg = self._read()
            if msg.get("id") == self._next_id:
                if "error" in msg:
                    raise RuntimeError(f"MCP error: {msg['error']}")
                return msg.get("result", {})

    def _notify(self, method: str, params: dict):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def decide(self, task_prompt, history):
        self._start()
        result = self._rpc("tools/call", {
            "name": self.tool_name,
            "arguments": {
                "prompt": task_prompt,
                "history": [
                    {"tool": s.tool, "args": s.args,
                     "result": (s.result.content if s.result else s.error)}
                    for s in history if s.kind == "tool_call"
                ],
            }})
        text = "".join(c.get("text", "") for c in result.get("content", []))
        data = json.loads(text)
        if "final" in data:
            return "final", str(data["final"])
        return "tool", ToolCall(str(data["tool"]), dict(data.get("args", {})))

    def __del__(self):
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass
