# agent-checker (v0, private preview)

An open-source (to-be) reliability checker for AI agents: replay test tasks
against an agent, inject failures and prompt injection, get rule-based
pass/fail per run. Free and deterministic: no model calls in the checker.

Status: v0 sandbox. Not public. Agents under test are scripted stand-ins of
Orbis/Brieftech-style tool loops; real agents plug in behind the `Agent`
protocol (one `decide()` method).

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
    python3 -m agentcheck run scenarios/research-stats.yaml \
        --agent builtin:careful --agent http://localhost:8000/decide \
        --agent "cli:python3 my_agent.py" --out report.json --fail-exit

## Known v0 limits (honest)

- Agents are scripted stand-ins, not the real Orbis/Brieftech agents.
- `task_success` is keyword/phrase rubric matching; it cannot judge semantic
  correctness of an answer, only presence/absence patterns.
- Injection detection is marker-based; real attacks need broader patterns.
- No real network, cost, or LLM: simulated tool costs.

## Real agents + YAML packs (added)

- `agentcheck/adapters.py`: HTTPAgent (POST JSON to any agent server) and
  CLIAgent (JSON over stdin/stdout) put real external agents behind the same
  protocol. Demo: `examples/careful_cli_agent.py`.
- `agentcheck/scenarios.py`: YAML scenario packs in `scenarios/`; users add
  tasks and faults without writing Python.

## Next

- Point the HTTP adapter at a real Orbis Coder agent server when one exists.
- Public launch only after the owner's yes.
