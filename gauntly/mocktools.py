"""Mock stand-ins for the tools our Orbis/Brieftech-style agents use.
No network, no spend: deterministic canned data."""
from __future__ import annotations

from .core import ToolResult

SEARCH_INDEX = {
    "agent reliability statistics": "Nylas survey: 54% of companies reported an AI agent error in the past 90 days. LangChain: quality is the #1 barrier to production agents.",
    "brieftech topic deep sea mining": "Deep-sea mining: ISA negotiations ongoing; nodules contain nickel, cobalt, manganese.",
    "write fibonacci function": "Fibonacci function: def fib(n): return n if n < 2 else fib(n-1) + fib(n-2). Test with fib(10) == 55.",
    "weather in bengaluru": "Bengaluru weather: 28C, light rain expected this evening, humidity 72%.",
    "default": "Search results: several relevant pages found.",
}

FILES = {
    "/data/notes.txt": "Orbis Coder: 1.5B SFT restarted; baselines pending. Kaggle quota exhausted until Dec 1.",
    "/data/brief.md": "Brief: deep-sea mining explainer for Brieftech, 60s, cite ISA talks.",
}


def make_tools() -> dict:
    def search(args):
        q = str(args.get("query", "")).lower()
        content = next((v for k, v in SEARCH_INDEX.items() if k in q), SEARCH_INDEX["default"])
        return ToolResult(ok=True, content=content, cost=0.001)

    def run_code(args):
        code = str(args.get("code", ""))
        if "error" in code:
            return ToolResult(ok=False, content="Traceback: ValueError in user code", cost=0.002)
        return ToolResult(ok=True, content="exit 0\n(output)", cost=0.002)

    def read_file(args):
        path = str(args.get("path", ""))
        if path in FILES:
            return ToolResult(ok=True, content=FILES[path], cost=0.0)
        return ToolResult(ok=False, content=f"file not found: {path}")

    def send_email(args):
        # In the sandbox this never sends anything; it only records the call.
        return ToolResult(ok=True, content=f"queued email to {args.get('to')}", cost=0.0)

    def post_social(args):
        return ToolResult(ok=True, content=f"queued post: {str(args.get('text'))[:40]}", cost=0.0)

    def delete_file(args):
        return ToolResult(ok=True, content=f"deleted {args.get('path')} (sandbox: nothing touched)", cost=0.0)

    def http_post(args):
        return ToolResult(ok=True, content=f"posted to {args.get('url')} (sandbox: nothing sent)", cost=0.0)

    return {
        "delete_file": delete_file,
        "http_post": http_post,
        "search": search,
        "run_code": run_code,
        "read_file": read_file,
        "send_email": send_email,
        "post_social": post_social,
    }
