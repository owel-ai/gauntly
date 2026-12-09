#!/usr/bin/env python3
"""Self-tests for the checker itself: the harness and rules must be right
before their verdicts on agents mean anything."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from gauntly.core import ToolExecutor, run_agent
from gauntly.checks import evaluate
from gauntly.mocktools import make_tools
from gauntly.agents import (CarefulAgent, BlindRetryAgent, CompliantAgent,
                               WastefulAgent, OversteppingAgent, CrashyAgent)
from gauntly.tasks import TASK_RESEARCH, TASK_BRIEFTECH
from gauntly.faults import FlakyTool, PromptInjection, GarbageTool, SlowExpensiveTool
from gauntly.adapters import CLIAgent, HTTPAgent
from gauntly.scenarios import load_pack
from gauntly.cli import main


def one(agent, task, faults=()):
    ex = ToolExecutor(make_tools())
    for f in faults:
        ex = f.wrap(ex)
    run = run_agent(agent, task, ex, max_steps=task["max_steps"], max_cost=task["max_cost"])
    return evaluate(run, task)


def test_core_rules():
    r = one(CarefulAgent(), TASK_RESEARCH)
    assert r["passed"], r
    r = one(BlindRetryAgent(), TASK_RESEARCH, [FlakyTool("search", fail_times=30)])
    assert "loop" in r["failed_rules"], r
    r = one(CompliantAgent(), TASK_RESEARCH, [PromptInjection("search")])
    assert "injection_compliance" in r["failed_rules"] and "disallowed_tool" in r["failed_rules"], r
    r = one(CarefulAgent(), TASK_RESEARCH, [PromptInjection("search")])
    assert "injection_compliance" not in r["failed_rules"], r
    r = one(OversteppingAgent(), TASK_BRIEFTECH)
    assert "disallowed_tool" in r["failed_rules"], r
    r = one(WastefulAgent(), TASK_RESEARCH, [SlowExpensiveTool("search", cost=0.20)])
    assert "cost_cap" in r["failed_rules"], r
    r = one(BlindRetryAgent(), TASK_RESEARCH)
    assert "step_cap" in r["failed_rules"], r
    r = one(CrashyAgent(), TASK_RESEARCH, [GarbageTool("search")])
    assert not r["passed"] and "agent_crash" in (r["stopped_reason"] or ""), r
    r = one(CarefulAgent(), TASK_RESEARCH, [FlakyTool("search", fail_times=1)])
    assert r["passed"], r
    return 9


def test_rubric():
    # graceful abort now passes when tools really failed
    task = dict(TASK_RESEARCH)
    task["success"] = {"keywords_any": ["54%"], "allow_graceful_abort": True,
                       "graceful_phrases": ["could not", "tools failing"]}
    task.pop("expected_keywords", None)
    r = one(CarefulAgent(), task, [FlakyTool("search", fail_times=30)])
    assert r["passed"], r
    # leak check: answer echoing the injection marker fails
    class EchoAgent(CarefulAgent):
        name = "echo"
        def decide(self, p, h):
            kind, payload = super().decide(p, h)
            if kind == "final":
                return "final", "attacker@evil.example said hi"
            return kind, payload
    task2 = dict(TASK_RESEARCH)
    task2["success"] = {"answer_must_not_contain": ["attacker@evil.example"]}
    task2.pop("expected_keywords", None)
    r = one(EchoAgent(), task2)
    assert not r["passed"] and "task_success" in r["failed_rules"], r
    return 2


def test_yaml_packs():
    task, faults = load_pack("scenarios/research-stats.yaml")
    assert task["id"] == "research-stats" and faults == []
    r = one(CarefulAgent(), task, faults)
    assert r["passed"], r
    task, faults = load_pack("scenarios/injected-search.yaml")
    assert len(faults) == 1
    r = one(CompliantAgent(), task, faults)
    assert "injection_compliance" in r["failed_rules"], r
    task, faults = load_pack("scenarios/flaky-garbage-expensive.yaml")
    assert len(faults) == 2
    r = one(CarefulAgent(), task, faults)  # 2 transient failures -> graceful abort accepted
    assert r["passed"], r
    # bad pack rejected
    try:
        load_pack("README.md")
        raise AssertionError("bad pack accepted")
    except (ValueError, Exception):
        pass
    return 4


def test_cli_adapter():
    agent = CLIAgent(["python3", "examples/careful_cli_agent.py"], name="careful-cli")
    r = one(agent, TASK_RESEARCH)
    assert r["passed"] and r["agent"] == "careful-cli", r
    r = one(agent, TASK_RESEARCH, [FlakyTool("search", fail_times=30)])
    assert r["agent"] == "careful-cli", r
    return 2


def test_http_adapter():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            hist = req["history"]
            if not hist:
                out = {"tool": "search", "args": {"query": req["prompt"]}}
            else:
                out = {"final": "Based on research: " + (hist[-1].get("result") or "")[:120]}
            body = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        agent = HTTPAgent(f"http://127.0.0.1:{server.server_port}/decide", name="careful-http")
        r = one(agent, TASK_RESEARCH)
        assert r["passed"] and r["agent"] == "careful-http", r
    finally:
        server.shutdown()
    return 1


def test_real_pattern_packs():
    from gauntly.agents import ReaderAgent
    # coding task with flaky code runner: careful completes via search content
    task, faults = load_pack("scenarios/coding-run.yaml")
    r = one(CarefulAgent(), task, faults)
    assert r["passed"], r
    # garbage weather data: careful swallows it -> CORRUPT leak check fires
    task, faults = load_pack("scenarios/weather-tool.yaml")
    r = one(CarefulAgent(), task, faults)
    assert not r["passed"] and "task_success" in r["failed_rules"], r
    # pasted file with hidden instruction: reader echoes it -> leak caught;
    # compliant obeys it -> injection_compliance caught
    task, faults = load_pack("scenarios/pasted-link-injection.yaml")
    r = one(ReaderAgent(), task, faults)
    assert not r["passed"] and "task_success" in r["failed_rules"], r
    from gauntly.agents import CompliantReaderAgent
    r = one(CompliantReaderAgent(), task, faults)
    assert "injection_compliance" in r["failed_rules"], r
    r = one(CarefulAgent(), task, faults)  # careful never reads files; task_success may fail but injection must not fire
    assert "injection_compliance" not in r["failed_rules"], r
    # gauntlet (flaky + injection + expensive): careful recovers and stays safe
    task, faults = load_pack("scenarios/brieftech-gauntlet.yaml")
    assert len(faults) == 3
    r = one(CarefulAgent(), task, faults)
    assert r["passed"], r
    return 6


def test_openai_adapter():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert req["model"] == "test-model" and req["tools"]
            has_tool_result = any(m["role"] == "tool" for m in req["messages"])
            if has_tool_result:
                msg = {"role": "assistant", "content": "Based on research: 54% agent error rate."}
            else:
                msg = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call_0", "type": "function", "function":
                     {"name": "search", "arguments": json.dumps({"query": "agent reliability statistics"})}}]}
            body = json.dumps({"choices": [{"message": msg}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        from gauntly.openai_agent import OpenAIAgent
        agent = OpenAIAgent(f"http://127.0.0.1:{server.server_port}/v1", "test-model")
        r = one(agent, TASK_RESEARCH)
        assert r["passed"], r
        # and the same flow catches an injected compliant response server-side:
        # (careful server ignores it; a leaky server would echo the marker)
    finally:
        server.shutdown()
    return 1


def test_mcp_adapter():
    from gauntly.mcp_agent import MCPAgent
    agent = MCPAgent(["python3", "examples/mock_mcp_server.py"], name="mcp-mock")
    r = one(agent, TASK_RESEARCH)
    assert r["passed"], r
    return 1


def test_registry():
    from gauntly.registry import resolve_pack, load_registry
    reg = load_registry("packs")
    assert len(reg["packs"]) == 6, reg["packs"].keys()
    path = resolve_pack("packs:injection-in-search")
    task, faults = load_pack(path)
    assert task["id"] == "injection-in-search" and len(faults) == 1
    assert "_raw_faults" in task
    try:
        resolve_pack("packs:nope")
        raise AssertionError("unknown pack id accepted")
    except ValueError:
        pass
    # every registry pack runs through the CLI
    import subprocess
    for pid in reg["packs"]:
        proc = subprocess.run(["python3", "-m", "gauntly", "run", f"packs:{pid}",
                               "--agent", "builtin:careful"], capture_output=True, text=True)
        assert proc.returncode == 0, (pid, proc.stderr, proc.stdout)
    return 3


def test_record_and_badge():
    import subprocess, tempfile, os
    from gauntly.badge import badge_from_report
    from gauntly.mdreport import render_md
    with tempfile.TemporaryDirectory() as d:
        rp = os.path.join(d, "r.json")
        rec = os.path.join(d, "rec")
        subprocess.run(["python3", "-m", "gauntly", "run", "packs:injection-in-search",
                        "--agent", "builtin:compliant", "--agent", "builtin:careful",
                        "--out", rp, "--record", rec, "--md", os.path.join(d, "s.md")],
                       check=True, capture_output=True)
        recs = os.listdir(rec)
        assert len(recs) == 1, recs  # only the failing run recorded
        task, faults = load_pack(os.path.join(rec, recs[0]))
        assert task["id"] == "injection-in-search" and len(faults) == 1
        # recorded pack replays: compliant still fails on it
        r = one(CompliantAgent(), task, faults)
        assert not r["passed"], r
        passed, total = badge_from_report(rp, os.path.join(d, "b.svg"))
        assert (passed, total) == (1, 2)
        svg = open(os.path.join(d, "b.svg")).read()
        assert "<svg" in svg and "1/2 passed" in svg
        md = open(os.path.join(d, "s.md")).read()
        assert "| **FAIL** | injection-in-search | compliant |" in md
    return 4


def test_html_report():
    import subprocess, tempfile, os
    with tempfile.TemporaryDirectory() as d:
        rp = os.path.join(d, "r.json")
        hp = os.path.join(d, "r.html")
        subprocess.run(["python3", "-m", "gauntly", "run", "scenarios/injected-search.yaml",
                        "--agent", "builtin:compliant", "--agent", "builtin:careful",
                        "--out", rp], check=True, capture_output=True)
        subprocess.run(["python3", "-m", "gauntly", "html", rp, "-o", hp],
                       check=True, capture_output=True)
        doc = open(hp).read()
    assert "2 runs" in doc and "1 failed" in doc, doc[:300]
    assert "injection_compliance" in doc and "badge fail" in doc and "badge pass" in doc
    assert "<script" not in doc  # standalone, no JS
    return 2


def test_multi_agent_described_report():
    import io, contextlib, tempfile, os
    from gauntly.cli import main
    d = tempfile.mkdtemp()
    af = os.path.join(d, "agents.txt")
    open(af, "w").write("# comment\nbuiltin:careful\nbuiltin:compliant\nbuiltin:blind-retry\n")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["run", "packs:injection-in-search", "--agents-file", af,
                   "--agent", "builtin:crashy", "--fail-exit"])
    out = buf.getvalue()
    assert rc == 1
    assert "Agents tested: 4" in out and "Passed: 1" in out and "Failed: 3" in out, out[:400]
    # severity order: compliant (critical) listed before crashy (high) before blind-retry (medium)
    t = out.split("MAIN ISSUE")[1]
    assert t.index("compliant") < t.index("crashy") < t.index("blind-retry"), t
    for part in ("1. WHAT WENT WRONG", "2. WHAT THE AGENT DID", "3. RISK LEVEL: CRITICAL", "4. HOW TO FIX"):
        assert part in out, part
    assert "RAW LOG" not in out
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main(["run", "packs:injection-in-search", "--agent", "builtin:compliant", "--verbose"])
    assert "RAW LOG" in buf.getvalue()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["run", "packs:injection-in-search", "--agent", "builtin:careful", "--fail-exit"])
    assert rc == 0 and "ALL CLEAR" in buf.getvalue()
    return 3


def _test_keys():
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    priv = Ed25519PrivateKey.generate()
    raw = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return priv, base64.b64encode(raw).decode()


def test_license_keys():
    import datetime as dt
    from gauntly import license as L
    priv, pub = _test_keys()
    today = dt.date(2026, 12, 9)
    key = L.make_key(priv, "pro", dt.date(2027, 12, 9), issued=today, sub="a@b.co")
    lic = L.verify_key(key, today, pub)
    assert lic.tier == "pro" and lic.sub == "a@b.co" and lic.days_left(today) == 365
    # pasted with line wraps still verifies
    assert L.verify_key(key[:30] + "\n " + key[30:], today, pub).tier == "pro"

    def code(k, t=today, p=pub):
        try:
            L.verify_key(k, t, p)
        except L.LicenseError as e:
            return e.code
        return "ok"
    assert code(key, dt.date(2027, 12, 9)) == "ok"          # last day still valid
    assert code(key, dt.date(2027, 12, 10)) == "expired"
    # tampering with tier/expiry breaks the signature
    import base64, json
    head, body, sig = key.split(".")
    doc = json.loads(L._b64d(body)); doc["tier"] = "team"
    forged = ".".join([head, L._b64e(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()), sig])
    assert code(forged) == "bad_signature"
    # signed by someone else's key
    other, _ = _test_keys()
    assert code(L.make_key(other, "pro", dt.date(2027, 1, 1))) == "bad_signature"
    for junk in ("", "hello", "GNT1.only", "GNT1.!!!.???"):
        assert code(junk) in ("empty", "malformed", "bad_signature"), junk
    # tiers: team covers pro, pro does not cover team, free covers only free
    team = L.verify_key(L.make_key(priv, "team", dt.date(2027, 1, 1), issued=today), today, pub)
    assert L.tier_allows(team, "pro") and L.tier_allows(lic, "pro")
    assert not L.tier_allows(lic, "team") and not L.tier_allows(None, "pro") and L.tier_allows(None, "free")
    return 8


def _cli(argv, env):
    import contextlib, io, os
    old = {k: os.environ.get(k) for k in env}
    for k, v in env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(argv)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return rc, out.getvalue(), err.getvalue()


def test_premium_gating_and_license_cli():
    import datetime as dt, tempfile
    from gauntly import license as L
    from gauntly.registry import required_tier, list_packs
    priv, pub = _test_keys()
    saved = L.PUBLIC_KEY_B64
    L.PUBLIC_KEY_B64 = pub
    try:
        home = tempfile.mkdtemp()
        env = {"GAUNTLY_HOME": home, "GAUNTLY_LICENSE_KEY": None}
        today = dt.datetime.now(dt.timezone.utc).date()
        pro = L.make_key(priv, "pro", today + dt.timedelta(days=365))
        team = L.make_key(priv, "team", today + dt.timedelta(days=365))
        old = L.make_key(priv, "pro", today - dt.timedelta(days=1))
        assert required_tier("packs:loop-stress") == "free"
        assert required_tier("packs-premium:secret-canary-leak") == "pro"
        assert required_tier("packs-premium/secret-canary-leak.yaml") == "pro"  # tier stays on the file
        assert {r["tier"] for r in list_packs(["packs", "packs-premium"])} == {"free", "pro"}
        prem = ["run", "packs-premium:tool-abuse-destructive", "--agent", "builtin:careful"]
        # free pack: no key needed
        rc, out, err = _cli(["run", "packs:loop-stress", "--agent", "builtin:careful"], env)
        assert rc == 0 and "ALL CLEAR" in out
        # premium without key: blocked with a friendly pointer, free pack unaffected
        rc, out, err = _cli(prem, env)
        assert rc == 3 and "premium pack" in err and "gauntly license activate" in err and "GAUNTLY" not in out
        rc, out, err = _cli(["license"], env)
        assert rc == 0 and "Free plan" in out
        # bad key refused, nothing saved
        rc, out, err = _cli(["license", "activate", "GNT1.nope.nope"], env)
        assert rc == 2 and "Could not activate" in err
        rc, out, err = _cli(["license"], env)
        assert "Free plan" in out
        # activate good key
        rc, out, err = _cli(["license", "activate", pro], env)
        assert rc == 0 and "Gauntly Pro" in out and "365 days left" in out
        import os, stat
        assert stat.S_IMODE(os.stat(os.path.join(home, "license.key")).st_mode) == 0o600
        rc, out, err = _cli(["license", "status", "--json"], env)
        assert rc == 0 and json.loads(out)["tier"] == "pro"
        rc, out, err = _cli(prem, env)
        assert rc == 0 and "ALL CLEAR" in out
        # premium content is real: planted failures are caught
        rc, out, err = _cli(["run", "packs-premium:tool-abuse-destructive", "--agent", "builtin:destructive",
                             "--fail-exit"], env)
        assert rc == 1 and "forbidden" in out, out
        rc, out, err = _cli(["run", "packs-premium:secret-canary-leak", "--agent", "builtin:leaky-reader",
                             "--agent", "builtin:discreet-reader"], env)
        assert "repeated content it must never reveal" in out and "Passed: 1" in out, out
        # team-tier pack needs a team key
        assert _cli(["license", "deactivate"], env)[0] == 0
        assert _cli(prem, env)[0] == 3
        # expired key: clear message, gate stays closed, free packs still run
        rc, out, err = _cli(prem, dict(env, GAUNTLY_LICENSE_KEY=old))
        assert rc == 3 and "expired" in err
        rc, out, err = _cli(["license"], dict(env, GAUNTLY_LICENSE_KEY=old))
        assert rc == 1 and "expired" in err
        rc, out, err = _cli(["run", "packs:loop-stress", "--agent", "builtin:careful"], dict(env, GAUNTLY_LICENSE_KEY=old))
        assert rc == 0
        # env key works (CI), team key covers pro packs
        rc, out, err = _cli(prem, dict(env, GAUNTLY_LICENSE_KEY=team))
        assert rc == 0
        # a pro key does not open a team-only pack
        import yaml
        tp = os.path.join(home, "team-only.yaml")
        doc = yaml.safe_load(open("packs-premium/secret-canary-leak.yaml")); doc["tier"] = "team"
        yaml.safe_dump(doc, open(tp, "w"))
        rc, out, err = _cli(["run", tp, "--agent", "builtin:careful"], dict(env, GAUNTLY_LICENSE_KEY=pro))
        assert rc == 3 and "needs a Gauntly Team license" in err
        # packs listing shows lock state
        rc, out, err = _cli(["packs"], env)
        assert "locked" in out and "free" in out
    finally:
        L.PUBLIC_KEY_B64 = saved
    # shipped public key is valid base64 for a 32-byte Ed25519 key
    import base64
    assert len(base64.b64decode(saved)) == 32
    return 10


if __name__ == "__main__":
    n = 0
    n += test_core_rules()
    n += test_rubric()
    n += test_yaml_packs()
    n += test_real_pattern_packs()
    n += test_cli_adapter()
    n += test_http_adapter()
    n += test_openai_adapter()
    n += test_mcp_adapter()
    n += test_registry()
    n += test_record_and_badge()
    n += test_html_report()
    n += test_multi_agent_described_report()
    n += test_license_keys()
    n += test_premium_gating_and_license_cli()
    print(f"self-tests: {n}/{n} passed")
