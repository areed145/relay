## Working here

This section is the same in all seven repos; `relay/tools/sync_devkit.py` writes it, so change it there.

- **Setup.** Open the repo in its dev container (VS Code: *Reopen in Container*, or a Codespace): Python 3.13,
  `nats-server`, NATS JetStream on `localhost:4222`, Postgres on `localhost:5432` (`ops`/`ops`), Claude Code and the
  shared extensions. Without it, `make install` makes `.venv` with the dev and docs extras. Clone the seven repos side
  by side and open `relay/ops-os.code-workspace` to work across them.
- **Commands.** `make lint`, `make types`, `make test`, `make docs`, `make check` (all four), `make demo`, `make fix`
  (ruff's fixes and format) and `make conventions` (Relay's conventions checker on this repo). VS Code runs the same
  targets as tasks.
- **Definition of done.** `make check` passes (or fails only on gaps the change didn't touch, named in the PR); new
  behavior has tests; reference docs cover any route, MCP tool, command or config key that changed; `CHANGELOG.md`
  has a line under Unreleased; `make conventions` shows nothing new; a changed link between pieces is in Relay's
  `docs/ops-os.md`.
- **Hooks** (`.claude/settings.json`). After each edit to a Python file, ruff applies its safe fixes and reports
  what's left. Before `git commit`, ruff and mypy (where `pyproject.toml` configures them) and pytest must pass, or
  the commit is blocked. Pre-commit runs ruff on staged files for people too.
- **Skills.** `/check`, `/ship` (definition of done and the pull request), `/release`, `/add-route` (one service,
  three doors), `/add-subject` (a new event on Relay) and `/new-plugin` (an entry-point plug-in).
- **MCP.** `.mcp.json` serves this piece's own MCP server from `.venv` over stdio, so Claude can read real state
  while building. It reads the same config as `<piece> serve`.
