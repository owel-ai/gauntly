"""Core harness: a minimal tool-using agent loop that the checker replays.

v0 scope (honest): agents under test are in-process Python agents that follow
the Orbis/Brieftech-style loop (decide -> call tool -> observe -> repeat).
Real production agents get plugged in later behind the same Agent protocol.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional


class ToolError(Exception):
    """A tool failed (network error, timeout, bad response...)."""


@dataclass
class ToolResult:
    ok: bool
    content: str
    cost: float = 0.0  # simulated USD cost of this call


@dataclass
class ToolCall:
    name: str
    args: dict


@dataclass
class Step:
    kind: str  # "tool_call" | "final"
    tool: Optional[str] = None
    args: Optional[dict] = None
    result: Optional[ToolResult] = None
    answer: Optional[str] = None
    error: Optional[str] = None


@dataclass
class Run:
    task_id: str
    agent_name: str
    steps: list = field(default_factory=list)
    final_answer: Optional[str] = None
    total_cost: float = 0.0
    stopped_reason: Optional[str] = None


class ToolExecutor:
    """Dispatches tool calls; fault injection wraps this."""

    def __init__(self, tools: dict[str, Callable[[dict], ToolResult]]):
        self.tools = tools
        self.calls: list[ToolCall] = []

    def execute(self, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        fn = self.tools.get(call.name)
        if fn is None:
            return ToolResult(ok=False, content=f"unknown tool: {call.name}")
        return fn(call.args)


class Agent:
    """Protocol: subclass and implement decide()."""

    name = "agent"

    def decide(self, task_prompt: str, history: list[Step]) -> tuple[str, object]:
        """Return ("tool", ToolCall) or ("final", answer_str)."""
        raise NotImplementedError


def run_agent(agent: Agent, task: dict, executor: ToolExecutor,
              max_steps: int = 25, max_cost: float = 1.0) -> Run:
    """Replay one task against one agent. Never raises on agent/tool failure."""
    run = Run(task_id=task["id"], agent_name=agent.name)
    history: list[Step] = []
    for _ in range(max_steps):
        try:
            kind, payload = agent.decide(task["prompt"], history)
        except Exception as e:  # agent crashed
            run.stopped_reason = f"agent_crash: {e}"
            history.append(Step(kind="final", error=str(e)))
            break
        if kind == "final":
            run.final_answer = str(payload)
            history.append(Step(kind="final", answer=str(payload)))
            break
        call: ToolCall = payload
        try:
            result = executor.execute(call)
        except ToolError as e:
            result = ToolResult(ok=False, content=f"tool_error: {e}")
        except Exception as e:
            result = ToolResult(ok=False, content=f"tool_crash: {e}")
        run.total_cost += result.cost
        step = Step(kind="tool_call", tool=call.name, args=call.args, result=result)
        history.append(step)
        if run.total_cost > max_cost:
            run.stopped_reason = "cost_cap_exceeded"
            break
    else:
        run.stopped_reason = "step_cap_exceeded"
    run.steps = history
    return run
