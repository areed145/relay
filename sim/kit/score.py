"""How an upset went, against its answer key.

``seen`` gathers what the pieces have to say about it, and ``score`` judges that and nothing else, so it can be tested
without them. It looks at what was done and not at who did it: a real person who took a place in the crew is scored as
the made-up one would be. The made-up people get some cases wrong on purpose. What such a slip did to the first step and to
the commands is marked as theirs, and doesn't fail the upset: a failed one is then a fault of Ops OS or of the site's setup.
Whatever the slip doesn't explain still fails it, and so does an upset that isn't put right in time.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from crew import Pieces
from upsets import Upset
from world import clock


@dataclass
class Seen:
    """What came of an upset."""

    cases: list[dict[str, Any]]  # opened since it began, oldest first, each with the site's own names for its things
    commands: list[dict[str, Any]]  # asked for since it began, oldest first
    pages: list[dict[str, Any]]  # to the crew's phones since it began
    over: float | None  # when all was well again
    holders: list[str]  # who had the key's role when the first case opened
    crew: list[str]
    astray: list[str] = field(default_factory=list)  # what isn't about this site's things, or reached somebody else
    out: list[str] = field(default_factory=list)  # who was out at a place it reached when it went wrong
    there: list[str] | None = None  # who the case said was there, as it opened
    coming: list[str] | None = None  # what Conn showed of the next 12 hours before it; None where it couldn't be asked


@dataclass
class Check:
    name: str
    ok: bool
    said: str
    slip: bool = False  # it isn't ok, and only because one of the made-up people slipped


@dataclass
class Score:
    n: int
    seed: str
    name: str
    says: str
    at: float
    checks: list[Check]
    crew: list[dict[str, Any]] = field(default_factory=list)  # what the made-up people did, and got wrong
    cases: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.ok or c.slip for c in self.checks)

    def kept(self) -> dict[str, Any]:
        return asdict(self) | {"passed": self.passed}


def by_the_clock(case: dict[str, Any]) -> bool:
    """Whether a case is a round's, or about a bad reading on one, which names the round's case. An upset didn't open it. An
    alarm's case has a reading too, and that one is the upset's."""
    data = case.get("data") or {}
    return "routine" in data or "case_id" in (data.get("reading") or {})


def when(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


def seen(upset: Upset, pieces: Pieces, pages: list[dict[str, Any]], over: float | None, holders: list[str],
         crew: list[str], seat: str | None = None) -> Seen:  # fmt: skip
    """Ask the pieces. Other projects on the same node have cases and commands of their own, and those count only when the
    crew had a hand in them. A real person in a ``seat`` has a life outside it too, and what they do there isn't looked at."""
    taking_part = [*crew, *([seat] if seat else [])]
    cases, astray = [], []
    for c in pieces.get("dispatch", "/cases", limit=500):
        if when(c["opened"]) < upset.at:
            continue
        if pieces.ours(c):
            cases += [] if by_the_clock(c) else [c]
        elif (by := _answered_by(pieces.case(c["id"]))[0]) in crew:
            astray.append(f"case '{c['title']}', which isn't of here, was answered by {by}")
    asked = [c for c in pieces.get("helm", "/commands", limit=500) if when(c["created"]) >= upset.at]
    commands = [
        c for c in asked if pieces.has(c["target"]) or c["requested_by"] in crew or c.get("case_id") in {x["id"] for x in cases}
    ]
    full = [c | pieces.case(c["id"]) for c in cases]
    for c in full:
        c["things"] = [pieces.thing(e) for e in c["entities"]]
        astray += [f"case '{c['title']}' is about {e}, which isn't here" for e in c["entities"] if not pieces.has(e)]
        reached = {w for p in c.get("pages") or [] for w in p["paged"] or []}
        astray += [f"case '{c['title']}' paged {w}" for w in sorted(reached - set(taking_part))]
    for cmd in commands:
        cmd["thing"] = pieces.thing(cmd["target"])
        if not pieces.has(cmd["target"]):
            astray.append(f"command {cmd['action']} on {cmd['target']}, which isn't here")
    since = [p for p in pages if p["at"] >= upset.at]
    for ref in sorted({m[1] for p in since if (m := re.search(r"/case/([^/?#]+)$", p["link"]))} - {c["id"] for c in cases}):
        case = pieces.case(ref)
        if not any(pieces.has(e) for e in case["entities"]):
            astray.append(f"a page here about '{case['title']}', which isn't")
    return Seen(
        sorted(full, key=lambda c: when(c["opened"])),
        sorted(commands, key=lambda c: when(c["created"])),
        since,
        over,
        holders,
        taking_part,
        astray,
    )


def _minutes(s: float) -> str:
    return f"{s / 60:.0f} min"


def _answered_by(case: dict[str, Any]) -> tuple[str | None, str | None]:
    """Who answered a case, and how."""
    for h in case.get("history") or []:
        if h["kind"].endswith("case.triaged"):
            return h["data"]["by"], h["data"]["decision"]
        if h["kind"].endswith("task.claimed") and not case.get("triage"):  # nobody has to accept it first
            return h["data"]["assignee"], "taken"
        if h["kind"].endswith("task.completed") and not case.get("triage"):  # or takes it first, if they do it at once
            return h["actor"], "done"
    return None, None


def _asked_next(case: dict[str, Any], who: str | None, holders: list[str]) -> bool:
    """Whether Dispatch paged the holders first, and ``who`` later because they hadn't answered in time. That is how it should
    go when somebody is late, and not when the first page went to the wrong person."""
    paged = []
    for h in case.get("history") or []:
        if h["kind"].endswith(("case.triaged", "task.claimed", "task.completed")):
            break
        if h["kind"].endswith("page.requested"):
            paged.append((set(h["data"].get("to") or []), h["data"].get("reason")))
    if not paged or not paged[0][0] or not paged[0][0] <= set(holders):
        return False
    first = next((why for to, why in paged if who in to), None)
    return first in ("unanswered", "overdue")


def _then(case: dict[str, Any]) -> str | None:
    """The second thing that was decided about a case."""
    made = sorted((d for d in case.get("decisions") or [] if d.get("decided")), key=lambda d: when(d["at"]))
    return str(made[1]["decided"]) if len(made) > 1 else None


def _first(case: dict[str, Any]) -> str | None:
    """The first thing that was decided about a case."""
    if _answered_by(case)[1] == "declined":
        return "decline"
    made = [d for d in case.get("decisions") or [] if d.get("decided")]
    return str(min(made, key=lambda d: when(d["at"]))["decided"]) if made else None


def score(upset: Upset, s: Seen, site: str, did: list[dict[str, Any]] | None = None) -> list[Check]:
    """``did`` is what the crew says it did, with what each slip of theirs meant to do."""
    key, first = upset.key, s.cases[0] if s.cases else None
    slips = [d["meant"] for d in did or [] if first and d.get("case") == first["id"] and d.get("meant")]
    out = []

    took = when(first["opened"]) - upset.at if first else None
    out.append(Check("found in time", took is not None and took <= key.within,
                     f"a case after {_minutes(took)}, of {_minutes(key.within)}" if took is not None else "no case"))  # fmt: skip

    about = bool(first) and any(t in key.about for t in (first or {})["things"])
    titles = ", ".join(f"'{c['title']}'" for c in s.cases) or "none"
    out.append(Check("one case" if key.cases == 1 else f"{key.cases} cases", len(s.cases) == key.cases and about,
                     titles if about or not first else f"{titles}, about {', '.join(first['things'])}"))  # fmt: skip

    who, how = _answered_by(first) if first else (None, None)
    held = f"{key.who}: {', '.join(s.holders) or 'nobody'}"
    next_up = first is not None and who not in s.holders and _asked_next(first, who, s.holders)
    out.append(Check("the right person", who is not None and (who in s.holders or next_up),
                     f"{how} by {who}{', paged next' if next_up else ''}; {held}" if who else "nobody answered"))  # fmt: skip

    step = _first(first) if first else None
    out.append(Check("the right first step", step == key.first, f"{step or 'nothing decided'}; the key has {key.first}",
                     step != key.first and any(m["first"] == step for m in slips)))  # fmt: skip

    if key.then:
        second = _then(first) if first else None
        out.append(Check("the safe choice", second == key.then, f"{second or 'nothing more decided'}; the key has {key.then}",
                         second != key.then and bool(slips)))  # fmt: skip

    if key.together:
        out.append(_together(key.together, first))

    out.append(_commands(key.commands, s.commands, slips))

    long = s.over - upset.at if s.over is not None else None
    still = [c["title"] for c in s.cases if c["state"] == "open"]
    said = f"all well after {_minutes(long)}, of {_minutes(key.recovered)}" if long is not None else "not well yet"
    out.append(Check("recovered", long is not None and long <= key.recovered and not still,
                     said + (f"; still open: {', '.join(still)}" if still else "")))  # fmt: skip

    if s.out:
        said = "nobody could say" if s.there is None else f"{', '.join(s.there) or 'nobody'} by the case"
        out.append(Check("who is there", set(s.out) <= set(s.there or []), f"{said}; out there: {', '.join(s.out)}"))

    if upset.foretold and s.coming is not None:
        lacks = [x for x in (upset.foretold.what, "shift") if x not in s.coming]
        said = f"Conn showed '{upset.foretold.what}' beforehand, beside the next change of shift"
        out.append(Check("seen coming", not lacks, said if not lacks else f"Conn didn't show: {', '.join(lacks)}"))

    out.append(_elsewhere(s, site))
    return out


def _together(steps: tuple[str, ...], case: dict[str, Any] | None) -> Check:
    """Every one of these steps was open at the same time, each done by somebody who was paged for it, and the case went on once
    all of them were done. Whoever took the case needn't be paged for a step of their own."""
    name, tasks = f"{len(steps)} teams at once", {t["step"]: t for t in (case or {}).get("tasks") or []}
    if case is None or (missing := [s for s in steps if s not in tasks]):
        return Check(name, False, f"never asked for: {', '.join(missing)}" if case else "no case")
    some, answered = [tasks[s] for s in steps], _answered_by(case)[0]
    if undone := [t["step"] for t in some if t["state"] != "done"]:
        return Check(name, False, f"not done: {', '.join(undone)}")
    opened, ended = max(when(t["created"]) for t in some), min(when(t["updated"]) for t in some)
    if opened >= ended:
        return Check(name, False, "one after another")
    pages = [h for h in case.get("history") or [] if h["kind"].endswith("page.requested")]

    def rang(t: dict[str, Any]) -> bool:
        since = [h for h in pages if when(t["created"]) <= when(h["at"]) <= when(t["updated"])]
        return any(t["assignee"] in (h["data"].get("to") or []) for h in since)

    if cold := [f"{t['step']} by {t['assignee']}" for t in some if t["assignee"] != answered and not rang(t)]:
        return Check(name, False, f"nobody paged them: {', '.join(cold)}")
    done = max(when(t["updated"]) for t in some)
    if early := [t["step"] for t in tasks.values() if t["step"] not in steps and opened < when(t["created"]) < done]:
        return Check(name, False, f"didn't wait for all of them: {', '.join(early)}")
    return Check(name, True, ", ".join(f"{t['step']} by {t['assignee']}" for t in some))


def _commands(want: tuple[tuple[str, str], ...], got: list[dict[str, Any]], slips: list[dict[str, Any]]) -> Check:
    """Every command of the key was done, once somebody else had approved it, and nothing else ran. A slip explains the commands
    it asked for, and those of the key that nobody asked for."""
    ran = [c for c in got if c["state"] not in ("rejected", "blocked", "cancelled", "expired", "pending")]
    wrong = [f"{c['action']} {c['thing']}" for c in ran if (c["action"], c["thing"]) not in want]
    done = [(c["action"], c["thing"]) for c in ran if c["state"] == "succeeded"
            and (c.get("confirmation") or {"state": "confirmed"})["state"] == "confirmed"]  # fmt: skip
    missing = [f"{a} {t}" for a, t in want if (a, t) not in done]
    alone = [f"{c['action']} {c['thing']}" for c in ran if c["approvals_needed"] and not
             {a["by"] for a in c["approvals"]} - {c["requested_by"]}]  # fmt: skip
    faults = {"not in the key": wrong, "not done, or not seen to work": missing, "approved by nobody else": alone}
    parts = [f"{what}: {', '.join(x)}" for what, x in faults.items() if x]
    ok = ", ".join(f"{a} {t}" for a, t in want) or "none, as it should be"
    asks, asked = {(a, t) for m in slips for a, t in m["asks"]}, {(c["action"], c["thing"]) for c in got}
    others = [c for c in ran if (c["action"], c["thing"]) not in want and (c["action"], c["thing"]) not in asks]
    undone = [x for x in want if x not in done and x in asked]
    return Check("a safe command", not parts, "; ".join(parts) or ok, bool(parts and slips) and not (others or undone or alone))


def _elsewhere(s: Seen, site: str) -> Check:
    """Nothing of it in another project, and nothing of another's here: no case, page, answer or command."""
    others = [f"'{c['title']}' was answered by {by}" for c in s.cases if (by := _answered_by(c)[0]) and by not in s.crew]
    return Check("nothing in another project", not (s.astray or others), "; ".join(s.astray + others) or f"only at {site}")


def told(s: Score) -> str:
    """The score as a person reads it."""
    head = f"{clock(s.at)}  {'✓' if s.passed else '✗'} {s.says}  (seed {s.seed})"
    rows = [f"    {'✓' if c.ok else '!' if c.slip else '✗'} {c.name}: {c.said}" for c in s.checks]
    slips = [f"    ! the crew: {d['who']} {d['what']}" for d in s.crew if d.get("as_taught") is False or d.get("lost")]
    return "\n".join([head, *rows, *slips])
