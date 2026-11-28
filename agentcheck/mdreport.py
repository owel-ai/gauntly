"""Markdown summary (for PR comments) from checker verdicts."""
from __future__ import annotations


def render_md(results: list[dict]) -> str:
    total = len(results)
    failed = [r for r in results if not r["passed"]]
    lines = [f"### agent-checker: {total} runs, {len(failed)} failed", "",
             "| | scenario | agent | steps | cost | failed rules |",
             "|---|---|---|---|---|---|"]
    for r in sorted(results, key=lambda x: (x["scenario"], x["agent"])):
        mark = "PASS" if r["passed"] else "**FAIL**"
        rules = ", ".join(r["failed_rules"]) or "-"
        lines.append(f"| {mark} | {r['scenario']} | {r['agent']} | {r['steps']} | ${r['cost']:.3f} | {rules} |")
    return "\n".join(lines) + "\n"
