"""Shields-style SVG badge from a report: 'agentcheck | 11/12 passed'."""
from __future__ import annotations

import json


def render_badge(passed: int, total: int) -> str:
    label = "agentcheck"
    value = f"{passed}/{total} passed"
    color = "#17753c" if passed == total else "#b42318"
    lw = 70 + 6 * max(0, len(label) - 10)
    vw = 70 + 7 * len(value)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{lw + vw}" height="20" role="img" aria-label="{label}: {value}">
<linearGradient id="s" x2="0" y2="100%"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient>
<clipPath id="r"><rect width="{lw + vw}" height="20" rx="3" fill="#fff"/></clipPath>
<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#555"/><rect x="{lw}" width="{vw}" height="20" fill="{color}"/><rect width="{lw + vw}" height="20" fill="url(#s)"/></g>
<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,sans-serif" font-size="11">
<text x="{lw / 2}" y="14">{label}</text><text x="{lw + vw / 2}" y="14">{value}</text>
</g></svg>"""


def badge_from_report(report_json_path: str, out_path: str) -> tuple[int, int]:
    with open(report_json_path) as f:
        results = json.load(f)
    total = len(results)
    passed = sum(1 for r in results if r.get("passed"))
    with open(out_path, "w") as f:
        f.write(render_badge(passed, total))
    return passed, total
