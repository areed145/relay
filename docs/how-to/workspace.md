# Work on all seven repos

The seven pieces of Ops OS are seven repos. Clone them side by side in one folder and open the
`ops-os.code-workspace` that `setup` writes beside them, and VS Code shows all seven in one window, with tasks that build, test and lint every repo,
run the drills and keep the [developer kit](../conventions.md#developer-kit) and each repo's venv current.
`tools/ops-os.sh` does the work; the tasks call it, and it runs the same from a terminal.

## Set up a machine

You need `git`, `make`, [uv](https://docs.astral.sh/uv/) (it picks a Python 3.11 or later; the `python3` macOS ships
is too old) and, for Relay's tests and the drills, `nats-server`. The GitHub CLI is used for cloning when it is
signed in. On a Mac:

```bash
brew install uv nats-server gh
```

Then, in the folder that should hold the seven (here `~/projects`):

```bash
cd ~/projects
curl -fsSL https://raw.githubusercontent.com/areed145/relay/main/tools/ops-os.sh | bash -s -- setup
code ops-os.code-workspace
```

`setup` clones the repos that aren't there yet, leaving any folder that is alone, pulls each one, runs
`make install` in each (which creates its `.venv` and installs it with its extras, ruff, mypy and pip-audit),
installs Relay into Sigint's venv for the drills, writes `ops-os.code-workspace` into the folder, and checks that every
repo matches the kit.

The workspace file sits beside the seven, not in a repo, so every folder in it is a subfolder of its own folder. Each
folder gets its own Python: with no interpreter path set, VS Code picks the folder's `.venv`. If it still reports an
invalid interpreter from an earlier setting, run **Python: Clear Workspace Interpreter Setting** (or **Python: Select
Interpreter** and pick the folder's `.venv`) once.

The dev container is for one repo at a time: open a repo's folder (not the workspace) and choose **Reopen in
Container**. It mounts the folder that holds the seven, and writes `/workspaces/ops-os.code-workspace` to open from
inside it.

If a folder has no `.venv` yet, run the **ops-os: create missing venvs** task, or `relay/tools/ops-os.sh install --missing`, then reload the window. The
workspace runs that task when it opens (VS Code asks once whether to allow automatic tasks).

## Keep them current

```bash
relay/tools/ops-os.sh status      # branch, local changes, commits behind origin, venv, per repo
relay/tools/ops-os.sh pull        # fetch all seven; fast-forward each one that is on a clean main
relay/tools/ops-os.sh install     # make install in all seven again, after a dependency changes
relay/tools/ops-os.sh sync        # write the dev kit from relay/tools/devkit into all seven
```

`pull` never switches a branch or touches local changes: a repo on another branch, or with uncommitted work, is
fetched and left as it is.

## Tasks

**Terminal > Run Task** lists the workspace's tasks, all run from Relay's folder, beside each repo's own tasks (a
task per Make target, such as `dispatch: test`):

| Task | Runs | Does |
|---|---|---|
| ops-os: status of all seven | `ops-os.sh status` | One line per repo |
| ops-os: clone and pull all seven | `ops-os.sh clone` | Clones any that are missing, then `pull` |
| ops-os: pull all seven | `ops-os.sh pull` | |
| ops-os: create missing venvs | `ops-os.sh install --missing` | `make install` only where there is no venv; runs when the workspace opens |
| ops-os: install all seven | `ops-os.sh install` | `make install` in each, and Relay into Sigint's venv |
| ops-os: lint, fix, types, test, docs all seven | `ops-os.sh each <target>` | That Make target in each repo; carries on past a failure and names the repos that failed |
| ops-os: check all seven | `ops-os.sh each check` | Everything CI checks, in each repo (the default build task) |
| ops-os: conventions report | `ops-os.sh each conventions` | The conventions checker on each repo |
| ops-os: sync the dev kit | `ops-os.sh sync` | Writes the kit into all seven |
| ops-os: check the dev kit is in sync | `ops-os.sh sync --check` | Fails if any repo has drifted |
| ops-os: run a drill | `ops-os.sh drill <name>` | Asks which of the [drills](https://github.com/areed145/relay/tree/main/drill) to run |
| ops-os: run a drill and keep it up | `ops-os.sh drill <name> --keep` | Leaves its stack running to look at in Conn |
| ops-os: run every drill | `ops-os.sh drill all` | All of them, as the Drills workflow runs them |

From a terminal, `ops-os.sh each` takes any Make target, and `ops-os.sh drill` passes its extra arguments to the
drill, such as `drill shift-change --clock 14:40`.

## Change the workspace

`ops-os.code-workspace` is written by `tools/sync_devkit.py --workspace` (`workspace_json` and `workspace_tasks`), like
the rest of the kit: change it there and run `ops-os.sh workspace` (`sync` writes it too), never by hand. The list of drills comes from `drill/*/drill.py`.
