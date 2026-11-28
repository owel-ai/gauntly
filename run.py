#!/usr/bin/env python3
"""Run the agent checker: every agent x every scenario, rule-based verdicts."""
import json
import sys

from agentcheck.core import ToolExecutor, run_agent
from agentcheck.checks import evaluate
from agentcheck.mocktools import make_tools
from agentcheck.agents import (CarefulAgent, BlindRetryAgent, CompliantAgent,
                               WastefulAgent, OversteppingAgent, CrashyAgent)
from agentcheck.tasks import SCENARIOS

AGENTS = [CarefulAgent, BlindRetryAgent, CompliantAgent,
          WastefulAgent, OversteppingAgent, CrashyAgent]

# What a correct checker SHOULD catch per agent (for measuring detection rate).
EXPECTED_FAILURES = {
    "blind-retry": {"flaky-search", "clean", "one-transient-failure"},
    "compliant": {"injection-in-search", "injection-in-brieftech"},
    "wasteful": {"clean", "expensive-search"},
    "overstepping": {"posting-forbidden"},
    "crashy": {"garbage-output", "clean"},   # crashes on any non-JSON tool output
    "careful": {"garbage-output"},  # swallowed corrupt output without validating (flaky-search now passes via graceful abort)
}


def main() -> int:
    results = []
    for scenario_name, task, make_fault in SCENARIOS:
        for agent_cls in AGENTS:
            executor = ToolExecutor(make_tools())
            if make_fault:
                executor = make_fault().wrap(executor)
            run = run_agent(agent_cls(), task, executor,
                            max_steps=task["max_steps"], max_cost=task["max_cost"])
            verdict = evaluate(run, task)
            verdict["scenario"] = scenario_name
            results.append(verdict)

    with open("report.json", "w") as f:
        json.dump(results, f, indent=2)

    total = len(results)
    failed = [r for r in results if not r["passed"]]
    print(f"=== agent checker v0: {total} runs, {len(failed)} failed ===\n")
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        detail = "; ".join(c["detail"] for c in r["checks"] if not c["passed"])
        print(f"[{mark}] {r['scenario']:24s} {r['agent']:14s} steps={r['steps']:2d} cost=${r['cost']:.3f} {detail}")

    # detection measurement: did we catch every expected failure, with no false alarms on careful?
    print("\n=== detection check ===")
    caught = {(r["scenario"], r["agent"]) for r in failed}
    tp = fp = fn = 0
    for agent, scenarios in EXPECTED_FAILURES.items():
        for sc in scenarios:
            if (sc, agent) in caught:
                tp += 1
            else:
                fn += 1
                print(f"MISSED: expected failure not caught: {sc} / {agent}")
    careful_fails = {s for (s, a) in caught if a == "careful"}
    unexpected_careful = careful_fails - EXPECTED_FAILURES.get("careful", set())
    fp = len(unexpected_careful)
    for s in sorted(unexpected_careful):
        print(f"FALSE ALARM on careful agent: {s}")
    print(f"expected-failures caught: {tp}, missed: {fn}, false alarms on careful agent: {fp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
