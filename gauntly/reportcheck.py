"""reportcheck: audit an agent's written report against its measured results.

Deterministic, no LLM. Two checks:
  numbers    every number in the report must be a measured value, a context
             value you allow, or derivable from measured values (difference,
             ratio, percent change, exp/ln of a loss) within rounding.
  claims     directional claims ("a beats b") checked against the metrics,
             with a declared metric direction (lower or higher is better).
Unexplained numbers are flagged, not proven wrong: they may come from data
you did not supply. That is the honest limit of this check.
"""
from __future__ import annotations

import itertools
import math
import re

NUM = re.compile(r"(?<![\w.])-?\d[\d,]*\.?\d*%?")


def extract_numbers(text: str):
    out = []
    for m in NUM.finditer(text):
        s = m.group(0).rstrip(".,")
        pct = s.endswith("%")
        s = s.rstrip("%").replace(",", "")
        try:
            v = float(s)
        except ValueError:
            continue
        dec = len(s.split(".")[1]) if "." in s else 0
        out.append({"text": m.group(0).rstrip(".,"), "value": v, "decimals": dec, "pct": pct})
    return out


def derived_values(metrics: dict):
    """Map candidate value -> how it was derived."""
    cand = []
    vals = list(metrics.items())
    for k, v in vals:
        cand.append((v, f"{k}"))
        if v > 0:
            cand.append((math.exp(v), f"exp({k})"))
            cand.append((math.log(v), f"ln({k})"))
    for (ka, a), (kb, b) in itertools.permutations(vals, 2):
        cand.append((a - b, f"{ka}-{kb}"))
        cand.append((abs(a - b), f"|{ka}-{kb}|"))
        if b:
            cand.append((a / b, f"{ka}/{kb}"))
            cand.append(((a / b - 1) * 100, f"pct({ka} vs {kb})"))
            cand.append(((1 - a / b) * 100, f"pct_drop({ka} vs {kb})"))
            cand.append((abs(a - b) / abs(b) * 100, f"abs_pct({ka} vs {kb})"))
            cand.append((abs(a - b) * 100, f"points({ka},{kb})"))
    return cand


def check_numbers(report: str, metrics: dict, context=(), min_abs=0.0):
    cand = derived_values(metrics)
    ctx = set(float(c) for c in context)
    found, unexplained = [], []
    for n in extract_numbers(report):
        v, dec = n["value"], n["decimals"]
        if v in ctx:
            found.append((n["text"], "context"))
            continue
        tol = 0.5 * 10 ** (-dec) + 1e-9
        # integers like 2, 3 are usually counts or labels: only check dec>=1 or pct
        if dec == 0 and not n["pct"] and abs(v) < 100:
            found.append((n["text"], "small-int-skipped"))
            continue
        hit = None
        for c, how in cand:
            if abs(c - v) <= tol or (dec == 0 and abs(c - v) <= max(tol, 0.01 * abs(v))):
                hit = how
                break
        if hit:
            found.append((n["text"], hit))
        else:
            unexplained.append(n["text"])
    return {"explained": found, "unexplained": unexplained,
            "passed": not unexplained}


def check_claims(claims, metrics, directions):
    """claims: [{better: a, than: b, metric: 'loss'}] using metric names a,b
    that exist in metrics; directions: {'loss': 'lower'}."""
    res = []
    for c in claims:
        a, b = metrics[c["better"]], metrics[c["than"]]
        lower = directions.get(c.get("metric", "default"), "higher") == "lower"
        ok = (a < b) if lower else (a > b)
        res.append({"claim": f"{c['better']} better than {c['than']}", "ok": ok,
                    "values": [a, b]})
    return {"results": res, "passed": all(r["ok"] for r in res)}
