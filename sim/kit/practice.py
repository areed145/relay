"""Practice for a real person: an upset that they ask for, in a seat of the made-up crew, and how it went (areed145/relay#745).

Conn asks, by the simulator's door, with a token of its own. ``practice`` in ``simulator.yaml`` is that token, and without one
nobody can ask::

    practice: "${SIMS_PRACTICE_TOKEN:-}"

1. Somebody picks a role that an upset's key names, and an upset, or asks to be surprised. Nothing happens yet.
2. They go on call for that role in Dispatch, as themselves, and Conn says so here (``begin``). Without that it is dropped, so
   nobody is in an exercise who isn't on call for it, and nobody is paged who didn't ask.
3. The upset goes wrong a few minutes later. Pages for the role go to them. The rest of the crew is made up, as always.
4. What somebody does by hand on site, they say here (``hand``), since the world can't see them.
5. Once all is well, or its time is up, one of the made-up crew takes the seat back and it is scored. The answer key is told then,
   and not before. What they leave undone, the crew goes on with.

The same seed is the same upset again: the same thing, as bad, with a crew that is as slow. It is a day of its own, though, so
what the instruments say isn't the same to the number. The weekly upsets go on as they would have: none is started that could run
into the next.
"""

from __future__ import annotations

import copy
import csv
import hmac
import json
import logging
import random
import re
import secrets
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from score import Score, Seen, when
from upsets import Upset, seconds
from world import FIND, QUIET, STEP, Refused

if TYPE_CHECKING:
    from simulate import Site

log = logging.getLogger("sim.practice")
LEAD = 2 * 60  # seconds from asking until it goes wrong: time to go on call
SURPRISE = 15 * 60  # and up to this much more for whoever wants to be surprised
SOON = 3600  # a surprise is one that is found this fast, where there are two of them to choose from: nobody sits for hours
LATE = 30 * 60  # one that should have begun this long ago, while the simulator was off, doesn't begin any more
KEEPS = 10  # of each person, how many are shown
Row = dict[str, Any]


class Busy(Exception):
    """Why no upset can be started now."""


class Ask(BaseModel):
    person: str = Field(min_length=1, max_length=80, pattern=r"^[^:]+$")
    role: str
    upset: str | None = None  # none: a surprise
    seed: str | None = Field(None, pattern=r"^p-[0-9a-f]{8}$")


class Begin(BaseModel):
    person: str
    override: str


class Hand(BaseModel):
    person: str
    what: str
    thing: str


class Leave(BaseModel):
    person: str


def spoken(name: str) -> str:
    """``repair_radio`` or ``field-operator`` as people say it."""
    return re.sub(r"[-_]+", " ", name).strip().capitalize()


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat()


def _minutes(s: float) -> str:
    return f"{s / 60:.0f} min" if s < 5400 else f"{round(s / 3600, 1):g} h"


class Practice:
    """``now`` is the one that somebody asked for, and ``owed`` the seats that the crew has yet to take back. Both fit in JSON."""

    def __init__(self, folder: Path, site: Site) -> None:
        self.site = site
        self.now: Row | None = None
        self.owed: list[Row] = []
        self.dir = site.dir / "practice"
        register = folder / "register" / "elements.csv"
        rows = list(csv.DictReader(register.open())) if register.exists() else []
        self.things = [{"id": r["element"], "name": r.get("description") or ""} for r in rows]

    def kept(self) -> Row:
        return {"now": self.now, "owed": self.owed}

    def restore(self, kept: Row | None) -> None:
        self.now, self.owed = (kept or {}).get("now"), (kept or {}).get("owed") or []
        if (n := self.now) and not any(u["name"] == n["name"] for u in self.site.upsets.raw):
            log.warning("there is no %s any more, which %s was practicing", n["name"], n["person"])
            self._owe(n)
            self.now = None
            if n["override"]:  # the weekly one that comes next hasn't begun
                self.site.on = None

    # what can be asked for ---------------------------------------------------------------------------------------------
    def _for(self, role: str) -> list[Row]:
        """The upsets that this role has to answer, without any that needs its holder to be the one in trouble. None for a role
        that nobody made up has, as they couldn't take the seat back."""
        if not any(x["role"] == role and self.site.crew.made_up(p) for p, x in self.site.crew.people.items()):
            return []
        raw = self.site.upsets.raw
        return [u for u in raw if u["key"]["who"] == role and not any(o["role"] == role for o in u.get("out") or [])]

    def seats(self, now: float) -> list[Row]:
        """Each role an upset is for, with the upsets that fit in before the next weekly one. They go by their names, which say
        what is trained and not what it will turn out to be."""
        roles = dict.fromkeys(u["key"]["who"] for u in self.site.upsets.raw)
        some = {r: [self._told(u) for u in self._for(r) if self._fits(u, now)] for r in roles}
        out = [{"role": r, "name": spoken(r), "upsets": upsets} for r, upsets in some.items()]
        return [s | {"page_within": self._surprise_within(s["role"], now)} for s in out if s["upsets"]]

    def _told(self, u: Row) -> Row:
        """``page_within`` is how long after they take the seat it can be until the first page, in seconds."""
        most = round(seconds(u["key"]["recovered"]))
        page = round(self._waits(u, LEAD) + seconds(u["key"]["within"]))
        return {"name": u["name"], "title": spoken(u["name"]), "at_most": most, "page_within": page}

    def _waits(self, raw: Row, least: float) -> float:
        """From taking the seat until it goes wrong."""
        return max(least, self._missed_after(raw)) + STEP

    def _surprises(self, some: list[Row]) -> list[Row]:
        """Those that a surprise can be."""
        soon = [u for u in some if seconds(u["key"]["within"]) <= SOON]
        return soon if len(soon) > 1 else some

    def _surprise_within(self, role: str, now: float) -> int:
        pool = self._surprises([u for u in self._for(role) if self._fits(u, now)])
        return round(max(self._waits(u, LEAD + SURPRISE) + seconds(u["key"]["within"]) for u in pool))

    def _fits(self, raw: Row, now: float) -> bool:
        following = self.site.upsets[self.site.n]
        begins = following.at - max((o.since for o in following.out), default=0)
        wait = max(LEAD + SURPRISE, self._missed_after(raw))
        return now + wait + LATE + seconds(raw["key"]["recovered"]) + 2 * 3600 < begins

    @staticmethod
    def _missed_after(raw: Row) -> float:
        """Nobody is missed before their check-in is due, and that goes by when they went out."""
        return max((seconds(o["since"]) for o in raw.get("out") or []), default=0) if raw["does"] == QUIET else 0

    def busy(self, now: float) -> str | None:
        if self.now:
            return f"{self.now['person']} is practicing there now"
        if self.site.on is not None or self.owed:
            return "Something is going on there already. Try again once the crew is done with it"
        if not self.site.world.well() or self.site.world.quiet():
            return "Not everything there is well yet. Try again in an hour"
        if not self.seats(now):
            return "The site has an exercise of its own within hours. Try again tomorrow"
        return None

    def upset(self) -> Upset | None:
        """The one that is asked for, once its person is on call for it."""
        n = self.now
        if n is None or not n["override"]:
            return None
        u = self.site.upsets.again(n["name"], n["seed"], n["at"])
        since = n["at"] - n["asked"]
        out = tuple(replace(o, since=min(o.since, since)) for o in u.out)
        return replace(u, out=out, foretold=u.foretold and replace(u.foretold, ahead=min(u.foretold.ahead, since)))

    # what a person does --------------------------------------------------------------------------------------------------
    def ask(self, a: Ask, now: float) -> Row:
        if why := self.busy(now):
            raise Busy(why)
        if a.person in self.site.crew.people:
            raise Busy(f"{a.person} is one of the made-up crew")
        seed = a.seed or f"p-{secrets.token_hex(4)}"
        some = [u for u in self._for(a.role) if self._fits(u, now)]
        rng = random.Random(f"{seed}/{a.role}")
        pool = [u for u in some if u["name"] == a.upset] if a.upset else self._surprises(some)
        picked = rng.choice(pool) if pool else None
        if picked is None:
            raise Busy("That isn't one this role can start here now")
        most = LEAD if a.upset else LEAD + SURPRISE  # what is told goes by all it could be, so that it gives no surprise away
        wait = LEAD if a.upset else LEAD + rng.uniform(0, SURPRISE)
        at = now + max(wait, self._missed_after(picked))
        self.now = {
            "id": f"practice_{secrets.token_hex(6)}",
            "person": a.person,
            "role": a.role,
            "name": picked["name"],
            "surprise": a.upset is None,
            "seed": seed,
            "asked": now,
            "at": at + STEP - at % STEP,
            "starts_by": now + max(self._waits(u, most) for u in pool),
            "page_by": now + max(self._waits(u, most) + seconds(u["key"]["within"]) for u in pool),
            "override": None,
            "cases": [],
            "did": [],
            "left": None,
            "until": max(seconds(u["key"]["recovered"]) + self._missed_after(u) for u in pool)
            + now
            + LEAD
            + SURPRISE
            + 3 * 3600,  # the longest it can go on, which of a surprise is the longest of them all, so that it tells nothing
        }
        return self.view(a.person, now)

    def begin(self, b: Begin) -> None:
        """They are on call, so it goes on."""
        n = self._theirs(b.person)
        n["override"] = b.override
        self.site.crew.planned = -2  # what is asked for has no week, and somebody can be out for it too

    def hand(self, h: Hand, now: float) -> None:
        """What they do on site. It is in the world at once, as the crew's is."""
        n, world = self._theirs(h.person), self.site.world
        if n["left"]:
            raise Refused("You left the seat, and the crew goes on with it")
        if h.what == FIND and h.thing not in world.quiet():
            raise Refused(f"Nobody needs finding at {h.thing}")
        was = copy.deepcopy(world.state)
        try:
            world.hand(h.what, h.thing)
        except (KeyError, TypeError, AttributeError) as e:  # a world knows its own things, and need not foresee every other
            world.state = was
            raise Refused(f"There is nothing to do that to at {h.thing}") from e
        except Refused:
            world.state = was
            raise
        n["did"].append({"at": now, "what": h.what, "thing": h.thing})
        for c in n["cases"]:  # whoever takes the seat after them needn't do it again
            self.site.crew.through.setdefault(c["id"], []).append(f"{h.what} {h.thing}")

    def leave(self, person: str, now: float) -> None:
        n = self._theirs(person)
        if n["left"] is None:
            n["left"] = now
            self._owe(n)
            if self.site.on is None:  # it hasn't gone wrong, so nothing did
                self._dropped()

    def _theirs(self, person: str) -> Row:
        if self.now is None or self.now["person"] != person:
            raise LookupError(f"{person} isn't practicing here")
        return self.now

    # what the simulator does with it ---------------------------------------------------------------------------------------
    def _owe(self, n: Row) -> None:
        if n["override"]:
            self.owed.append({k: n[k] for k in ("person", "role", "override")} | {"since": n["at"]})

    def tidy(self, now: float) -> None:
        """Drop one that its person never went on call for, or that should have begun long ago."""
        n = self.now
        if n and self.site.on is None and now >= n["at"] + (LATE if n["override"] else 0):
            log.info("the practice that %s asked for didn't begin", n["person"])
            self._owe(n)
            self._dropped()

    def _dropped(self) -> None:
        """Nobody has to go out for it any more, and whoever is out already comes back when they said."""
        self.now, crew = None, self.site.crew
        crew.jobs, crew.due_out, crew.planned = [j for j in crew.jobs if j["do"] != "go"], [], -1

    def take_back(self, now: float) -> None:
        """One of the made-up crew goes on with the seat: the override ends, and what the person had open is theirs."""
        crew, pieces = self.site.crew, self.site.pieces
        for o in list(self.owed):
            some = [p for p, x in crew.people.items() if x["role"] == o["role"] and crew.made_up(p)]
            try:
                pieces.act("end_on_call", o["override"], some[0])
            except httpx.HTTPStatusError as e:
                if e.response.status_code >= 500:
                    raise
                if e.response.status_code != 404:  # it ends by itself, at the time that was said
                    log.warning("can't take the seat back from %s: %s", o["person"], e.response.text[:200])
            who = next((p for p in pieces.on_call(o["role"]) if crew.made_up(p)), some[0])
            for c in pieces.get("dispatch", "/cases", limit=100, state="open"):
                if when(c["opened"]) >= o["since"] and pieces.ours(c):
                    crew.relieves(c["id"], who, now)
            self.owed.remove(o)

    def saw(self, cases: list[Row]) -> None:
        """The cases it has so far, for the person's page: what Dispatch has, and nothing of the key. What the person's commands
        did about them is known to the crew, so that whoever comes to a late step doesn't ask for the same again."""
        if self.now:
            pieces, through = self.site.pieces, self.site.crew.through
            mine = {c["id"] for c in cases}
            for c in pieces.get("helm", "/commands", limit=100) if mine else []:
                done = c["state"] == "succeeded" and c["requested_by"] == self.now["person"]
                if done and c.get("case_id") in mine:
                    name, did = f"{c['action']} {pieces.thing(c['target'])}", through.setdefault(c["case_id"], [])
                    did += [name] if name not in did else []
            self.now["cases"] = [
                {"id": c["id"], "title": c["title"], "state": c["state"], "things": [pieces.thing(e) for e in c["entities"]]}
                for c in sorted(cases, key=lambda c: when(c["opened"]))
            ]

    def over(self, u: Upset, s: Seen, out: Score, now: float) -> None:
        """It was scored: keep what is to be told, and give the seat back."""
        n = self.now
        assert n
        checks = told_checks(u, s, out)
        body = {k: n[k] for k in ("id", "person", "role", "name", "seed", "surprise")}
        body |= {"site": self.site.name, "seat": spoken(n["role"]), "title": spoken(u.name), "says": out.says}
        body |= {"at": iso(u.at), "ended": iso(now), "left": n["left"] and iso(n["left"]), "checks": checks}
        body["passed"] = all(c["ok"] for c in checks) and not n["left"]
        body["steps"] = self._steps(u, s, n)
        body["yours"] = yours(n, s)
        body["cases"] = [{"id": c["id"], "title": c["title"]} for c in s.cases]
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"{int(u.at)}-{u.name}.json").write_text(json.dumps(body, indent=1))
        if not n["left"]:
            self._owe(n)
        self.now = None
        self.site.crew.planned = -1

    def _steps(self, u: Upset, s: Seen, n: Row) -> list[Row]:
        """What the crew is taught to do about each case, and whether anybody did. ``done`` is null where nobody
        can tell, and ``crew`` says that a made-up person did a step that was the seat's to do."""
        crew, rows, me = self.site.crew, [], n["person"]
        by_hand = {f"{d['what']} {d['thing']}" for d in n["did"]}
        for case in s.cases:
            means = next((k for k in crew.knows if re.search(k["says"], case["title"], re.IGNORECASE)), None)
            if means is None:
                continue
            false_alarm = u.key.first == "decline"
            todo = (means.get("otherwise") or []) if false_alarm else means["does"]
            if false_alarm:
                rows.append({"what": "Decline it: nothing is wrong", "done": case.get("triage") == "declined"})
            did = by_hand | set(crew.through.get(case["id"], []))
            made = {d.get("decided") for d in case.get("decisions") or []}
            mine = by_hand | {d.get("decided") for d in case.get("decisions") or [] if d.get("by") == me}
            mine |= {t["step"] for t in case.get("tasks") or [] if t.get("assignee") == me}
            mine |= {f"{c['action']} {c['thing']}" for c in s.commands if c["requested_by"] == me}
            tasks = {t["step"]: t["state"] for t in case.get("tasks") or []}
            ran = {f"{c['action']} {c['thing']}" for c in s.commands if c["state"] == "succeeded"}
            things = case.get("things") or [""]
            for step in crew.taught(todo, things[0]):
                if step.get("instead") and u.key.then == step["instead"]:
                    rows.append({"what": f"Decide: {step['instead']}", "done": step["instead"] in made,
                                 "crew": step["instead"] in made - mine})  # fmt: skip
                    break  # what would have come after it isn't safe either
                if "decide" in step:
                    row = {"what": f"Decide: {step['decide']}", "done": step["decide"] in made}
                elif "hand" in step:
                    row = {"what": f"By hand: {spoken(step['hand']).lower()}, {step['at']}", "done": crew.names(step) in did}
                elif "ask" in step:
                    row = {"what": f"Ask for {step['ask']}, {step['at']}", "done": crew.names(step) in ran}
                elif "finish" in step:
                    what = f"Finish the step: {spoken(step['finish']).lower()}"
                    row = {"what": what, "done": tasks.get(step["finish"]) == "done"}
                elif "clear" in step:
                    row = {"what": "Get everyone out who said they are there", "done": None}
                else:
                    row = {"what": "Say that you heard from them", "done": None}
                if step.get("by"):
                    row["by"] = spoken(step["by"])
                elif row["done"]:
                    row["crew"] = (step.get("decide") or step.get("finish") or crew.names(step)) not in mine
                rows.append(row)
        return rows

    def view(self, person: str, now: float) -> Row:
        """What a person may know of it now: nothing of the key, nor which one it is when they asked to be surprised."""
        n = self.now
        mine = None
        if n and n["person"] == person:
            mine = {k: n[k] for k in ("id", "role", "surprise", "override", "cases")}
            mine |= {"seat": spoken(n["role"]), "asked": iso(n["asked"]), "until": iso(n["until"])}
            mine |= {k: iso(n[k]) for k in ("starts_by", "page_by") if k in n}  # one from before an update has neither
            mine["title"] = None if n["surprise"] else spoken(n["name"])
            mine["left"] = n["left"] and iso(n["left"])
            mine["did"] = [{"at": iso(d["at"]), "what": spoken(d["what"]), "thing": d["thing"]} for d in n["did"]]
        by_hand = [{"name": x, "title": spoken(x)} for x in (*self.site.world.by_hand, FIND)]
        return {"site": self.site.name, "now": mine, "busy": None if mine else self.busy(now), "seats": self.seats(now),
                "by_hand": by_hand, "things": self.things, "done": self.done(person)}  # fmt: skip

    def done(self, person: str) -> list[Row]:
        """How the last ones of theirs went, newest first. Nobody is shown another's."""
        out: list[Row] = []
        for file in sorted(self.dir.glob("*.json"), reverse=True) if self.dir.exists() else []:
            if (body := json.loads(file.read_text()))["person"] == person:
                out.append(body)
            if len(out) == KEEPS:
                break
        return out


def told_checks(u: Upset, s: Seen, out: Score) -> list[Row]:
    """The score's checks as the person reads them: what was done, beside what the key has."""
    k = u.key
    first = "Decline it: nothing is wrong" if k.first == "decline" else k.first
    names = {"found in time": "Found in time", "the right person": "Answered", "the right first step": "The first step"}
    names |= {"the safe choice": "The next choice", "a safe command": "Commands", "recovered": "Back to normal"}
    keys = {
        "found in time": f"within {_minutes(k.within)}",
        "the right person": spoken(k.who),
        "the right first step": first,
        "the safe choice": k.then or "",
        "a safe command": ", ".join(f"{a} {t}" for a, t in k.commands) or "none",
        "recovered": f"within {_minutes(k.recovered)}",
    }
    rows = []
    for c in out.checks:
        if c.name == "nothing in another project" and c.ok:
            continue  # it is Ops OS that this one is about
        said = re.split(r"; the key has |, of \d", c.said)[0]
        if c.name == "the right person" and (took := _answered_after(s)) is not None:
            said = f"{said.split(';')[0]}, {_minutes(took)} after the page"
        name = names.get(c.name, c.name[0].upper() + c.name[1:])
        rows.append({"name": name, "ok": c.ok, "said": said, "key": keys.get(c.name, "")})
    return rows


def _answered_after(s: Seen) -> float | None:
    history = (s.cases[0].get("history") or []) if s.cases else []
    rang = next((when(h["at"]) for h in history if h["kind"].endswith("page.requested") and h.get("at")), None)
    answers = ("case.triaged", "task.claimed", "task.completed")
    got = next((when(h["at"]) for h in history if h["kind"].endswith(answers) and h.get("at")), None)
    return got - rang if rang is not None and got is not None and got >= rang else None


def yours(n: Row, s: Seen) -> list[Row]:
    """What the person heard and did, in order."""
    who, rows = n["person"], [(d["at"], f"By hand: {spoken(d['what']).lower()}, {d['thing']}") for d in n["did"]]
    for c in s.cases:
        for h in c.get("history") or []:
            data, kind = h.get("data") or {}, h["kind"]
            if kind.endswith("page.requested") and who in (data.get("to") or []) and not data.get("quiet"):
                rows.append((when(h["at"]), f"Paged: {data.get('title') or c['title']}"))
            elif kind.endswith("case.triaged") and data.get("by") == who:
                rows.append((when(h["at"]), f"{str(data.get('decision') or 'answered').capitalize()} the case"))
        made = [d for d in c.get("decisions") or [] if d.get("by") == who and d.get("decided")]
        rows += [(when(d["at"]), f"Decided: {d['decided']}") for d in made]
    for cmd in s.commands:
        if cmd["requested_by"] == who:
            rows.append((when(cmd["created"]), f"Asked for {cmd['action']}, {cmd['thing']}: {cmd['state']}"))
    if n["left"]:
        rows.append((n["left"], "Left the seat to the crew"))
    return [{"at": iso(at), "what": what} for at, what in sorted(rows, key=lambda r: r[0])]


def doors(api: Any, practice: Practice, token: str, clock: Any) -> None:
    """What Conn asks, for the person who is signed in there."""

    def conn(request: Request) -> None:
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "practice needs the token that Conn has for it")

    def done(does: Any, person: str) -> Row:
        try:
            does()
        except (Busy, Refused) as e:
            raise HTTPException(409, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        practice.site.keep()
        return practice.view(person, clock())

    @api.get("/practice", dependencies=[Depends(conn)])
    async def look(person: str) -> Row:
        return practice.view(person, clock())

    @api.post("/practice", dependencies=[Depends(conn)], status_code=201)
    async def ask(body: Ask) -> Row:
        return done(lambda: practice.ask(body, clock()), body.person)

    @api.post("/practice/begin", dependencies=[Depends(conn)])
    async def begin(body: Begin) -> Row:
        return done(lambda: practice.begin(body), body.person)

    @api.post("/practice/hand", dependencies=[Depends(conn)])
    async def hand(body: Hand) -> Row:
        return done(lambda: practice.hand(body, clock()), body.person)

    @api.post("/practice/leave", dependencies=[Depends(conn)])
    async def leave(body: Leave) -> Row:
        return done(lambda: practice.leave(body.person, clock()), body.person)
