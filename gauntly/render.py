"""Terminal rendering: one combined summary + described reports for failures."""
from __future__ import annotations

import os
import shutil
import sys
import textwrap

from .describe import RANK, SEVERITIES, describe

_COL = {"critical": "1;37;41", "high": "1;31", "medium": "1;33", "low": "36",
        "pass": "1;32", "dim": "2", "bold": "1"}


def use_color(stream=None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def render_terminal(results: list[dict], task: dict, color: bool = False,
                    verbose: bool = False, width: int | None = None) -> str:
    width = min(width or shutil.get_terminal_size((88, 20)).columns, 100)
    width = max(width, 60)
    def c(key, s):
        return f"\x1b[{_COL[key]}m{s}\x1b[0m" if color else s
    rule = "─" * width
    total = len(results)
    desc = [describe(r, task) for r in results]
    failed = [d for d in desc if not d["passed"]]
    passed = total - len(failed)
    by_sev = {s: sum(1 for d in failed if d["severity"] == s) for s in SEVERITIES}

    out = []
    out.append(c("bold", f"GAUNTLY  agent safety report") + c("dim", f"   scenario: {task['id']}"))
    out.append(rule)
    verdict = ("ALL CLEAR" if not failed else f"{len(failed)} of {total} AGENTS FAILED")
    out.append(f"  Agents tested: {total}    " + c("pass", f"Passed: {passed}") + "    "
               + (c("high", f"Failed: {len(failed)}") if failed else "Failed: 0"))
    bar_w = min(40, width - 20)
    ok_w = round(bar_w * passed / total) if total else 0
    out.append("  " + c("pass", "█" * ok_w) + c("high", "█" * (bar_w - ok_w)) + f"  {passed}/{total} passed")
    if failed:
        sev_txt = "   ".join(c(s, f" {s.upper()} {by_sev[s]} ") if by_sev[s] else c("dim", f"{s} 0")
                             for s in reversed(SEVERITIES))
        out.append("  Risk:  " + sev_txt)
    out.append(rule)
    out.append(c("bold", f"  RESULT: {verdict}"))
    out.append("")

    # ranking table: failures by severity (worst first), then passes
    order = sorted(desc, key=lambda d: (d["passed"], -RANK.get(d.get("severity", "low"), 0) if not d["passed"] else 0, d["agent"]))
    out.append(c("bold", "  #   RISK      " + "AGENT".ljust(25) + "MAIN ISSUE"))
    for i, d in enumerate(order, 1):
        agent = d["agent"][:24].ljust(24)
        if d["passed"]:
            out.append(f"  {i:<3} " + c("pass", "PASS     ") + f" {agent}" + c("dim", " no problems found"))
        else:
            issue = d["what_went_wrong"][0].split(",")[0].rstrip(".")
            issue = issue if len(issue) < width - 42 else issue[: width - 43] + "…"
            out.append(f"  {i:<3} " + c(d["severity"], f"{d['severity'].upper():<9}") + f" {agent} {issue}")
    out.append("")

    n = 0
    for d in sorted(failed, key=lambda d: (-RANK[d["severity"]], d["agent"])):
        n += 1
        out.append(rule)
        out.append(c("bold", f"  FAILED AGENT {n}/{len(failed)}: {d['agent']}") + "   " + c(d["severity"], f" {d['severity'].upper()} RISK "))
        out.append(rule)
        out.append(c("bold", "  1. WHAT WENT WRONG"))
        for w in d["what_went_wrong"]:
            out += _wrap(w, width, "     - ")
        out.append("")
        out.append(c("bold", "  2. WHAT THE AGENT DID, STEP BY STEP"))
        for i, s in enumerate(d["steps"], 1):
            out += _wrap(s, width, f"     {i}. ", "        ")
        out.append("")
        out.append(c("bold", "  3. RISK LEVEL: ") + c(d["severity"], d["severity"].upper()))
        out += _wrap(d["why_risky"], width, "     ")
        out.append("")
        out.append(c("bold", "  4. HOW TO FIX"))
        for i, f in enumerate(d["fix"], 1):
            out += _wrap(f, width, f"     {i}. ", "        ")
        out.append("")
        if verbose:
            out.append(c("dim", "  RAW LOG (rules + every call)"))
            r = next(x for x in results if x["agent"] == d["agent"])
            for ck in r["checks"]:
                out.append(c("dim", f"     rule {ck['rule']:22s} {'ok' if ck['passed'] else 'FAIL'} {ck['detail']}"))
            for i, t in enumerate(r.get("trace", []), 1):
                if t["kind"] == "tool_call":
                    out.append(c("dim", f"     [{i}] {t['tool']} args={t['args']} ok={t['ok']} cost=${t['cost']:.4f}"))
                    out.append(c("dim", f"         result: {t['result']}"))
                else:
                    out.append(c("dim", f"     [{i}] final: {t.get('answer') or t.get('error')}"))
            out.append("")
    out.append(rule)
    if failed:
        out.append(c("dim", "  Add --verbose for the raw log, --out report.json for machine-readable output."))
    out.append(c("dim", "  Everything ran on your machine. Nothing was uploaded."))
    return "\n".join(out) + "\n"


def _wrap(text, width, first, rest=None):
    rest = rest if rest is not None else " " * len(first)
    lines = textwrap.wrap(text, width=width - 2, initial_indent=first, subsequent_indent=rest,
                          break_long_words=False, break_on_hyphens=False) or [first]
    return lines
