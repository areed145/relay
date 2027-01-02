"""Write the shared developer kit into the seven Ops OS repos.

The kit is what makes the seven repos feel like one to a person in VS Code and to Claude Code: the dev container,
the VS Code settings, tasks and launch configs, the Makefile, pre-commit, Claude Code's hooks, skills and MCP
config, the Claude GitHub workflows, and the "Working here" section of CLAUDE.md. Its source is
``tools/devkit/``; the files in each repo are generated, so change them here and sync.

    python tools/sync_devkit.py ../lattice ../relay ../sigint ../dispatch ../helm ../seer ../conn
    python tools/sync_devkit.py --siblings            # the six repos cloned beside this one, and this one
    python tools/sync_devkit.py --siblings --check    # exit 1 if any repo has drifted from the kit
    python tools/sync_devkit.py --workspace           # ../ops-os.code-workspace, beside the seven

Files are rendered with ``{{piece}}``, ``{{Name}}``, ``{{port}}``, ``{{extras}}`` and ``{{mypy_paths}}`` from
``PIECES`` below. That table is the only per-piece knowledge here, and it is about how each repo is built, never
about a domain. ``{{nats}}`` is the NATS that ``release.py`` gives a site. Any other workflow of a repo that has a
``NATS_VERSION`` gets that version too, and is otherwise left alone.

A piece whose terminal console is served in the browser (``terminal`` in the table) also gets Relay's ``terminal.py`` and
``static/terminal.html``, which serve it, and ``switcher.py`` and ``links.py``, which go from it to another piece's, as they are.
All but Lattice get ``projects.py`` too, which shows one project at a time.
A piece that people sign in to (``sign_in``) gets ``id_token.py``, which checks a person's token, in the same way.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE / "devkit"
FILES = KIT / "files"
SECTION = KIT / "claude-section.md"
SECTION_HEADING = "## Working here"
WORKSPACE = "ops-os.code-workspace"
GITIGNORE = [".venv/", ".mypy_cache/", ".ruff_cache/", ".pytest_cache/", "site/", ".nats/", ".claude/settings.local.json"]
TERMINAL = ("terminal.py", "links.py", "switcher.py", "static/terminal.html")
PICKER = "projects.py"  # not Lattice's: its console picks a namespace, which it had first
SIGN_IN = "id_token.py"  # in tools/devkit/shared, not in the relay package: who someone is isn't Relay's to say
NATS = re.findall(r'^NATS = "([\d.]+)"', (HERE / "release.py").read_text(), re.M)[0]
NATS_LINE = re.compile(r"^( *NATS_VERSION: )v[\d.]+$", re.M)
EXECUTABLE = {".devcontainer/post-create.sh", ".claude/hooks/after-edit.sh", ".claude/hooks/before-commit.sh"}


@dataclass(frozen=True)
class Piece:
    name: str
    port: int
    extras: str = "dev,docs"
    mypy_paths: str = ""
    demo: bool = True
    tui: bool = False
    mcp: bool = True
    terminal: bool = True
    sign_in: bool = False

    @property
    def title(self) -> str:
        return self.name.capitalize()

    @property
    def types_paths(self) -> str:
        return self.mypy_paths or f"src/{self.name}"


PIECES = {
    p.name: p
    for p in [
        Piece("lattice", 8095, demo=False, tui=True, mcp=False),
        Piece("relay", 8096, extras="dev,docs,mcp", terminal=False, sign_in=True),  # it has the sources
        Piece(
            "sigint",
            8098,
            extras="service,mcp,tui,dev,docs",
            mypy_paths="src/sigint src/sigint_domains",
            demo=False,
            tui=True,
            sign_in=True,
        ),
        Piece("dispatch", 8100, sign_in=True),
        Piece("helm", 8102, sign_in=True),
        Piece("seer", 8104, sign_in=True),
        Piece("conn", 8090, demo=False, sign_in=True),
    ]
}


def render(text: str, p: Piece) -> str:
    values = {"piece": p.name, "Name": p.title, "port": str(p.port), "extras": p.extras, "mypy_paths": p.types_paths}
    values["nats"] = NATS
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], text)


def launch_json(p: Piece) -> str:
    def run(name: str, args: list[str]) -> dict[str, object]:
        return {
            "name": name,
            "type": "debugpy",
            "request": "launch",
            "program": "${workspaceFolder}/.venv/bin/" + p.name,
            "args": args,
            "console": "integratedTerminal",
            "justMyCode": False,
        }

    configs = [run(f"{p.name} serve", ["serve"])]
    if p.demo:
        configs.append(run(f"{p.name} demo", ["demo"]))
    if p.tui:
        configs.append(run(f"{p.name} console (Textual)", ["--no-splash"]))
    configs += [
        {
            "name": "pytest: this file",
            "type": "debugpy",
            "request": "launch",
            "module": "pytest",
            "args": ["-q", "${file}"],
            "console": "integratedTerminal",
            "justMyCode": False,
        },
        {"name": "attach (port 5678)", "type": "debugpy", "request": "attach", "connect": {"host": "localhost", "port": 5678}},
    ]
    header = "// Run and debug configs. Written by relay/tools/sync_devkit.py; change it there, not here.\n"
    return header + json.dumps({"version": "0.2.0", "configurations": configs}, indent=2) + "\n"


def mcp_json(p: Piece) -> str:
    servers: dict[str, object] = {}
    if p.mcp:
        servers[p.name] = {"type": "stdio", "command": "${CLAUDE_PROJECT_DIR:-.}/.venv/bin/" + p.name, "args": ["mcp"]}
    return json.dumps({"mcpServers": servers}, indent=2) + "\n"


def drills() -> list[str]:
    return sorted(d.parent.name for d in (HERE.parent / "drill").glob("*/drill.py"))


def workspace_tasks() -> list[dict[str, object]]:
    """The workspace's tasks: each one a line of ``tools/ops-os.sh``, run from Relay's folder."""

    def task(
        label: str, args: str, group: str | None = None, background: bool = False, on_open: bool = False
    ) -> dict[str, object]:
        t: dict[str, object] = {
            "label": f"ops-os: {label}",
            "type": "shell",
            "command": f"tools/ops-os.sh {args}",
            "options": {"cwd": "${workspaceFolder:relay}"},
            "problemMatcher": [],
        }
        if group:
            t["group"] = group
        if background:
            t["isBackground"] = True
        if on_open:
            t["runOptions"] = {"runOn": "folderOpen"}
        return t

    return [
        task("status of all seven", "status"),
        task("clone and pull all seven", "clone"),
        task("pull all seven", "pull"),
        task("create missing venvs", "install --missing", on_open=True),
        task("install all seven", "install"),
        task("lint all seven", "each lint"),
        task("fix all seven", "each fix"),
        task("types all seven", "each types"),
        task("test all seven", "each test", group="test"),
        task("docs all seven", "each docs"),
        task("check all seven", "each check", group="build"),
        task("conventions report", "each conventions"),
        task("sync the dev kit", "sync"),
        task("check the dev kit is in sync", "sync --check"),
        task("run a drill", "drill ${input:drill}"),
        task("run a drill and keep it up", "drill ${input:drill} --keep", background=True),
        task("run every drill", "drill all"),
    ]


def workspace_inputs() -> list[dict[str, object]]:
    return [{"id": "drill", "type": "pickString", "description": "Which drill (relay/drill/)", "options": drills()}]


def workspace_json() -> str:
    extensions = json.loads(_strip_comments((FILES / ".vscode/extensions.json").read_text()))["recommendations"]
    # Written to the folder that holds the seven, not into a repo: every folder is then a subfolder of the
    # workspace's own, and no repo's .devcontainer offers to reopen the whole workspace in a container.
    folders = [{"name": p.name, "path": p.name} for p in PIECES.values()]
    data = {
        "folders": folders,
        "settings": {
            "files.exclude": {"**/__pycache__": True, "**/.mypy_cache": True, "**/.ruff_cache": True, "**/.pytest_cache": True},
            "search.exclude": {"**/.venv": True, "**/site": True},
            "python.terminal.activateEnvironment": True,
        },
        "extensions": {"recommendations": extensions},
        "tasks": {"version": "2.0.0", "tasks": workspace_tasks(), "inputs": workspace_inputs()},
    }
    return json.dumps(data, indent=2) + "\n"


def _strip_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))


def claude_md(current: str) -> str:
    section = SECTION.read_text().rstrip() + "\n"
    pattern = re.compile(rf"^{re.escape(SECTION_HEADING)}\n.*?(?=^## |\Z)", re.M | re.S)
    if pattern.search(current):
        return pattern.sub(lambda _: section + "\n", current, count=1).rstrip() + "\n"
    return current.rstrip() + "\n\n" + section


def gitignore(current: str) -> str:
    have = {line.strip().strip("/") for line in current.splitlines()}  # "/site/" is the one at the top only, as in Relay
    missing = [line for line in GITIGNORE if line.strip("/") not in have]
    if not missing:
        return current
    return current.rstrip() + "\n" + "\n".join(missing) + "\n"


def wanted(repo: Path, p: Piece) -> dict[str, str]:
    out = {
        str(f.relative_to(FILES)): render(f.read_text(), p)
        for f in sorted(FILES.rglob("*"))
        if f.is_file() and "__pycache__" not in f.parts
    }
    for f in sorted((repo / ".github/workflows").glob("*.yml")):  # the repo's own: only the version is the kit's
        rel, text = str(f.relative_to(repo)), f.read_text()
        if rel not in out and NATS_LINE.search(text):
            out[rel] = NATS_LINE.sub(rf"\g<1>v{NATS}", text)
    out[".vscode/launch.json"] = launch_json(p)
    out[".mcp.json"] = mcp_json(p)
    out["CLAUDE.md"] = claude_md((repo / "CLAUDE.md").read_text() if (repo / "CLAUDE.md").exists() else "")
    if p.terminal:
        out |= {f"src/{p.name}/{f}": (HERE.parent / "src" / "relay" / f).read_text() for f in TERMINAL}
        if p.name != "lattice":
            out[f"src/{p.name}/{PICKER}"] = (HERE.parent / "src" / "relay" / PICKER).read_text()
    if p.sign_in or (repo / "src" / p.name / SIGN_IN).exists():  # a copy made by hand is held to the source too
        out[f"src/{p.name}/{SIGN_IN}"] = (KIT / "shared" / SIGN_IN).read_text()
    out[".gitignore"] = gitignore((repo / ".gitignore").read_text() if (repo / ".gitignore").exists() else "")
    return out


def piece_of(repo: Path) -> Piece:
    name = repo.resolve().name
    if name not in PIECES:
        raise SystemExit(f"{repo}: not an Ops OS repo (name the folder after its piece)")
    return PIECES[name]


def sync(repo: Path, check: bool) -> list[str]:
    p = piece_of(repo)
    changed = []
    for rel, text in wanted(repo, p).items():
        path = repo / rel
        if path.exists() and path.read_text() == text:
            continue
        changed.append(rel)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            if rel in EXECUTABLE:
                path.chmod(0o755)
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the shared developer kit into Ops OS repos.")
    ap.add_argument("repos", nargs="*", type=Path, help="repo checkouts, each folder named after its piece")
    ap.add_argument("--siblings", action="store_true", help="this repo and the other six cloned beside it")
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if any repo differs from the kit")
    ap.add_argument("--workspace", action="store_true", help=f"write only {WORKSPACE}, into the folder that holds the seven")
    a = ap.parse_args(argv)
    if a.workspace:
        path = HERE.parent.parent / WORKSPACE
        text = workspace_json()
        if path.exists() and path.read_text() == text:
            print(f"{path}: up to date")
        elif a.check:
            print(f"{path}: differs")
            return 1
        else:
            path.write_text(text)
            print(f"{path}: wrote")
        return 0
    repos = list(a.repos)
    if a.siblings:
        root = HERE.parent.parent
        repos += [root / name for name in PIECES if (root / name).is_dir()]
    if not repos:
        ap.error("give repo folders, or --siblings")
    drift = False
    for repo in repos:
        changed = sync(repo, a.check)
        drift |= bool(changed)
        verb = "differs" if a.check else "wrote"
        print(f"{repo.name}: " + (f"{verb} {', '.join(changed)}" if changed else "up to date"))
    if a.check and drift:
        print("Change the sources in Relay's repo, and write the copies with: python tools/sync_devkit.py --siblings")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
