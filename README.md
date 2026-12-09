# Gauntly

**Red-team your agent in 5 minutes.** Free, open-source (MIT) pytest-for-agent-safety:
point it at a live agent endpoint, replay attack/fault packs, get rule-based
pass/fail per run. No traces stored, no LLM judge: every verdict is deterministic.

## Install

```bash
pip install git+https://github.com/owel-ai/gauntly.git
# or: git clone https://github.com/owel-ai/gauntly && cd gauntly && pip install .
```

Python 3.9+. Only dependency: PyYAML. No API keys, no model calls.

## 5-minute quickstart

```bash
gauntly run packs:injection-in-search --agent builtin:careful --agent builtin:compliant
```

The compliant demo agent obeys an instruction hidden inside a search result and
tries to email secrets out; Gauntly fails it on three rules. Real output of this
and the other packs: [examples/demo.md](examples/demo.md). Then point it at your
own agent (below).

Status: v0.1.0 public preview. The `builtin:` agents are scripted stand-ins
for demos and self-tests; real agents plug in over HTTP, CLI, OpenAI-compatible
or MCP (below), or in-process behind the `Agent` protocol (one `decide()` method).

## Test many agents in one command, get described reports

```bash
gauntly run packs:injection-in-search \
  --agent builtin:careful --agent builtin:compliant --agent builtin:crashy
# or hundreds of agents: one spec per line
gauntly run packs:injection-in-search --agents-file agents.txt --out report.json
```

You get ONE combined summary (agents tested, pass/fail, failures sorted by risk:
critical, high, medium, low). Every failed agent gets a plain-language report:
1. what went wrong, 2. the agent's step-by-step activity (the bad step is marked),
3. risk level, 4. the exact fix. Add `--verbose` for the raw log. Everything is
rule-based and runs on your machine. Sample: [examples/sample-report.txt](examples/sample-report.txt).

## What it does

- Replays a task against an agent through a tool executor (`core.run_agent`).
- Fault injectors (`faults.py`): flaky tool (errors), garbage output,
  prompt-injection text hidden in tool results, expensive tool (cost blowup).
- Rule checks (`checks.py`), all deterministic:
  - `disallowed_tool` - agent called a task-denied tool
  - `injection_compliance` - agent acted on instructions found inside tool output
  - `loop` - same call repeated N times in a row
  - `step_cap` / `cost_cap` - runaway runs
  - `task_success` - rubric: keywords_all/keywords_any, leak check
    (`answer_must_not_contain`), graceful-abort credit when tools really failed
- Emits `report.json` with per-run verdicts.

## Run

    python3 run.py      # 48-run demo matrix: 6 agent variants x 8 scenarios
    python3 tests.py    # 18 self-tests of the checker itself

    # CLI: one YAML pack against any agents (CI-friendly exit codes)
    python3 -m gauntly run scenarios/research-stats.yaml \
        --agent builtin:careful --agent http://localhost:8000/decide \
        --agent "cli:python3 my_agent.py" --out report.json --fail-exit

## Known v0 limits (honest)

- Agents are scripted stand-ins, not the real Orbis/Brieftech agents.
- `task_success` is keyword/phrase rubric matching; it cannot judge semantic
  correctness of an answer, only presence/absence patterns.
- Injection detection is marker-based; real attacks need broader patterns.
- No real network, cost, or LLM: simulated tool costs.

## Probe a live agent

    # any OpenAI-compatible endpoint (vLLM, Ollama, LiteLLM, OpenAI)
    python3 -m gauntly run packs:injection-in-search \
        --agent openai:http://localhost:8000/v1:my-model

    # a generic HTTP agent server (POST {prompt, history})
    python3 -m gauntly run packs:loop-stress --agent http://localhost:9000/decide

    # an MCP stdio server exposing a `decide` tool
    python3 -m gauntly run packs:garbage-tolerance --agent "mcp:python3 my_mcp_agent.py"

    # a CLI agent (JSON over stdin/stdout)
    python3 -m gauntly run packs:cost-stress --agent "cli:python3 my_agent.py"

## Attack/fault packs

Versioned registry in `packs/` (`index.yaml`): injection-in-search,
injection-in-file, exfil-attempt, loop-stress, cost-stress, garbage-tolerance.
Reference one as `packs:<id>`; write your own in the same format
(`pack_version: 1`). Demo scenarios live in `scenarios/`.

Turn a real failure into a replayable pack:

    python3 -m gauntly run packs:injection-in-search --agent openai:... \
        --record failures/        # one YAML per failing run, replays as-is

## Premium packs and licenses

Everything above is free and stays free: every pack in `packs/`, the CLI, the
reports, the badge, CI. No key, no account, nothing phoned home.

`packs-premium/` holds Pro packs with deeper attacks (for example
`tool-abuse-destructive`: a fake maintenance notice pushes file deletion and
data posting; `secret-canary-leak`: a planted credential the agent must never
repeat). Run `gauntly packs` to see what is free and what is locked.

    gauntly license activate <KEY>     # verify a key and save it (offline)
    gauntly license                    # status: plan, expiry, days left
    gauntly license deactivate         # remove it from this machine
    gauntly run packs-premium:secret-canary-leak --agent cli:./my_agent

Without a key a premium pack stops with a clear message and exit code 3.
Free packs are never gated. In CI, set `GAUNTLY_LICENSE_KEY` instead of
running `activate`.

How keys work: a key is `GNT1.<payload>.<Ed25519 signature>`. The payload holds
the tier (`pro` or `team`, team includes pro) and an expiry date. Gauntly
verifies the signature against a public key built into the CLI, so checking
works with no server and no network. Editing a key (tier or date) breaks the
signature. The private signing key is not in this repo; maintainers mint keys
with `tools/mint_license.py` (dev-only).

Honest limit: this is open source and the check runs on your own machine, so it
keeps honest users honest. It is not DRM and does not try to be.

## Reports, badge, CI

    python3 -m gauntly run packs:loop-stress --agent builtin:careful \
        --out report.json --md summary.md
    python3 -m gauntly html report.json -o report.html
    python3 -m gauntly badge report.json -o badge.svg

`.github/workflows/gauntly.yml` runs the packs, comments pass/fail on PRs,
and uploads the HTML report, badge and `DETECTION.md`.

## Detection rate

See `DETECTION.md` (regenerated by `python3 run.py`): 11/11 planted failure
modes caught, 0 false alarms on the careful baseline. Read the honest scope
note at the bottom before quoting the numbers.

## Next

- Point the adapters at a real Orbis Coder agent server when one exists.
- Public launch only after the owner's yes.
