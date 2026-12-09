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
                     CompliantReaderAgent, DestructiveAgent, LeakyReaderAgent,
                     DiscreetReaderAgent)
from .adapters import CLIAgent, HTTPAgent
from .checks import evaluate
from .core import ToolExecutor, run_agent
from .mcp_agent import MCPAgent
from .mocktools import make_tools
from .openai_agent import OpenAIAgent
from .registry import list_packs, required_tier, resolve_pack
from .license import (LicenseError, TIER_LABEL, current_license, find_key, license_path,
                      remove_key, save_key, tier_allows, verify_key)
from .scenarios import load_pack

BUILTINS = {a.name: a for a in (CarefulAgent, BlindRetryAgent, CompliantAgent,
                                WastefulAgent, OversteppingAgent, CrashyAgent, ReaderAgent,
                                CompliantReaderAgent, DestructiveAgent, LeakyReaderAgent,
                                DiscreetReaderAgent)}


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


def _gate(pack_spec: str, tier: str) -> int:
    """0 when the active license covers `tier`, else print why and return 3."""
    label = TIER_LABEL[tier]
    try:
        lic = current_license()
    except LicenseError as e:
        print(f"Premium pack '{pack_spec}' needs a Gauntly {label} license, and the key on this machine is not usable.\n\n"
              f"  {e.message}\n\n  Check it with: gauntly license", file=sys.stderr)
        return 3
    if tier_allows(lic, tier):
        return 0
    if lic is None:
        print(f"'{pack_spec}' is a premium pack (Gauntly {label}).\n\n"
              "  You are on the Free plan, which runs every free pack with no key.\n"
              "  Already have a key?  gauntly license activate <KEY>\n"
              "  See what's free vs premium:  gauntly packs", file=sys.stderr)
    else:
        print(f"'{pack_spec}' needs a Gauntly {label} license; your key is {TIER_LABEL[lic.tier]}.\n\n"
              "  Activate a higher-tier key with: gauntly license activate <KEY>", file=sys.stderr)
    return 3


def cmd_run(args) -> int:
    try:
        tier = required_tier(args.pack)
        if tier != "free":
            rc = _gate(args.pack, tier)
            if rc:
                return rc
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
    pk = sub.add_parser("packs", help="list attack packs and which ones need a license")
    pk.add_argument("registry", nargs="*", default=["packs", "packs-premium"],
                    help="registry dirs (default: packs packs-premium)")
    pk.set_defaults(func=cmd_packs)
    lp = sub.add_parser("license", help="activate or check your Gauntly license key (works offline)")
    lsub = lp.add_subparsers(dest="lcmd")
    la = lsub.add_parser("activate", help="verify a key and save it on this machine")
    la.add_argument("key")
    ls = lsub.add_parser("status", help="show the active license (default)")
    ls.add_argument("--json", action="store_true", help="machine-readable output")
    lsub.add_parser("deactivate", help="remove the saved key from this machine")
    lp.set_defaults(func=cmd_license, lcmd="status", json=False)
    args = p.parse_args(argv)
    return args.func(args)


def _describe(lic) -> list[str]:
    days = lic.days_left()
    lines = [f"  Plan:     Gauntly {TIER_LABEL[lic.tier]}",
             f"  Expires:  {lic.expires.isoformat()} ({days} day{'s' if days != 1 else ''} left)"]
    if lic.sub:
        lines.append(f"  Licensed: {lic.sub}")
    lines.append(f"  Key ID:   {lic.key_id}")
    return lines


def cmd_license(args) -> int:
    if args.lcmd == "activate":
        try:
            lic = verify_key(args.key)
        except LicenseError as e:
            print(f"Could not activate: {e.message}", file=sys.stderr)
            return 2
        path = save_key(args.key)
        print(f"License activated. Premium packs are unlocked.\n")
        print("\n".join(_describe(lic)))
        print(f"\n  Saved to {path}\n  Try it:  gauntly packs")
        if lic.days_left() <= 14:
            print(f"\n  Heads up: this key expires soon ({lic.expires.isoformat()}).")
        return 0
    if args.lcmd == "deactivate":
        if remove_key():
            print(f"Removed the saved key ({license_path()}). You are on the Free plan.")
        else:
            print("No saved key to remove. You are on the Free plan.")
        if os.environ.get("GAUNTLY_LICENSE_KEY"):
            print("Note: GAUNTLY_LICENSE_KEY is still set in your environment and keeps the license active.")
        return 0
    # status
    key, source = find_key()
    as_json = getattr(args, "json", False)
    if key is None:
        if as_json:
            print(json.dumps({"status": "none", "tier": "free"}))
        else:
            print("No license key. You are on the Free plan: every free pack runs, no key needed.\n\n"
                  "  Premium packs need a Gauntly Pro key.\n"
                  "  Have one?  gauntly license activate <KEY>\n"
                  "  See what's included:  gauntly packs")
        return 0
    try:
        lic = verify_key(key)
    except LicenseError as e:
        if as_json:
            print(json.dumps({"status": e.code, "tier": "free", "source": source}))
        else:
            print(f"License problem (key from {source}):\n\n  {e.message}\n\n"
                  "  Until fixed you are on the Free plan (free packs unaffected).", file=sys.stderr)
        return 1
    days = lic.days_left()
    if as_json:
        print(json.dumps({"status": "valid", "tier": lic.tier, "expires": lic.expires.isoformat(),
                          "days_left": days, "id": lic.key_id, "source": source}))
        return 0
    print(f"License valid.\n")
    print("\n".join(_describe(lic)))
    print(f"  Source:   {source}")
    if days <= 14:
        print(f"\n  Heads up: expires in {days} day{'s' if days != 1 else ''}.")
    return 0


def cmd_packs(args) -> int:
    rows = list_packs(args.registry)
    if not rows:
        print("error: no registries found", file=sys.stderr)
        return 2
    try:
        lic = current_license()
    except LicenseError:
        lic = None
    w = max(len(r["spec"]) for r in rows)
    for r in rows:
        if r["tier"] == "free":
            tag = "free   "
        else:
            ok = tier_allows(lic, r["tier"])
            mark = "unlocked" if ok else "locked"
            tag = f"{r['tier']:<4} {mark:<8}"
        print(f"  {r['spec']:<{w}}  {tag}  {r['description']}")
    if any(r["tier"] != "free" for r in rows) and lic is None:
        print("\nPremium packs need a key: gauntly license activate <KEY>")
    return 0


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
