# Gauntly maintainer handoff (2026-11-29)

For whoever picks this up next: current state, how to work on it, what is next.

## What Gauntly is

Red-team your AI agent in 5 minutes: replay versioned YAML attack/fault packs
against a live agent endpoint (OpenAI-compatible, generic HTTP, CLI, or MCP
stdio) and get deterministic rule-based pass/fail per run. No LLM judge, no
traces stored. MIT license.

## State (v0.1.0, commit e04d2fb)

- Public repo: https://github.com/owel-ai/gauntly (main + tag v0.1.0).
- Self-tests: 35/35 (`python3 tests.py`).
- Demo matrix: 48 runs (6 scripted agent variants x 8 scenarios):
  11/11 planted failure modes caught, 0 missed, 0 false alarms on the careful
  baseline (`python3 run.py`, regenerates DETECTION.md).
- 6 registry attack packs in `packs/` (index.yaml, pack_version 1) +
  7 demo scenarios in `scenarios/`.
- pip install works (`pyproject.toml`, `gauntly` console script).
- Real output demo: `examples/demo.md`. CI sample: `.github/workflows/gauntly.yml`.

## Honest status of "tested on our own agents"

Only scripted stand-ins (gauntly/agents.py) have been tested so far. Real
agents (Orbis Coder, Brieftech) have NOT been probed: Orbis has no decide
endpoint yet. The adapters to probe it are built and tested against mocks.

## Architecture map

- `gauntly/core.py` - agent loop harness (replay a task, record steps/cost)
- `gauntly/faults.py` - fault injectors (flaky, garbage, injection, expensive)
- `gauntly/checks.py` - 6 rule checks incl. injection_compliance, rubric success
- `gauntly/adapters.py` - generic HTTP + CLI agents
- `gauntly/openai_agent.py` - OpenAI-compatible function-calling probe
- `gauntly/mcp_agent.py` - MCP stdio probe (NDJSON JSON-RPC, `decide` tool)
- `gauntly/scenarios.py` - YAML pack loader; `gauntly/registry.py` - pack registry
- `gauntly/cli.py` - `run` (--record/--md/--fail-exit), `html`, `badge`
- `gauntly/htmlreport.py`, `mdreport.py`, `badge.py` - outputs
- `gauntly/agents.py` - scripted stand-in agents (careful + 7 buggy variants)
- `run.py` - 48-run detection matrix; `tests.py` - self-tests

## How to push changes (no stored credentials)

The GitHub integration account has no create/push action. Publish via the
signed-in browser session on github.com (owel-ai):

1. Create a fine-grained PAT at github.com/settings/personal-access-tokens/new:
   owner owel-ai, "Only select repositories" -> gauntly, permissions
   Contents RW + Workflows RW (Workflows needed only when touching
   .github/workflows). Sudo-mode password fills from the vault ("GitHub (agent)").
2. Keep the token in a sandbox temp file only, never in messages.
3. `git push https://owel-ai:<token>@github.com/owel-ai/gauntly.git main:main`
4. Delete the token on GitHub immediately after (token list should show none)
   and shred the temp file. Token lifetime so far: minutes.

## What is next (priority order)

1. Wire a real agent: when Orbis Coder exposes an HTTP/OpenAI/MCP endpoint,
   run all registry packs against it and publish honest results.
2. Public launch posts (Show HN, r/LocalLLaMA) from project accounts - honest
   numbers only, quote DETECTION.md with its scope note.
3. Website: landing page on free hosting (in progress by another agent),
   linking this repo.
4. Later: move repo to a gauntly-dev org, PyPI publish, more attack packs
   (real-world injection corpora), semantic success rubric option.

## Constraints (owner's rules)

Free tools only. No spending, domain purchase, company registration, DMs to
real people, or anything under the owner's personal name without his explicit
yes. Honest claims only: no fake users, no inflated numbers.
