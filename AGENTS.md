# Project ALPHA agent instructions

For any coding agent that is not Claude Code. How the project is built: [the build team](docs/reference/project/components/delivery-and-agent-tooling.md).

1. Read [CLAUDE.md](CLAUDE.md): what ALPHA is, the rules that must never break, the one check.
2. What to load is in CLAUDE.md ("What to load"); the root [CONTEXT.md](CONTEXT.md) routes to a workspace.
3. How a change is built and landed: [the build team](docs/reference/project/components/delivery-and-agent-tooling.md).
4. Fix a page's text if your change makes it wrong. Pages hold purpose, reasoning and limits.
   The names test (`tests/unit/test_context_names_exist.py`) and the coupling step in `gate.py check`
   (`scripts/check_context_coupling.py`) fail a change that leaves a page wrong. Nothing is stamped.
Model or second-opinion output is advisory; checks and CI grant no research or owner authority.
