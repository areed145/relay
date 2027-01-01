"""Keep the Ops OS backlog: GitHub issues are the only source of truth, and the roadmap is a view of them.

    python tools/backlog.py labels              # show what would change in the seven repos' labels
    python tools/backlog.py labels --apply      # create or update the shared labels (never deletes one)
    python tools/backlog.py milestones --apply  # the phase milestones in Relay's repo, with their "done when"
    python tools/backlog.py roadmap             # rewrite the generated part of docs/ops-os/roadmap.md
    python tools/backlog.py untriaged           # open issues in the seven repos missing a type or a priority
    python tools/backlog.py waiting             # open pull requests waiting on a person, oldest first

The label set and the phases are here; the issues, their labels, milestones and sub-issues are on GitHub. The
practices this serves are in docs/conventions.md ("Work tracking"). It talks to GitHub through `gh api`, so it uses
whatever token `gh` has (GH_TOKEN in a workflow). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

OWNER = "areed145"
REPOS = ["relay", "lattice", "sigint", "dispatch", "helm", "seer", "conn"]
HOME = "relay"  # Ops OS phases are milestones here; each piece's own repo keeps its own backlog.
ROADMAP = Path(__file__).resolve().parent.parent / "docs" / "ops-os" / "roadmap.md"
START = "<!-- backlog:start -->"
END = "<!-- backlog:end -->"


@dataclass(frozen=True)
class Label:
    name: str
    color: str
    description: str


TYPES = [
    Label("type: bug", "d73a4a", "Ops OS does something wrong: found by a drill, a test or in use"),
    Label("type: gap", "fbca04", "A site needs something Ops OS can't do yet, found by a drill or in use"),
    Label("type: feature", "a2eeef", "Planned new capability from the roadmap"),
    Label("type: pattern", "5319e7", "Epic: one general fix for findings across sites; the findings are its sub-issues"),
]
PRIORITIES = [
    Label("priority: P0", "b60205", "Loses work or breaks safety; fix before anything else"),
    Label("priority: P1", "d93f0b", "Drill-found bugs and what the next release needs; before new features"),
    Label("priority: P2", "fbca04", "Next on the roadmap"),
    Label("priority: P3", "c5def5", "Later"),
]
OTHER = [
    Label("needs triage", "ededed", "New: give it a type, a priority and (in Relay) a phase, or close it"),
    Label("source: drill", "0e8a16", "Found by a drill in relay/drill/"),
]
LABELS = TYPES + PRIORITIES + OTHER


@dataclass(frozen=True)
class Phase:
    title: str
    done_when: str


# The order phases are worked in. Drill fixes come first: reliability before new features.
PHASES = [
    Phase("Drill fixes", "Every drill in relay/drill/ passes, with each finding they raised turned into a check"),
    Phase(
        "Phase 1: Relay core",
        "Home Assistant events from both houses reach the hub and survive a link drop",
    ),
    Phase(
        "Phase 2: Lattice and Sigint on Relay",
        "A Sigint alert and a Lattice merge show in Relay's console with the right entity ids, and one alert runs end "
        "to end in the stack test",
    ),
    Phase("Phase 3: Dispatch", "A Sigint alert opens a triage case at home, and the case closes when the alert clears"),
    Phase("Phase 5: Helm", "A light and a lock at the lake house change through Helm, the lock only after an approval"),
    Phase("Phase 6: Seer", "Seer works a `diagnose` step on a real alert case at home, citing lessons"),
    Phase("Phase 7: Conn", "The person on shift handles an alert, its case and a command from Conn at home"),
    Phase(
        "Home on Ops OS",
        "A simulated day on a copy of the lake's setup, then three real days in a row at the lake, with every alarm "
        "reaching a page and a closed case",
    ),
    Phase(
        "Shared foundations",
        "Sign-in, paging, watching Ops OS, the home historian, systems of record, a simulation site and an alarm philosophy",
    ),
    Phase(
        "Three projects, one Ops OS",
        "A house, an oilfield and an airport run on one set of components for four weeks, a synthetic upset at each work site "
        "every week, with none of it reaching a house, its phones or its measures, and each upset's findings filed",
    ),
    Phase(
        "Phase 4: Ops OS replaces Fuzer",
        "Every kind of work Fuzer closes at Ocant, its made-up offshore field, closes on Ops OS, every row of the Replacing "
        "Fuzer page but 3D and contracts is done or dropped by a decision, and Fuzer's repository is archived",
    ),
]


# --- GitHub ---------------------------------------------------------------------------------------------------------


def gh(path: str, method: str = "GET", fields: dict[str, Any] | None = None) -> Any:
    cmd = ["gh", "api", "-X", method, path, "-H", "Accept: application/vnd.github+json"]
    if fields is not None:
        cmd += ["--input", "-"]
    out = subprocess.run(cmd, input=json.dumps(fields) if fields is not None else None, capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"gh api {method} {path} failed: {out.stderr.strip() or out.stdout.strip()}")
    return json.loads(out.stdout) if out.stdout.strip() else None


def pages(path: str) -> list[dict[str, Any]]:
    """Every item of a list endpoint, page by page (``--paginate`` can stop after the first)."""
    items: list[dict[str, Any]] = []
    sep = "&" if "?" in path else "?"
    for n in range(1, 100):
        page = gh(f"{path}{sep}per_page=100&page={n}")
        items += page
        if len(page) < 100:
            break
    return items


def issues(repo: str, state: str = "open") -> list[dict[str, Any]]:
    return [i for i in pages(f"repos/{OWNER}/{repo}/issues?state={state}") if "pull_request" not in i]


def names(issue: dict[str, Any]) -> set[str]:
    return {lab["name"] for lab in issue["labels"]}


def pick(issue: dict[str, Any], group: list[Label]) -> str | None:
    have = names(issue)
    return next((lab.name for lab in group if lab.name in have), None)


def short(label: str | None) -> str:
    return label.split(": ", 1)[1] if label else "?"


# --- labels and milestones ------------------------------------------------------------------------------------------


def sync_labels(apply: bool) -> int:
    changes = 0
    for repo in REPOS:
        have = {lab["name"]: lab for lab in pages(f"repos/{OWNER}/{repo}/labels")}
        for lab in LABELS:
            cur = have.get(lab.name)
            body = {"name": lab.name, "color": lab.color, "description": lab.description}
            if cur is None:
                print(f"{repo}: create {lab.name!r}")
                if apply:
                    gh(f"repos/{OWNER}/{repo}/labels", "POST", body)
            elif (cur["color"], cur["description"] or "") != (lab.color, lab.description):
                print(f"{repo}: update {lab.name!r}")
                if apply:
                    gh(f"repos/{OWNER}/{repo}/labels/{_quote(lab.name)}", "PATCH", body)
            else:
                continue
            changes += 1
    print(f"{changes} label change(s){'' if apply else ' (dry run; --apply to make them)'}")
    return 0


def _quote(name: str) -> str:
    from urllib.parse import quote

    return quote(name, safe="")


def milestones() -> list[dict[str, Any]]:
    return pages(f"repos/{OWNER}/{HOME}/milestones?state=all")


def sync_milestones(apply: bool) -> int:
    have = {m["title"]: m for m in milestones()}
    for ph in PHASES:
        cur = have.get(ph.title)
        desc = f"Done when: {ph.done_when}."
        if cur is None:
            print(f"{HOME}: create milestone {ph.title!r}")
            if apply:
                gh(f"repos/{OWNER}/{HOME}/milestones", "POST", {"title": ph.title, "description": desc})
        elif (cur["description"] or "") != desc:
            print(f"{HOME}: describe milestone {ph.title!r}")
            if apply:
                gh(f"repos/{OWNER}/{HOME}/milestones/{cur['number']}", "PATCH", {"description": desc})
    return 0


# --- the roadmap ----------------------------------------------------------------------------------------------------


def rank(issue: dict[str, Any]) -> tuple[int, int, int]:
    p = pick(issue, PRIORITIES)
    t = pick(issue, TYPES)
    pri = [lab.name for lab in PRIORITIES].index(p) if p else len(PRIORITIES)
    typ = 0 if t == "type: bug" else 1
    return (pri, typ, issue["number"])


def link(repo: str, issue: dict[str, Any]) -> str:
    ref = f"#{issue['number']}" if repo == HOME else f"{repo}#{issue['number']}"
    return f"[{ref}]({issue['html_url']}) {_cell(issue['title'])}"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").strip()


def where(issue: dict[str, Any]) -> str:
    pieces = sorted(names(issue) & set(REPOS + ["stack"]))
    return ", ".join(pieces) or "-"


def phase_order(ms: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    order = [p.title for p in PHASES]
    return sorted(ms, key=lambda m: (order.index(m["title"]) if m["title"] in order else len(order), m["number"]))


def render(open_by_repo: dict[str, list[dict[str, Any]]], ms: list[dict[str, Any]], today: str) -> str:
    home = open_by_repo[HOME]
    every = [(repo, i) for repo, items in open_by_repo.items() for i in items]
    out: list[str] = [
        START,
        "",
        f"*Generated from the issues on {today} by `tools/backlog.py roadmap`. Change an issue, its labels or its "
        "milestone, not this part of the page; the docs build regenerates it.*",
        "",
        "## Fix first",
        "",
        "Open bugs and everything at priority P0 or P1, in all seven repos, highest first. Drill-found bugs go ahead "
        "of new features.",
        "",
        "| Priority | Type | Issue | Lands in | Phase |",
        "|---|---|---|---|---|",
    ]
    first = [(r, i) for r, i in every if pick(i, TYPES) == "type: bug" or pick(i, PRIORITIES) in ("priority: P0", "priority: P1")]
    first = [x for x in first if pick(x[1], TYPES) != "type: pattern"]
    for repo, i in sorted(first, key=lambda x: rank(x[1])):
        ms_title = i["milestone"]["title"] if i["milestone"] else "-"
        lands = where(i) if repo == HOME else repo
        out.append(f"| {short(pick(i, PRIORITIES))} | {short(pick(i, TYPES))} | {link(repo, i)} | {lands} | {_cell(ms_title)} |")
    if not first:
        out.append("| | | Nothing | | |")

    epics = sorted(((r, i) for r, i in every if pick(i, TYPES) == "type: pattern"), key=lambda x: rank(x[1]))
    out += ["", "## Epics", ""]
    if epics:
        out += [
            "One epic per fix pattern; the findings it fixes are its sub-issues, and it is done when they are.",
            "",
            "| Priority | Epic | Sub-issues done | Phase |",
            "|---|---|---|---|",
        ]
        for repo, i in epics:
            s = i.get("sub_issues_summary") or {}
            done = f"{s.get('completed', 0)} of {s.get('total', 0)}"
            ms_title = i["milestone"]["title"] if i["milestone"] else "-"
            out.append(f"| {short(pick(i, PRIORITIES))} | {link(repo, i)} | {done} | {_cell(ms_title)} |")
    else:
        out.append("No open epics.")

    out += ["", "## Phases", "", "| Phase | Done when | Issues closed |", "|---|---|---|"]
    known = {p.title: p.done_when for p in PHASES}
    for m in phase_order(ms):
        total = m["open_issues"] + m["closed_issues"]
        state = " (closed)" if m["state"] == "closed" else ""
        done_when = known.get(m["title"]) or re.sub(r"^Done when:\s*", "", m["description"] or "").rstrip(".")
        out.append(f"| [{_cell(m['title'])}]({m['html_url']}){state} | {_cell(done_when)} | {m['closed_issues']} of {total} |")

    out += ["", "## Issues by phase", "", "Open issues in Relay's repo, each phase highest priority first.", ""]
    by_ms: dict[str, list[dict[str, Any]]] = {}
    for i in home:
        by_ms.setdefault(i["milestone"]["title"] if i["milestone"] else "", []).append(i)
    for m in phase_order(ms):
        items = sorted(by_ms.get(m["title"], []), key=rank)
        if not items:
            continue
        out += [f"### {m['title']}", "", "| Priority | Type | Issue | Lands in |", "|---|---|---|---|"]
        out += [f"| {short(pick(i, PRIORITIES))} | {short(pick(i, TYPES))} | {link(HOME, i)} | {where(i)} |" for i in items]
        out.append("")
    loose = sorted(by_ms.get("", []), key=rank)
    if loose:
        out += ["### No phase yet", "", "| Priority | Type | Issue | Lands in |", "|---|---|---|---|"]
        out += [f"| {short(pick(i, PRIORITIES))} | {short(pick(i, TYPES))} | {link(HOME, i)} | {where(i)} |" for i in loose]
        out.append("")

    out += [
        "## Each piece's own backlog",
        "",
        "Work inside one piece that no Ops OS phase waits on stays in that piece's repo.",
        "",
        "| Repo | Open | P0 and P1 | Needs triage |",
        "|---|---|---|---|",
    ]
    for repo in REPOS:
        if repo == HOME:
            continue
        items = open_by_repo[repo]
        hot = sum(1 for i in items if pick(i, PRIORITIES) in ("priority: P0", "priority: P1"))
        cold = sum(1 for i in items if untriaged(repo, i))
        out.append(f"| [{repo}](https://github.com/{OWNER}/{repo}/issues) | {len(items)} | {hot} | {cold} |")

    waiting = [(r, i) for r, i in every if untriaged(r, i)]
    out += ["", "## Needs triage", ""]
    if waiting:
        out.append("Open issues without a type or a priority (or, in Relay's repo, a phase):")
        out.append("")
        out += [f"- {link(r, i)}" for r, i in sorted(waiting, key=lambda x: (x[0] != HOME, x[0], x[1]["number"]))]
    else:
        out.append("Nothing waiting.")
    out += ["", END]
    return "\n".join(out)


def untriaged(repo: str, issue: dict[str, Any]) -> bool:
    if "needs triage" in names(issue) or not pick(issue, TYPES) or not pick(issue, PRIORITIES):
        return True
    return repo == HOME and issue["milestone"] is None and pick(issue, TYPES) != "type: pattern"


def write_roadmap(path: Path, today: str | None = None) -> int:
    open_by_repo = {repo: issues(repo) for repo in REPOS}
    block = render(open_by_repo, milestones(), today or datetime.now(UTC).strftime("%Y-%m-%d"))
    text = path.read_text()
    if START not in text or END not in text:
        raise SystemExit(f"{path} has no {START} ... {END} block")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    path.write_text(head + block + tail)
    print(f"wrote {path}")
    return 0


# --- triage helpers -------------------------------------------------------------------------------------------------


def list_untriaged() -> int:
    n = 0
    for repo in REPOS:
        for i in issues(repo):
            if untriaged(repo, i):
                n += 1
                missing = [
                    w
                    for w, ok in [
                        ("type", pick(i, TYPES)),
                        ("priority", pick(i, PRIORITIES)),
                        ("phase", i["milestone"] or repo != HOME or pick(i, TYPES) == "type: pattern"),
                    ]
                    if not ok
                ]
                print(f"{repo}#{i['number']}\t{', '.join(missing) or 'needs triage'}\t{i['title']}")
    print(f"{n} issue(s) to triage", file=sys.stderr)
    return 0


def list_waiting() -> int:
    now = datetime.now(UTC)
    rows = []
    for repo in REPOS:
        for pr in pages(f"repos/{OWNER}/{repo}/pulls?state=open"):
            if pr["draft"]:
                continue
            age = (now - datetime.fromisoformat(pr["created_at"].replace("Z", "+00:00"))).days
            rows.append((age, f"{repo}#{pr['number']}", pr["title"]))
    for age, ref, title in sorted(rows, reverse=True):
        print(f"{age}d\t{ref}\t{title}")
    print(f"{len(rows)} pull request(s) waiting for review", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("labels", "milestones"):
        sub.add_parser(cmd).add_argument("--apply", action="store_true", help="make the changes, not only show them")
    rp = sub.add_parser("roadmap")
    rp.add_argument("--out", type=Path, default=ROADMAP)
    sub.add_parser("untriaged")
    sub.add_parser("waiting")
    args = ap.parse_args(argv)
    if args.cmd == "labels":
        return sync_labels(args.apply)
    if args.cmd == "milestones":
        return sync_milestones(args.apply)
    if args.cmd == "roadmap":
        return write_roadmap(args.out)
    if args.cmd == "untriaged":
        return list_untriaged()
    return list_waiting()


if __name__ == "__main__":
    sys.exit(main())
