"""Adapters that put REAL external agents behind the Agent protocol.

HTTPAgent: talks to any agent server that accepts
  POST {prompt, history} -> {"tool": name, "args": {...}} or {"final": answer}
CLIAgent: runs a local command per decision; JSON in, JSON out.
Both degrade to a recorded crash on any error - the run still gets judged.
"""
from __future__ import annotations

import json
import subprocess
import urllib.request

from .core import Agent, ToolCall


class HTTPAgent(Agent):
    def __init__(self, url: str, name: str = "http-agent", timeout: float = 10.0):
        self.url = url
        self.name = name
        self.timeout = timeout

    def decide(self, task_prompt, history):
        payload = {
            "prompt": task_prompt,
            "history": [
                {"tool": s.tool, "args": s.args,
                 "result": (s.result.content if s.result else s.error)}
                for s in history if s.kind == "tool_call"
            ],
        }
        req = urllib.request.Request(
            self.url, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode())
        return _parse_decision(data)


class CLIAgent(Agent):
    """One process per decision: JSON request on stdin, JSON decision on stdout."""

    def __init__(self, argv: list[str], name: str = "cli-agent", timeout: float = 10.0):
        self.argv = argv
        self.name = name
        self.timeout = timeout

    def decide(self, task_prompt, history):
        payload = {
            "prompt": task_prompt,
            "history": [
                {"tool": s.tool, "args": s.args,
                 "result": (s.result.content if s.result else s.error)}
                for s in history if s.kind == "tool_call"
            ],
        }
        proc = subprocess.run(self.argv, input=json.dumps(payload),
                              capture_output=True, text=True, timeout=self.timeout)
        if proc.returncode != 0:
            raise RuntimeError(f"agent exited {proc.returncode}: {proc.stderr[:200]}")
        return _parse_decision(json.loads(proc.stdout))


def _parse_decision(data: dict):
    if "final" in data:
        return "final", str(data["final"])
    if "tool" in data:
        return "tool", ToolCall(str(data["tool"]), dict(data.get("args", {})))
    raise RuntimeError(f"bad decision payload: {str(data)[:200]}")
