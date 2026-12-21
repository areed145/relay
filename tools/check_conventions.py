"""Check Ops OS repos against the conventions page (docs/conventions.md).

    python tools/check_conventions.py ../lattice ../relay ../sigint ...   # local checkouts
    python tools/check_conventions.py --clone                              # fetch all seven from GitHub
    python tools/check_conventions.py --clone --markdown --report          # what the Conventions workflow runs

It checks only what a script can see in the files: the repo's shape, pyproject settings, CI steps, the Dockerfile,
the command's verbs, the HTTP routes, the docs folders, and that the shared Ops OS sections match across repos. The
rest is in the page's "Where pieces differ today" table. Standard library only, so it runs anywhere.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

PIECES = ["lattice", "relay", "sigint", "dispatch", "helm", "seer", "conn"]
NAMES = {p: p.capitalize() for p in PIECES}
GITHUB = "https://github.com/areed145/{}.git"
CONVENTIONS_URL = "https://areed145.github.io/relay/conventions/"
MAKE_TARGETS = ["install", "lint", "types", "test", "docs", "check", "demo"]
CLI_VERBS = ["serve", "mcp", "demo", "check"]
ROUTES = ["/healthz", "/readyz", "/metrics", "/api/info"]


@dataclass
class Result:
    group: str
    name: str
    ok: bool
    note: str = ""


@dataclass
class Repo:
    piece: str
    root: Path
    results: list[Result] = field(default_factory=list)

    def check(self, group: str, name: str, ok: bool, note: str = "") -> None:
        self.results.append(Result(group, name, ok, "" if ok else note))

    def read(self, rel: str) -> str:
        p = self.root / rel
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    def exists(self, rel: str) -> bool:
        return (self.root / rel).exists()

    def src_text(self) -> str:
        pkg = self.root / "src" / self.piece
        return (
            "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(pkg.rglob("*.py"))) if pkg.is_dir() else ""
        )


# ---------------------------------------------------------------------------------------------------------------------
# Per-repo checks


def check_files(r: Repo) -> None:
    p = r.piece
    for rel in [
        "README.md",
        "CLAUDE.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "LICENSE",
        "Dockerfile",
        "Makefile",
        ".pre-commit-config.yaml",
        "mkdocs.yml",
        "pyproject.toml",
        "examples",
        ".github/workflows/ci.yml",
        ".github/workflows/docs.yml",
        ".github/workflows/release.yml",
        ".github/dependabot.yml",
        ".github/pull_request_template.md",
        ".github/ISSUE_TEMPLATE",
    ]:
        r.check("repo", rel, r.exists(rel), "missing")
    for rel in [
        "py.typed",
        "service.py",
        "app.py",
        "mcp_server.py",
        "cli.py",
        "settings.py",
        "migrations",
        "static/console.html",
    ]:
        r.check("package", f"src/{p}/{rel}", r.exists(f"src/{p}/{rel}"), "missing")


def check_pyproject(r: Repo) -> None:
    text = r.read("pyproject.toml")
    try:
        data = tomllib.loads(text) if text else {}
    except tomllib.TOMLDecodeError as e:
        r.check("pyproject", "parses", False, str(e))
        return
    project = data.get("project", {})
    tool = data.get("tool", {})
    req = project.get("requires-python", "")
    r.check("pyproject", "requires-python >=3.11", req.replace(" ", "") == ">=3.11", f"is {req!r}")
    backend = data.get("build-system", {}).get("build-backend", "")
    r.check("pyproject", "hatchling", backend == "hatchling.build", f"is {backend!r}")
    scripts = project.get("scripts", {})
    r.check("pyproject", f"console script {r.piece}", r.piece in scripts, f"has {sorted(scripts)}")
    r.check("pyproject", "mypy strict", tool.get("mypy", {}).get("strict") is True, "not set")
    length = tool.get("ruff", {}).get("line-length")
    r.check("pyproject", "ruff line-length 130", length == 130, f"is {length}")
    rules = set(tool.get("ruff", {}).get("lint", {}).get("select", []))
    r.check("pyproject", "ruff rules E F W I B UP", {"E", "F", "W", "I", "B", "UP"} <= rules, f"is {sorted(rules)}")
    extras = project.get("optional-dependencies", {})
    r.check("pyproject", "extras dev and docs", {"dev", "docs"} <= set(extras), f"has {sorted(extras)}")
    deps = " ".join(project.get("dependencies", []) + [d for v in extras.values() for d in v]).lower()
    for lib in ["fastapi", "fastmcp", "pydantic"]:
        r.check("stack", lib, lib in deps, "not a dependency")


def check_tooling(r: Repo) -> None:
    make = r.read("Makefile")
    targets = set(re.findall(r"^([a-z][\w-]*)\s*:", make, re.M))
    missing = [t for t in MAKE_TARGETS if t not in targets]
    r.check("tooling", "make targets", not missing, f"missing {', '.join(missing)}")
    ci = r.read(".github/workflows/ci.yml")
    for step, pattern in [
        ("ruff check", r"ruff check|make (lint|check)"),
        ("ruff format --check", r"ruff format --check|make (lint|check)"),
        ("mypy", r"\bmypy\b|make (types|check)"),
        ("pytest", r"\bpytest\b|make (test|check)"),
        ("coverage floor", r"--cov-fail-under"),
        ("mkdocs build --strict", r"mkdocs build --strict|make (docs|check)"),
        ("pip-audit", r"pip-audit"),
    ]:
        r.check("ci", step, bool(re.search(pattern, ci)), "not in ci.yml")
    pre = r.read(".pre-commit-config.yaml")
    r.check("tooling", "pre-commit runs ruff", "ruff" in pre, "no ruff hook")


def check_docker(r: Repo) -> None:
    d = r.read("Dockerfile")
    r.check("docker", "python:3.13-slim", "FROM python:3.13-slim" in d, "other base image")
    r.check(
        "docker",
        f"USER {r.piece}",
        re.search(rf"^USER {r.piece}\b", d, re.M) is not None,
        "not a non-root user named after the piece",
    )
    r.check(
        "docker", "HEALTHCHECK on /healthz", re.search(r"HEALTHCHECK.*?/healthz", d, re.S) is not None, "missing or another path"
    )
    r.check("docker", "CMD serve", f'CMD ["{r.piece}", "serve"]' in d, "another command")


def check_code(r: Repo) -> None:
    src = r.src_text()
    for route in ROUTES:
        r.check("http", route, f'"{route}"' in src, "no route")
    r.check(
        "http",
        "routes under /api/",
        not re.search(r'@\w+\.(get|post|put|patch|delete)\("/(?!api/|healthz|readyz|metrics|docs|static|hooks/|m/?"|")', src),
        "routes outside /api/",
    )
    cli = r.read(f"src/{r.piece}/cli.py")
    missing = [v for v in CLI_VERBS if not re.search(rf'["\']{v}["\']', cli)]
    r.check("cli", "verbs serve, mcp, demo, check", not missing, f"missing {', '.join(missing)}")
    if r.piece not in ("relay", "conn"):  # Relay is the bus and Conn stores nothing, so neither has an outbox
        r.check("data", "outbox", "Outbox" in src, "no Outbox")


def check_docs(r: Repo) -> None:
    for rel in [
        "docs/index.md",
        "docs/tutorials",
        "docs/how-to",
        "docs/reference",
        "docs/explanation/scope.md",
        "docs/explanation/decisions",
        "docs/project/index.md",
        "docs/project/plan.md",
        "docs/project/roadmap.md",
        "docs/project/gaps.md",
        "docs/stylesheets/brand.css",
    ]:
        r.check("docs", rel, r.exists(rel), "missing")
    mk = r.read("mkdocs.yml")
    r.check("docs", "DM Sans", "DM Sans" in mk, "not the docs font")
    claude = r.read("CLAUDE.md")
    r.check("claude", "points at the conventions page", CONVENTIONS_URL in claude, "no link")
    for rel in ["README.md", "docs/index.md"]:
        r.check("ops-os", f'"Part of Ops OS" in {rel}', "## Part of Ops OS" in r.read(rel), "no section")


def check_devkit(r: Repo) -> None:
    """The shared developer kit that tools/sync_devkit.py writes: dev container, VS Code, Claude Code."""
    for rel in [
        ".devcontainer/devcontainer.json",
        ".vscode/settings.json",
        ".vscode/extensions.json",
        ".vscode/tasks.json",
        ".vscode/launch.json",
        ".claude/settings.json",
        ".claude/skills",
        ".mcp.json",
        ".github/workflows/claude.yml",
        ".github/workflows/claude-review.yml",
    ]:
        r.check("devkit", rel, r.exists(rel), "missing (run relay/tools/sync_devkit.py)")
    settings = r.read(".claude/settings.json")
    r.check("devkit", "Claude hooks", '"PostToolUse"' in settings and '"PreToolUse"' in settings, "no edit or commit hook")
    r.check("claude", '"Working here" in CLAUDE.md', "## Working here" in r.read("CLAUDE.md"), "no section")


CHECKS: list[Callable[[Repo], None]] = [
    check_files,
    check_pyproject,
    check_tooling,
    check_docker,
    check_code,
    check_docs,
    check_devkit,
]


# ---------------------------------------------------------------------------------------------------------------------
# Shared sections: identical across repos apart from the piece's own row and paragraph


def section(text: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}\b.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def blocks(body: str, piece: str) -> list[str]:
    """Paragraphs and tables, with whitespace and the piece's own name normalized so repos can be compared."""
    out = []
    name = NAMES[piece]
    for raw in re.split(r"\n\s*\n", body.strip()):
        lines = [ln.strip() for ln in raw.strip().splitlines()]
        if not lines:
            continue
        if lines[0].startswith("|"):  # a table: "**Relay** (this one)" and "[Relay](...)" both become "Relay"
            rows = [
                re.sub(
                    r"^\| (?:\*\*(\w+)\*\* \(this one\)|\[(\w+)\]\([^)]*\)) \|", lambda m: f"| {m.group(1) or m.group(2)} |", ln
                )
                for ln in lines
            ]
            out.append("\n".join(rows))
        else:
            text = " ".join(lines).replace("](ops-os.md)", "](https://areed145.github.io/relay/ops-os/)")
            out.append(re.sub(rf"^{name} is one of", "{piece} is one of", text))
    return out


def check_shared(repos: list[Repo]) -> None:
    sources = [
        ("CLAUDE.md", "Ops OS"),
        ("CLAUDE.md", "Working here"),
        ("README.md", "Part of Ops OS"),
        ("docs/index.md", "Part of Ops OS"),
    ]
    for rel, heading in sources:
        per = {r.piece: blocks(section(r.read(rel), heading), r.piece) for r in repos}
        counts: Counter[str] = Counter(b for bs in per.values() for b in set(bs))
        quorum = len(repos) // 2 + 1
        shared = [b for b, n in counts.items() if n >= quorum]
        for r in repos:
            have = per[r.piece]
            missing = [b for b in shared if b not in have]
            own = [b for b in have if b not in shared]
            note = "; ".join(
                filter(
                    None,
                    [
                        f"{len(missing)} shared block(s) differ or are missing: {_short(missing)}" if missing else "",
                        f"{len(own)} own blocks, expected 1" if len(own) > 1 else "",
                    ],
                )
            )
            r.check(
                "ops-os", f"{rel} matches the other repos", bool(have) and not missing and len(own) <= 1, note or "no section"
            )
    for r in repos:
        own_row = re.search(rf"^\| \*\*{NAMES[r.piece]}\*\* \(this one\) \|", r.read("README.md"), re.M)
        r.check("ops-os", "README marks its own row", own_row is not None, "no **Name** (this one) row")


def _short(items: Iterable[str]) -> str:
    return " | ".join((s[:60] + "...") if len(s) > 60 else s for s in (i.replace("\n", " ") for i in items))


# ---------------------------------------------------------------------------------------------------------------------
# Output


def report(repos: list[Repo], markdown: bool) -> str:
    out: list[str] = []
    if markdown:
        out += ["# Ops OS conventions check", "", "| Repo | Passed | Failed |", "|---|---|---|"]
        out += [f"| {r.piece} | {sum(x.ok for x in r.results)} | {sum(not x.ok for x in r.results)} |" for r in repos]
        for r in repos:
            fails = [x for x in r.results if not x.ok]
            out += ["", f"## {r.piece}: {len(fails)} to fix", ""]
            if fails:
                out += ["| Area | Check | Finding |", "|---|---|---|"]
                out += [f"| {x.group} | `{x.name}` | {x.note} |" for x in fails]
            else:
                out.append("Everything checked passes.")
    else:
        for r in repos:
            fails = [x for x in r.results if not x.ok]
            out.append(f"{r.piece}: {len(r.results) - len(fails)} passed, {len(fails)} failed")
            out += [f"  FAIL {x.group:<9} {x.name:<40} {x.note}" for x in fails]
    return "\n".join(out)


def clone(dest: Path) -> list[Path]:
    paths = []
    for p in PIECES:
        target = dest / p
        subprocess.run(["git", "clone", "--quiet", "--depth", "1", GITHUB.format(p), str(target)], check=True)
        paths.append(target)
    return paths


def piece_of(path: Path) -> str:
    name = path.resolve().name
    if name in PIECES:
        return name
    m = re.search(
        r"^\[project\.scripts\]\s*\n\s*(\w+)\s*=",
        (path / "pyproject.toml").read_text() if (path / "pyproject.toml").is_file() else "",
        re.M,
    )
    if m and m.group(1) in PIECES:
        return m.group(1)
    raise SystemExit(f"{path}: can't tell which piece this is (name the folder after it)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check Ops OS repos against docs/conventions.md.")
    ap.add_argument("repos", nargs="*", type=Path, help="local checkouts, one per piece")
    ap.add_argument("--clone", action="store_true", help="shallow-clone all seven from GitHub into a temporary folder")
    ap.add_argument("--markdown", action="store_true", help="write Markdown, for a workflow summary")
    ap.add_argument("--report", action="store_true", help="always exit 0; only report")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        paths = clone(Path(tmp)) if a.clone else a.repos
        if not paths:
            ap.error("give repo folders, or --clone")
        repos = [Repo(piece_of(p), p) for p in paths]
        for r in repos:
            for check in CHECKS:
                check(r)
        check_shared(repos)
        print(report(repos, a.markdown))
    failed = any(not x.ok for r in repos for x in r.results)
    return 0 if a.report or not failed else 1


if __name__ == "__main__":
    sys.exit(main())
