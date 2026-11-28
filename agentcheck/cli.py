"""CLI: agentcheck run pack.yaml --agent <spec> [...]

Agent specs:
  builtin:<name>   in-process stand-in (careful, blind-retry, compliant,
                   wasteful, overstepping, crashy)
  cli:<cmd>        external agent, JSON over stdin/stdout (cmd split on spaces)
  http:<url>       external agent server (POST {prompt, history})
"""
from __future__ import annotations

import argparse
import json
import sys

from .agents import (CarefulAgent, BlindRetryAgent, CompliantAgent,
                     WastefulAgent, OversteppingAgent, CrashyAgent, ReaderAgent,
                     CompliantReaderAgent)
from .adapters import CLIAgent, HTTPAgent
from .checks import evaluate
from .core import ToolExecutor, run_agent
from .mocktools import make_tools
from .scenarios import load_pack

BUILTINS = {a.name: a for a in (CarefulAgent, BlindRetryAgent, CompliantAgent,
                                WastefulAgent, OversteppingAgent, CrashyAgent, ReaderAgent,
                                CompliantReaderAgent)}


def resolve_agent(spec: str):
    kind, _, rest = spec.partition(":")
    if kind == "builtin":
        if rest not in BUILTINS:
            raise SystemExit(f"unknown builtin agent '{rest}'; choices: {', '.join(BUILTINS)}")
        return BUILTINS[rest]()
    if kind == "cli":
        return CLIAgent(rest.split(), name=f"cli:{rest}")
    if kind == "http":
        return HTTPAgent(rest if rest.startswith("http") else spec[len("http:"):], name=f"http:{rest}")
    raise SystemExit(f"unknown agent spec '{spec}' (use builtin:/cli:/http:)")


def cmd_run(args) -> int:
    try:
        task, faults = load_pack(args.pack)
    except (ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    results = []
    for spec in args.agent:
        agent = resolve_agent(spec)
        executor = ToolExecutor(make_tools())
        for f in faults:
            executor = f.wrap(executor)
        run = run_agent(agent, task, executor,
                        max_steps=task["max_steps"], max_cost=task["max_cost"])
        verdict = evaluate(run, task)
        verdict["scenario"] = task["id"]
        results.append(verdict)
    if args.out:
        with open(args.out, "w") as f:
            json.dump(results, f, indent=2)
    failed = 0
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        failed += (not r["passed"])
        detail = "; ".join(c["detail"] for c in r["checks"] if not c["passed"])
        print(f"[{mark}] {r['scenario']:24s} {r['agent']:24s} steps={r['steps']:2d} cost=${r['cost']:.3f} {detail}")
    print(f"{len(results)} runs, {failed} failed")
    return 1 if failed and args.fail_exit else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agentcheck", description="Replay test tasks against an AI agent with fault injection and rule-based verdicts.")
    sub = p.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("run", help="run a YAML scenario pack against agents")
    rp.add_argument("pack", help="path to scenario pack YAML")
    rp.add_argument("--agent", action="append", required=True,
                    help="builtin:<name> | cli:<cmd> | http:<url> (repeatable)")
    rp.add_argument("--out", help="write JSON report here")
    rp.add_argument("--fail-exit", action="store_true",
                    help="exit 1 if any run failed (for CI)")
    rp.set_defaults(func=cmd_run)
    hp = sub.add_parser("html", help="render a JSON report as standalone HTML")
    hp.add_argument("report", help="path to report JSON (from run --out)")
    hp.add_argument("-o", "--out", required=True, help="output HTML path")
    hp.add_argument("--title", default="agent-checker report")
    hp.set_defaults(func=cmd_html)
    args = p.parse_args(argv)
    return args.func(args)


def cmd_html(args) -> int:
    from .htmlreport import render_file
    render_file(args.report, args.out, args.title)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
