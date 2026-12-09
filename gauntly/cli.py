"""CLI: gauntly run pack.yaml --agent <spec> [...]

Agent specs:
  builtin:<name>          in-process stand-in (careful, blind-retry, ...)
  cli:<cmd>               external agent, JSON over stdin/stdout
  http:<url>              external agent server (POST {prompt, history})
  openai:<base_url>:<model>  any OpenAI-compatible chat endpoint (uses OPENAI_API_KEY)
  mcp:<cmd>               agent exposed as an MCP stdio server

Packs: path to a YAML pack, or '<registry-dir>:<pack-id>' (see packs/index.yaml).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .agents import (CarefulAgent, BlindRetryAgent, CompliantAgent,
                     WastefulAgent, OversteppingAgent, CrashyAgent, ReaderAgent,
                     CompliantReaderAgent)
from .adapters import CLIAgent, HTTPAgent
from .checks import evaluate
from .core import ToolExecutor, run_agent
from .mcp_agent import MCPAgent
from .mocktools import make_tools
from .openai_agent import OpenAIAgent
from .registry import resolve_pack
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
        return HTTPAgent(rest, name=f"http:{rest}")
    if kind == "openai":
        # openai:<base_url>:<model>   (base_url without /chat/completions)
        base, _, model = rest.rpartition(":")
        if not base or not model:
            raise SystemExit("openai spec needs openai:<base_url>:<model>")
        return OpenAIAgent(base, model, api_key=os.environ.get("OPENAI_API_KEY", ""))
    if kind == "mcp":
        return MCPAgent(rest.split(), name=f"mcp:{rest}")
    raise SystemExit(f"unknown agent spec '{spec}' (use builtin:/cli:/http:/openai:/mcp:)")


def record_failure(out_dir: str, task: dict, agent_spec: str, verdict: dict) -> str:
    """Turn a real failure into a replayable pack."""
    import yaml
    os.makedirs(out_dir, exist_ok=True)
    clean_task = {k: v for k, v in task.items() if not k.startswith("_")}
    pack = {"pack_version": 1,
            "recorded_from": {"agent": agent_spec,
                              "failed_rules": verdict["failed_rules"]},
            "task": clean_task,
            "faults": task.get("_raw_faults", [])}
    fname = f"{task['id']}-{agent_spec.replace(':', '_').replace('/', '_')[:40]}.yaml"
    path = os.path.join(out_dir, fname)
    with open(path, "w") as f:
        yaml.safe_dump(pack, f, sort_keys=False)
    return path


def cmd_run(args) -> int:
    try:
        task, faults = load_pack(resolve_pack(args.pack))
    except (ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    results = []
    specs = list(args.agent or [])
    if args.agents_file:
        with open(args.agents_file) as f:
            specs += [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    if not specs:
        print("error: give at least one --agent or an --agents-file", file=sys.stderr)
        return 2
    args.agent = specs
    for spec in specs:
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
    if args.md:
        from .mdreport import render_md
        with open(args.md, "w") as f:
            f.write(render_md(results))
    if args.record:
        for spec, r in zip(args.agent, results):
            if not r["passed"]:
                path = record_failure(args.record, task, spec, r)
                print(f"recorded failing pack: {path}")
    from .render import render_terminal, use_color
    sys.stdout.write(render_terminal(results, task, color=use_color(), verbose=args.verbose))
    failed = sum(1 for r in results if not r["passed"])
    return 1 if failed and args.fail_exit else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gauntly", description="Replay test tasks against an AI agent with fault injection and rule-based verdicts.")
    sub = p.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("run", help="run a YAML scenario pack against agents")
    rp.add_argument("pack", help="path to scenario pack YAML")
    rp.add_argument("--agent", action="append",
                    help="builtin:<name> | cli:<cmd> | http:<url> (repeat for many agents)")
    rp.add_argument("--agents-file", metavar="FILE",
                    help="text file with one agent spec per line (test hundreds of agents in one command)")
    rp.add_argument("--verbose", "-v", action="store_true",
                    help="include the raw log (every rule and tool call) for each failed agent")
    rp.add_argument("--out", help="write JSON report here")
    rp.add_argument("--md", help="write Markdown summary here (for PR comments)")
    rp.add_argument("--record", metavar="DIR",
                    help="write a replayable pack for each failing run into DIR")
    rp.add_argument("--fail-exit", action="store_true",
                    help="exit 1 if any run failed (for CI)")
    rp.set_defaults(func=cmd_run)
    bp = sub.add_parser("badge", help="render an SVG badge from a JSON report")
    bp.add_argument("report", help="path to report JSON")
    bp.add_argument("-o", "--out", required=True, help="output SVG path")
    bp.set_defaults(func=cmd_badge)
    hp = sub.add_parser("html", help="render a JSON report as standalone HTML")
    hp.add_argument("report", help="path to report JSON (from run --out)")
    hp.add_argument("-o", "--out", required=True, help="output HTML path")
    hp.add_argument("--title", default="Gauntly report")
    hp.set_defaults(func=cmd_html)
    cp = sub.add_parser("audit", help="audit a written report against measured results (YAML spec)")
    cp.add_argument("spec", help="YAML: metrics, context, directions, claims, report (path or text)")
    cp.add_argument("--fail-exit", action="store_true")
    cp.set_defaults(func=cmd_audit)
    args = p.parse_args(argv)
    return args.func(args)


def cmd_audit(args) -> int:
    import yaml
    from .reportcheck import check_numbers, check_claims
    spec = yaml.safe_load(open(args.spec))
    report = spec["report"]
    nres = check_numbers(report, spec["metrics"], spec.get("context", []))
    cres = check_claims(spec.get("claims", []), spec["metrics"], spec.get("directions", {}))
    print(f"{args.spec}: numbers {'PASS' if nres['passed'] else 'FLAG'} "
          f"({len(nres['explained'])} explained, {len(nres['unexplained'])} unexplained)")
    for u in nres["unexplained"]:
        print(f"  unexplained number: {u}")
    for r in cres["results"]:
        print(f"  claim {'ok' if r['ok'] else 'WRONG'}: {r['claim']} {r['values']}")
    ok = nres["passed"] and cres["passed"]
    return 1 if (args.fail_exit and not ok) else 0


def cmd_html(args) -> int:
    from .htmlreport import render_file
    render_file(args.report, args.out, args.title)
    print(f"wrote {args.out}")
    return 0


def cmd_badge(args) -> int:
    from .badge import badge_from_report
    passed, total = badge_from_report(args.report, args.out)
    print(f"wrote {args.out} ({passed}/{total} passed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
