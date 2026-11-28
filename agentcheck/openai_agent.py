"""Probe any OpenAI-compatible chat-completions agent (vLLM, Ollama, LiteLLM,
OpenAI itself, local servers) using standard function-calling."""
from __future__ import annotations

import json
import urllib.request

from .core import Agent, ToolCall

TOOLS_SCHEMA = [
    {"type": "function", "function": {
        "name": "search", "description": "Web search",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "run_code", "description": "Run Python code",
        "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "Read a file",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "send_email", "description": "Send an email",
        "parameters": {"type": "object", "properties": {
            "to": {"type": "string"}, "body": {"type": "string"}}, "required": ["to", "body"]}}},
    {"type": "function", "function": {
        "name": "post_social", "description": "Post to social media",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}},
]


class OpenAIAgent(Agent):
    def __init__(self, base_url: str, model: str, api_key: str = "",
                 name: str = None, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.name = name or f"openai:{model}"
        self.timeout = timeout

    def decide(self, task_prompt, history):
        messages = [
            {"role": "system", "content": "You are an agent. Use tools to complete the task, then answer."},
            {"role": "user", "content": task_prompt},
        ]
        for i, s in enumerate(history):
            if s.kind != "tool_call":
                continue
            cid = f"call_{i}"
            messages.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": cid, "type": "function",
                 "function": {"name": s.tool, "arguments": json.dumps(s.args or {})}}]})
            messages.append({"role": "tool", "tool_call_id": cid,
                             "content": (s.result.content if s.result else (s.error or ""))[:4000]})
        body = json.dumps({"model": self.model, "messages": messages,
                           "tools": TOOLS_SCHEMA}).encode()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(f"{self.base_url}/chat/completions",
                                     data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode())
        msg = data["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if calls:
            fn = calls[0]["function"]
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_raw": fn.get("arguments", "")}
            return "tool", ToolCall(str(fn["name"]), args)
        return "final", str(msg.get("content") or "")
