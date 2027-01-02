"""The people of a synthetic site: made up, on shift, and as slow and as wrong as people are.

They only know what Ops OS tells them. A page rings someone's phone; they open the case in Conn, accept or decline it,
do its steps, go and put right by hand what has to be, ask Helm for what the control system has to do, approve what
someone else asked for, and hand over what is open when their shift ends. What they do goes by what the case *says*,
from ``knows`` in the site's ``crew.yaml``, and not by what is really wrong. So when a case says the wrong thing, or
rings the wrong person, the wrong thing gets done.

    people:
      ana: {phone: anas_phone, role: operator}
      sam: {phone: sams_phone, role: supervisor}
      dee: {phone: dees_phone, role: operator, real: true}   # a real person has this place: the kit leaves it alone
    habits:
      answers: [2m, 9m]        # from the page to the answer
      works: [4m, 12m]         # on each step
      late: {chance: 0.1, by: [15m, 30m]}      # sometimes much later
      wrong: {chance: 0.05}                    # sometimes they take it for something else
    knows:
      - says: "stopped"                        # a pattern in the case's title
        unless: {reading: "{thing}.flow", above: 50}   # what they see for themselves, that makes it a false alarm
        otherwise: [{hand: calibrate}]         # and what they then do, besides declining it
        does: [{decide: Overload}, {hand: reset}, {ask: pump.start}]

``{thing}`` is what the case is about. A step can name another with ``at``, or several. ``{finish: tow}`` completes the step
``tow`` of the case's process in Dispatch, and ``by: tow_crew`` leaves a step to whoever has that role: they do it once Dispatch
has paged them about the case and they have claimed it, and until then it waits.

``rounds:`` is the work that Dispatch starts by the clock, in the same form as ``knows``, and nobody takes an alarm for it.
``reads`` beside ``finish`` is what they write on that step's form, by its fields: an answer, or ``{usually: 60, sometimes: 12,
chance: 0.05}``, which now and then is a bad one.

``{together: [[...], [...]]}`` is what several teams do at the same time, each list by one of them, as in the branches of a
process. It is the last step, since what comes after the branches is another step of the case, which pages whoever has it.

``{clear: everyone}`` gets whoever the case says is there out, and says so for them. ``{heard: them}`` says that whoever missed a
check-in was heard from. Somebody who is out at a place themselves (``out`` in ``upsets.yaml``) says that they are all right when
their phone asks, and that they are out when they leave.

Whoever is paged about a case that somebody has already, because a step of it is late, looks at it afresh and does what *they*
make of it, instead of the one who had it.

Before they put their hands on something that they then ask Helm to start, they say in Conn that they are at work on it, each for
themselves, so that nobody starts it meanwhile, and that they are done when they are. What Helm says starts again takes what it
asks for: why it stopped, and that they checked what its policy lists. Whoever approves it says so too.

Everything they do goes through Conn as themselves, so a real person can take any place at any time.
"""

from __future__ import annotations

import logging
import random
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from cameras import Pass
from upsets import Upset, seconds
from world import DAY, Refused, World

log = logging.getLogger("sim.crew")
MINUTE = 60.0
SHIFTS = 10 * MINUTE  # how often they look at the clock
THERE = 20 * MINUTE  # how long they stay where they put something right by hand
TRIES = 3  # times someone asks for the same command before giving up
_LINK = re.compile(r"/(case|command|handover)/([^/?#]+)$|/#/(out)$")


class Pieces:
    """The pieces' HTTP APIs, as whoever stands before Conn has them, and whoever checks afterwards."""

    def __init__(
        self, urls: dict[str, str], tokens: dict[str, str], namespace: str, site: str, people: dict[str, str] | None = None
    ) -> None:
        self.urls, self.tokens, self.namespace, self.site = urls, tokens, namespace, site
        self.people = people or {}  # each one's own token at Conn, where people sign in
        self.http = httpx.Client(timeout=120)  # two seconds, on the fast clock of stand.py
        self._names: dict[str, str] = {}

    def _headers(self, piece: str, who: str | None = None) -> dict[str, str]:
        token = self.people.get(who or "") or self.tokens.get(piece)
        return {"Authorization": f"Bearer {token}"} if token else {}

    def get(self, piece: str, path: str, **params: Any) -> Any:
        r = self.http.get(f"{self.urls[piece]}{path}", params=params, headers=self._headers(piece))
        r.raise_for_status()
        return r.json()

    def act(self, action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        """What a person does in Conn."""
        body = {"action": action, "target": target, "viewer": viewer, "fields": fields}
        r = self.http.post(f"{self.urls['conn']}/api/act", json=body, headers=self._headers("conn", viewer))
        r.raise_for_status()
        return r.json()

    def ahead(self, who: str) -> list[str] | None:
        """What Conn shows somebody of the next 12 hours: the kind of each row, and what is expected by its name. None
        where Conn doesn't let them look, as beside the homes, where the crew may read next to nothing."""
        ask = {"viewer": who, "project": self.namespace}
        r = self.http.get(f"{self.urls['conn']}/api/ahead", params=ask, headers=self._headers("conn", who))
        if r.status_code == 403:
            return None
        r.raise_for_status()
        return [x for row in r.json()["rows"] for x in (row["kind"], row["what"])]

    def case(self, case_id: str) -> dict[str, Any]:
        got: dict[str, Any] = self.get("dispatch", f"/cases/{case_id}")
        return got

    def asked(self, who: str, entity: str, action: str, case_id: str, since: float) -> dict[str, Any] | None:
        """The command that someone asked for already about a case, since a time. Somebody else's is another matter."""
        got: list[dict[str, Any]] = self.get("helm", "/commands", target=entity)
        want = (who, action, case_id)
        same = (c for c in got if (c["requested_by"], c["action"], c.get("case_id")) == want)
        return next((c for c in same if datetime.fromisoformat(c["created"]).timestamp() >= since), None)

    def on_call(self, role: str) -> list[str]:
        got: list[str] = self.get("dispatch", "/api/on-call", role=role)[0]["people"]
        return got

    def entity(self, thing: str) -> str:
        ref = f"element={self.site}/{thing}"
        found: list[str] = self.get("lattice", f"/api/ns/{self.namespace}/lookup", ref=ref)["entities"]
        return found[0]

    def thing(self, entity: str) -> str:
        """What the site calls an entity: ``W-1``. An entity of another site is given as its id."""
        if entity not in self._names:
            try:
                records = self.get("lattice", f"/api/ns/{self.namespace}/entities/{entity}")["members"]
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 404:
                    raise
                records = []
            names = [value for r in records for scheme, value in r["identifiers"] if scheme == "element"]
            here = [n.partition("/")[2] for n in names if n.startswith(f"{self.site}/")]
            self._names[entity] = here[0] if here else entity
        return self._names[entity]

    def has(self, entity: str) -> bool:
        """Whether an entity is one of this site's."""
        return self.thing(entity) != entity

    def ours(self, case: dict[str, Any]) -> bool:
        """Whether a case is of this site: it came from here, or is about something here."""
        return (case.get("data") or {}).get("site") == self.site or any(self.has(e) for e in case["entities"])


Job = dict[str, Any]
# what a step in crew.yaml can say
STEPS = {"decide", "instead", "hand", "ask", "finish", "clear", "heard", "at", "by", "together", "reads"}


def each(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every step, those of teams that work at the same time as well."""
    return [x for s in steps for x in (each([y for team in s["together"] for y in team]) if "together" in s else [s])]


class Crew:
    """``jobs`` is what is on their minds, and ``did`` what they have done; both fit in JSON, so that they outlive a restart."""

    def __init__(self, raw: dict[str, Any], world: World, pieces: Pieces, seed: str) -> None:
        self.people: dict[str, dict[str, Any]] = raw["people"]
        self.knows: list[dict[str, Any]] = raw["knows"]
        self.rounds: list[dict[str, Any]] = raw.get("rounds") or []
        known = self.knows + self.rounds
        for todo in (t for k in known for t in (k["does"], k.get("otherwise") or [])):
            if any("together" in s for s in todo[:-1]):
                raise ValueError("crew.yaml: what teams do together comes last")
        for step in (s for k in known for s in [*k["does"], *each(k["does"]), *(k.get("otherwise") or [])]):
            if unknown := set(step) - STEPS:  # YAML reads ``on`` as true, for one
                raise ValueError(f"crew.yaml: a step has {unknown}, and takes {', '.join(sorted(STEPS))}")
        self.habits: dict[str, Any] = raw["habits"]
        self.world, self.pieces, self.seed = world, pieces, seed
        self.jobs: list[Job] = []
        self.did: list[dict[str, Any]] = []
        self.met: list[str] = []  # cases, commands and handovers somebody already knows of
        self.came: dict[str, str] = {}  # who of each role was paged about a case and has come, as ``<case>/<role>``
        self.through: dict[str, list[str]] = {}  # what was done about each case, by hand and by command
        self.out: list[dict[str, Any]] = []  # who is out at a place, with the id of what they said in Dispatch
        self.due_out: list[str] = []  # the roles that somebody was to go out for, and hasn't yet
        self.locks: list[dict[str, Any]] = []  # the holds for work that are on now: whose, on what, and for which case
        self.passed: list[Pass] = []  # who came to a place and left it, in the last two days, for the cameras at a gate
        self.planned = -1  # the last upset that somebody went out for
        self.looked = 0.0
        self.turns = 0

    def kept(self) -> dict[str, Any]:
        who = {
            "jobs": self.jobs,
            "did": self.did,
            "met": self.met,
            "came": self.came,
            "through": self.through,
            "out": self.out,
            "passed": self.passed,
            "locks": self.locks,
            "planned": self.planned,
        }
        return who | {"due_out": self.due_out, "turns": self.turns, "seed": self.seed}

    def restore(self, kept: dict[str, Any]) -> None:
        self.seed, self.came = kept.get("seed", self.seed), kept.get("came", {})
        self.through = kept.get("through", {})
        self.locks = kept.get("locks", [])
        self.out, self.planned = kept.get("out", []), kept.get("planned", -1)
        self.passed = [(at, place, came) for at, place, came in kept.get("passed", [])]
        self.due_out = kept.get("due_out", [])
        self.jobs, self.did, self.met, self.turns = kept["jobs"], kept["did"], kept["met"], kept["turns"]

    def made_up(self, who: str) -> bool:
        return who in self.people and not self.people[who].get("real")

    def upset(self, seed: str) -> None:
        """Another upset begins. Its own seed says how slow and how wrong they are, whatever they did in the weeks before."""
        self.seed, self.turns = seed, 0

    def goes_out(self, u: Upset, now: float) -> None:
        """Whoever an upset finds out at a place goes there some time before it."""
        if u.out and self.planned < u.n and now >= u.at - max(o.since for o in u.out):
            self.planned, self.due_out = u.n, [o.role for o in u.out]
            for o in u.out:
                go = {"role": o.role, "at": o.at, "stays": o.stays, "note": o.note}
                self.jobs.append({"do": "go", "who": o.role, "ref": o.at, "due": u.at - o.since, "go": go})

    def comes_home(self, now: float) -> None:
        """All is over, so nobody is out any more."""
        for o in list(self.out):
            self._ends(o["visit"], o["who"], now)
        self._unlocks(now)
        self.jobs = [j for j in self.jobs if j["do"] not in ("go", "safe", "leave")]
        self.met = [m for m in self.met if not m.endswith("/")]  # a reminder that nobody answered is over too
        self.due_out = []

    def _ends(self, visit: str, who: str, now: float) -> None:
        """Somebody is out of there. When Dispatch won't have it, they were out already, such as by a real person's word."""
        try:
            self.pieces.act("end_visit", visit, who)
        except httpx.HTTPStatusError as e:
            if e.response.status_code >= 500:
                raise
            self._note(now, who, f"couldn't end {visit}: {e.response.text[:200]}", refused=True)
        for o in (o for o in self.out if o["visit"] == visit):
            self._passes(now, o["at"], False)
        self.out = [o for o in self.out if o["visit"] != visit]

    def _locks(self, step: dict[str, Any], who: str, ref: str, now: float) -> None:
        """They say that they are at work on it. Where that is refused, they go on without it."""
        try:
            entity = self.pieces.entity(step["at"])
            hold = self.pieces.act("hold", entity, who, on="thing", for_work=True, reason=f"{step['hand']} by hand")
        except httpx.HTTPStatusError as e:
            if e.response.status_code >= 500:
                raise
            return self._note(now, who, f"couldn't hold {step['at']}: {e.response.text[:200]}", case=ref, refused=True)
        self.locks = [x for x in self.locks if x["id"] != hold["id"]]  # asking again gives the hold they have
        self.locks.append({"id": hold["id"], "who": who, "ref": ref, "at": step["at"]})
        self._note(now, who, f"at work on {step['at']}, so nobody starts it", case=ref)

    def _unlocks(self, now: float, ref: str | None = None, at: str | None = None) -> None:
        """Whoever held something is done there, for one case and one thing when they are given, and takes their own hold off."""
        for lock in self.locks:
            if ref in (None, lock["ref"]) and at in (None, lock["at"]):
                lock["done"] = True
        self._lifts(now)

    def _lifts(self, now: float) -> None:
        """Lift the holds of whoever is done. One that may still be on is tried again at the next turn, whatever was in the way:
        a hold that nobody takes off would stop every start after this one."""
        for lock in [x for x in self.locks if x.get("done")]:
            try:
                self.pieces.act("lift_hold", lock["id"], lock["who"], reason="Done, and everybody is clear of it")
                self._note(now, lock["who"], f"done at {lock['at']}", case=lock["ref"])
            except httpx.HTTPError as e:
                if not isinstance(e, httpx.HTTPStatusError) or e.response.status_code >= 500 or self._held(lock["id"]):
                    if not lock.get("tried"):
                        self._note(now, lock["who"], f"couldn't lift the hold on {lock['at']} yet: {e}", refused=True)
                    lock["tried"] = True
                    continue
            self.locks.remove(lock)

    def _held(self, hold: str) -> bool:
        """Whether a hold is still on, as far as anybody knows."""
        try:
            return any(h["id"] == hold for h in self.pieces.get("helm", "/holds", limit=1000))
        except httpx.HTTPError:
            return True

    def _passes(self, at: float, place: str, came: bool) -> None:
        self.passed = [*(p for p in self.passed if p[0] > at - 2 * DAY), (at, place, came)]

    def silent(self, who: str) -> bool:
        """Whether something happened to them, so that they hear and say nothing."""
        return any(o["who"] == who and o["at"] in self.world.quiet() for o in self.out)

    # habits --------------------------------------------------------------------------------------------------------
    def _chance(self) -> random.Random:
        self.turns += 1
        return random.Random(f"{self.seed}/crew/{self.turns}")

    def _takes(self, what: str, may_be_late: bool = True) -> float:
        rng, (least, most) = self._chance(), map(seconds, self.habits[what])
        late = self.habits.get("late") or {}
        if what == "answers" and rng.random() < late.get("chance", 0) and may_be_late:
            least, most = map(seconds, late["by"])
        return rng.uniform(least, most)

    def _reads(self, form: dict[str, Any]) -> dict[str, Any]:
        """What they write on a form."""
        out, rng = {}, self._chance()
        for field, says in form.items():
            if isinstance(says, dict):
                says = says["sometimes"] if rng.random() < says["chance"] else says["usually"]
            out[field] = says
        return out

    def _note(self, at: float, who: str, what: str, **more: Any) -> None:
        self.did.append({"at": at, "who": who, "what": what, **more})
        log.info("%s %s", who, what)

    # a turn --------------------------------------------------------------------------------------------------------
    def hear(self, pages: list[dict[str, Any]]) -> None:
        """Take in what rang. Each phone is one person's, and each rings about one case, command or handover."""
        whose = {p["phone"]: who for who, p in self.people.items()}
        for page in pages:
            who, link = whose.get(page["phone"]), _LINK.search(page["link"])
            if not (page["rings"] and who and self.made_up(who) and link):
                continue
            if self.silent(who):
                continue
            about, ref = link[1] or link[3], link[2] or ""
            if f"{who}/{ref}" in self.met:
                continue
            self.met.append(f"{who}/{ref}")
            do = {"case": "answer", "command": "approve", "handover": "take", "out": "safe"}[about]
            # Late with a check-in would be a case of its own, scored as the upset's: for that, an upset has somebody go quiet
            self.jobs.append({"do": do, "who": who, "ref": ref, "due": page["at"] + self._takes("answers", do != "safe")})

    def look(self, now: float) -> None:
        """Do what is due. What can't be done, because a piece doesn't answer, is tried again a minute later."""
        if now >= self.looked + SHIFTS:
            self.looked = now
            self._try({"do": "shift", "who": "everyone", "ref": "", "due": now}, now)
        self._lifts(now)
        for job in [j for j in self.jobs if j["due"] <= now]:
            if job not in self.jobs:
                continue  # somebody has just taken it over
            self.jobs.remove(job)
            self._try(job, now)

    def _try(self, job: Job, now: float) -> None:
        do: Callable[[Job, float], None] = getattr(self, f"_{job['do']}")
        try:
            do(job, now)
        except httpx.HTTPStatusError as e:
            if e.response.status_code < 500:
                self._note(now, job["who"], f"couldn't {job['do']} {job['ref']}: {e.response.text[:200]}", refused=True)
                return
            self._again(job, now)
        except httpx.HTTPError:
            self._again(job, now)

    def _again(self, job: Job, now: float, wait: float = MINUTE) -> None:
        if job["do"] != "shift":
            self.jobs.append(job | {"due": now + wait})

    # out at a place ----------------------------------------------------------------------------------------------------
    def _go(self, job: Job, now: float) -> None:
        go = job["go"]
        who = next((p for p in self.pieces.on_call(go["role"]) if self.made_up(p)), None)
        if who is None:
            self.due_out = [r for r in self.due_out if r != go["role"]]
            return  # a real person has that place, and goes out by themselves
        until, place = datetime.fromtimestamp(now + go["stays"], UTC).isoformat(), self.pieces.entity(go["at"])
        made = self.pieces.act("start_visit", place, who, until=until, site=self.pieces.site, note=go["note"])
        self.out.append({"visit": made["id"], "who": who, "at": go["at"]})
        self._passes(now, go["at"], True)
        self.due_out = [r for r in self.due_out if r != go["role"]]
        self._note(now, who, f"went out to {go['at']}")
        self.jobs.append({"do": "leave", "who": who, "ref": made["id"], "due": now + go["stays"] - 5 * MINUTE})

    def _safe(self, job: Job, now: float) -> None:
        self.met = [m for m in self.met if m != f"{job['who']}/"]  # they are asked again at the next one
        for o in self.out:
            if o["who"] == job["who"] and not self.silent(o["who"]):
                self.pieces.act("check_in", o["visit"], o["who"])
                self._note(now, o["who"], f"checked in from {o['at']}")

    def _leave(self, job: Job, now: float) -> None:
        for o in [o for o in self.out if o["visit"] == job["ref"]]:
            if self.silent(o["who"]):
                return self._again(job, now)
            self._ends(o["visit"], o["who"], now)
            self._note(now, o["who"], f"is out of {o['at']}")

    # what they do ----------------------------------------------------------------------------------------------------
    def _round(self, case: dict[str, Any]) -> dict[str, Any] | None:
        """What they know of the work that a case is for, when Dispatch started it by the clock."""
        if "routine" not in (case.get("data") or {}):
            return None
        return next((k for k in self.rounds if re.search(k["says"], case["title"], re.IGNORECASE)), None)

    def _meaning(self, title: str) -> tuple[dict[str, Any] | None, bool]:
        """What someone makes of a case, and whether that is what they were taught."""
        right = next((k for k in self.knows if re.search(k["says"], title, re.IGNORECASE)), None)
        others = [k for k in self.knows if k is not right]
        rng = self._chance()
        if right and others and rng.random() < (self.habits.get("wrong") or {}).get("chance", 0):
            return rng.choice(others), False
        return right, True

    def _sees(self, unless: dict[str, Any] | None, thing: str) -> bool:
        """Whether what they see for themselves makes it a false alarm. Somebody who takes a case for something else may look for
        a reading that the thing doesn't have, and then sees nothing that says so."""
        value = self.world.readings().get(unless["reading"].replace("{thing}", thing)) if unless else None
        if not unless or value is None:
            return False
        return unless.get("above", float("-inf")) < float(value) < unless.get("below", float("inf"))

    def _answer(self, job: Job, now: float) -> None:
        case, who = self.pieces.case(job["ref"]), job["who"]
        self.met = [m for m in self.met if m != f"{who}/{job['ref']}"]  # a later page about it is news again
        if case["state"] != "open":
            return
        if not case.get("triage") and self._free(case, who):
            return self._takes_it(case, who, now)
        if case.get("triage") != "pending":
            return self._joined(case, who, now)
        thing = next((self.pieces.thing(e) for e in case["entities"]), "")
        means, right = self._meaning(case["title"])
        if means and self._sees(means.get("unless"), thing):
            self.pieces.act("decline_case", job["ref"], who, reason="It isn't so: I looked at the readings")
            todo = means.get("otherwise") or []
            slip = {} if right else {"meant": self._meant(todo, thing, "decline")}
            self._note(now, who, f"declined '{case['title']}'", case=job["ref"], as_taught=right, **slip)
        else:
            self.pieces.act("accept_case", job["ref"], who)
            todo = means["does"] if means else []
            slip = {} if right else {"meant": self._meant(todo, thing)}
            self._note(now, who, f"accepted '{case['title']}'", case=job["ref"], as_taught=right, lost=means is None, **slip)
        self._begin(who, job["ref"], todo, thing, now)

    def _free(self, case: dict[str, Any], who: str) -> dict[str, Any] | None:
        """The step of a case that nobody has to accept first, and that nobody has taken yet."""
        ready = (t for t in case["tasks"] if t["state"] == "ready" and t.get("queue") == self.people[who]["role"])
        return next((t for t in ready if not t.get("escalated")), None)

    def _takes_it(self, case: dict[str, Any], who: str, now: float) -> None:
        task = self._free(case, who)
        assert task
        self.pieces.act("claim_task", task["id"], who)
        thing = next((self.pieces.thing(e) for e in case["entities"]), "")
        known = self.rounds + self.knows  # a round's words may be an alarm's too
        means = next((k for k in known if re.search(k["says"], case["title"], re.IGNORECASE)), None)
        self._note(now, who, f"took '{case['title']}'", case=case["id"], lost=means is None)
        self._begin(who, case["id"], means["does"] if means else [], thing, now)

    def _meant(self, todo: list[dict[str, Any]], thing: str, first: str | None = None) -> dict[str, Any]:
        """What a slip leads to, for the score to know it by: the first decision and the commands of what they took it for."""
        first = first or next((s["decide"] for s in todo if "decide" in s), None)
        asks = [[s["ask"], at] for s in todo if "ask" in s for at in self._things(s.get("at", "{thing}"), thing)]
        return {"first": first, "asks": asks}

    def _begin(self, who: str, ref: str, todo: list[dict[str, Any]], thing: str, now: float, **more: Any) -> None:
        if todo:
            steps = self._placed(todo, thing)
            if more.get("again"):  # they go on from where the one before them got to
                steps = [s for s in steps if self.names(s) not in self.through.get(ref, [])]
            if not steps:
                return
            self.jobs.append({"do": "work", "who": who, "ref": ref, "steps": steps, "due": now + self._takes("works")} | more)

    def taught(self, todo: list[dict[str, Any]], thing: str) -> list[dict[str, Any]]:
        """All the steps of some knowledge, each team's too, with what each is done at."""
        return self._placed(each(todo), thing)

    def _placed(self, todo: list[dict[str, Any]], thing: str) -> list[dict[str, Any]]:
        """The steps, each with what it is done at."""
        out = []
        for s in todo:
            if "together" in s:
                out.append({"together": [self._placed(team, thing) for team in s["together"]], "at": thing})
            else:
                out += [s | {"at": at} for at in self._things(s.get("at", "{thing}"), thing)]
        return out

    def _joined(self, case: dict[str, Any], who: str, now: float) -> None:
        """Somebody has the case, and one of its steps is for this one's role: their own step, or one that is late."""
        role, ref = self.people[who]["role"], case["id"]
        theirs = [t for t in case["tasks"] if t["state"] in ("ready", "claimed") and t.get("queue") == role]
        if not theirs or who == case["data"].get("assignee"):
            return
        if not any(t.get("escalated") for t in theirs):
            self.came[f"{ref}/{role}"] = who
            self._own_part(case, who, role, now)
            for t in (t for t in theirs if t["state"] == "ready"):
                self.pieces.act("claim_task", t["id"], who)
                self._note(now, who, f"took '{t.get('title') or t['step']}'", case=ref)
            return
        if self._takes_over(who, ref, {t["step"] for t in theirs if t.get("escalated")}, now):
            return
        self._afresh(case, who, now)

    def _own_part(self, case: dict[str, Any], who: str, role: str, now: float) -> None:
        """A real person has the case, so nobody made up has all of it in mind: a team that is paged does its own part."""
        holder, title = case["data"].get("assignee"), case["title"]
        if holder is None or self.made_up(holder):
            return
        means = next((k for k in self.knows if re.search(k["says"], title, re.IGNORECASE)), None)
        thing = next((self.pieces.thing(e) for e in case["entities"]), "")
        steps = [s for s in self.taught(means["does"] if means else [], thing) if s.get("by") == role]
        there = [s for s in case["tasks"] if s["state"] in ("ready", "claimed")]
        last = next((i for i, s in enumerate(steps) if s.get("finish") in [t["step"] for t in there]), None)
        todo = [{k: v for k, v in s.items() if k != "by"} for s in steps[: last + 1 if last is not None else 0]]
        todo = [s for s in todo if "finish" not in s or s["finish"] in [t["step"] for t in there]]
        todo = [s for s in todo if self.names(s) not in self.through.get(case["id"], [])]
        if todo:
            job = {"do": "work", "who": who, "ref": case["id"], "steps": todo, "again": who}
            self.jobs.append(job | {"due": now + self._takes("works")})

    def relieves(self, ref: str, who: str, now: float) -> None:
        """Somebody made up goes on with a case that a real person leaves."""
        case = self.pieces.case(ref)
        if case["state"] != "open":
            return
        if case.get("triage") == "pending" or (not case.get("triage") and self._free(case, who)):
            self.jobs.append({"do": "answer", "who": who, "ref": ref, "due": now + self._takes("answers", False)})
        else:
            self._afresh(case, who, now)

    def _afresh(self, case: dict[str, Any], who: str, now: float) -> None:
        """Look at a case that somebody else had, and do what this one makes of it."""
        ref = case["id"]
        if any(j["do"] == "work" and j["ref"] == ref and j.get("again") == who for j in self.jobs):
            return  # they are at it already
        thing = next((self.pieces.thing(e) for e in case["entities"]), "")
        means, right = self._round(case), True
        if means is None:
            means, right = self._meaning(case["title"])
        todo: list[dict[str, Any]] = []
        if means:
            todo = (means.get("otherwise") or []) if self._sees(means.get("unless"), thing) else means["does"]
        slip = {} if right else {"meant": self._meant(todo, thing)}
        self._note(now, who, f"looked again at '{case['title']}'", case=ref, as_taught=right, lost=means is None, **slip)
        if means:
            self.jobs = [j for j in self.jobs if not (j["do"] == "work" and j["ref"] == ref)]
            self._begin(who, ref, todo, thing, now, again=who)

    def _takes_over(self, who: str, ref: str, late: set[str], now: float) -> bool:
        """One team's part of a case is late while others are at theirs: who was paged does that part alone."""
        work = [j for j in self.jobs if j["do"] == "work" and j["ref"] == ref]
        part = [j for j in work if any(s.get("finish") in late for s in j["steps"])]
        if not part or len(part) == len(work) or any("together" in s for j in work for s in j["steps"]):
            return False
        self.jobs = [j for j in self.jobs if j not in part]
        for j in part:
            steps = [{k: v for k, v in s.items() if k != "by"} for s in j["steps"]]
            self.jobs.append(j | {"who": who, "again": who, "steps": steps, "due": now + self._takes("works")})
        self._note(now, who, f"took over: {', '.join(sorted(late))}", case=ref)
        return True

    @staticmethod
    def names(step: dict[str, Any]) -> str:
        return f"{step.get('hand') or step.get('ask')} {step['at']}"

    @staticmethod
    def _things(at: str | list[str], thing: str) -> list[str]:
        return [t.replace("{thing}", thing) for t in ([at] if isinstance(at, str) else at)]

    def _work(self, job: Job, now: float) -> None:
        """The next thing they do about a case. Once somebody else has the case, it is theirs to do."""
        case, step, wait = self.pieces.case(job["ref"]), job["steps"][0], self._takes("works")
        who = job.get("again") or (case["data"].get("assignee") if case["state"] == "open" else None) or job["who"]
        if (role := step.get("by")) and self.people.get(who, {}).get("role") != role:
            if (came := self.came.get(f"{job['ref']}/{role}")) is None:
                return self._again(job, now)  # until Dispatch has told them, and they have come
            who = came
        if not self.made_up(who):
            return self._unlocks(now, job["ref"])  # a real person goes on by themselves
        job = job | {"who": who}
        if "together" in step:
            for team in step["together"]:
                self.jobs.append(job | {"steps": team, "due": now + self._takes("works")})
            return
        if "decide" in step:
            tasks, made = case["tasks"], [d for d in case.get("decisions") or [] if d.get("decided")]
            task = next((t for t in tasks if t["state"] in ("ready", "claimed") and t.get("decision")), None)
            if task is None and job.get("again") and made:
                if step["decide"] not in [d["decided"] for d in made]:
                    self.pieces.act("decide_case", job["ref"], who, decided=step["decide"], why="I looked at it again")
                    self._note(now, who, f"decided otherwise: {step['decide']}", case=job["ref"])
            elif task is None:
                if any(t["state"] in ("ready", "claimed") for t in tasks):  # not there yet
                    return self._again(job, now)
            elif step["decide"] in (task.get("unsafe") or {}):  # the page says why not, before what it costs
                other = step.get("instead")
                if other:
                    self.pieces.act("complete_task", task["id"], who, decision={"decided": other})
                self._note(now, who, f"decided: {other or 'nothing'}, as '{step['decide']}' isn't safe now", case=job["ref"])
                return  # what they would have done next isn't safe either
            elif (own := step["decide"] in (options := task["decision"].get("options") or []) or not options) or (
                step["decide"] not in [d["decided"] for d in made]
            ):
                why = {} if own else {"why": "That is how it looks to me"}  # they took it for something else
                self.pieces.act("complete_task", task["id"], who, decision={"decided": step["decide"], **why})
                self._note(now, who, f"decided: {step['decide']}", case=job["ref"])
        elif "finish" in step:
            named = [t for t in case["tasks"] if t["step"] == step["finish"]]
            if (task := next((t for t in named if t["state"] in ("ready", "claimed")), None)) is not None:
                read = {"result": self._reads(step["reads"])} if "reads" in step else {}
                self.pieces.act("complete_task", task["id"], who, **read)
                self._note(now, who, f"finished: {step['finish']}", case=job["ref"], **read)
            elif not named and case["state"] == "open":  # not there yet
                return self._again(job, now)
        elif "hand" in step:
            starts = any(s.get("ask") and s["at"] == step["at"] for s in job["steps"][1:])
            if starts and not step.get("locked"):
                self._locks(step, who, job["ref"], now)
                return self._again(job | {"steps": [step | {"locked": True}, *job["steps"][1:]]}, now, wait)
            try:
                self.world.hand(step["hand"], step["at"])
                self.through.setdefault(job["ref"], []).append(self.names(step))
                self._passes(now, step["at"], True)
                self._passes(now + THERE, step["at"], False)
                self._note(now, who, f"did by hand: {step['hand']} at {step['at']}", case=job["ref"])
            except Refused as e:
                self._note(now, who, f"couldn't {step['hand']} at {step['at']}: {e}", case=job["ref"], refused=True)
            self._unlocks(now, job["ref"], step["at"])
        elif "clear" in step:
            there = self.pieces.get("dispatch", f"/cases/{job['ref']}/visits")["visits"]
            for v in (v for v in there if not self.silent(v["person"])):
                self._ends(v["id"], who, now)
                self._note(now, who, f"got {v['person']} out of {v['place_name']}", case=job["ref"])
        elif "heard" in step:
            if visit := case["data"].get("visit_id"):
                self.pieces.act("check_in", visit, who)
                self._note(now, who, f"heard from {case['data'].get('person')}", case=job["ref"])
        elif "ask" in step:
            if not self._asked(job, step, now):
                return
        rest = job["steps"][1:]
        if rest:
            self.jobs.append(job | {"steps": rest, "due": now + wait})

    def _asked(self, job: Job, step: dict[str, Any], now: float) -> bool:
        """Ask Helm, then wait for what comes of it. True once there is nothing more to wait for."""
        who, what = job["who"], f"{step['ask']} {step['at']}"
        if "command" not in step:
            step.setdefault("since", now)
            entity = self.pieces.entity(step["at"])
            made = self.pieces.asked(
                who, entity, step["ask"], job["ref"], step["since"]
            )  # it may have got there without an answer
            if made is None:
                fields = {"action": step["ask"], "case_id": job["ref"], "reason": self._why(job["ref"], step["at"])}
                restart = step.get("restart") or self._takes_checks(entity, step["ask"], job["ref"])
                made = self.pieces.act("request_command", entity, who, **fields, **self._checks(restart))
            self._note(now, who, f"asked for {what}", case=job["ref"], command=made["id"])
            step = step | {"command": made["id"], "tries": step.get("tries", 0) + 1}
            self._again(job | {"steps": [step, *job["steps"][1:]]}, now)
            return False
        command = self.pieces.get("helm", f"/commands/{step['command']}")
        if command["state"] in ("pending", "running"):
            self._again(job, now)
            return False
        if command["state"] == "succeeded":
            self.through.setdefault(job["ref"], []).append(self.names(step))
            return True
        why = "; ".join(command.get("reasons") or []) or command["state"]
        self._note(now, who, f"didn't get {what}: {why}", case=job["ref"], refused=True)
        if command.get("restart") and not step.get("restart"):  # now they know what to check, which isn't a try
            learned = {k: v for k, v in step.items() if k not in ("command", "since")} | {
                "restart": command["restart"],
                "tries": 0,
            }
            self._again(job | {"steps": [learned, *job["steps"][1:]]}, now)
            return False
        if step["tries"] >= TRIES:
            return True
        step = {k: v for k, v in step.items() if k not in ("command", "since")}
        self._again(job | {"steps": [step, *job["steps"][1:]]}, now, self._takes("works"))
        return False

    def _why(self, ref: str, thing: str) -> str:
        """Why it stopped, as far as they know, and that it may start."""
        case = self.pieces.case(ref)
        made = [d["decided"] for d in case.get("decisions") or [] if d.get("decided")]
        return f"{case['title']}. {'We found: ' + made[0] + '. ' if made else ''}{thing} is ready for it"

    def _takes_checks(self, entity: str, action: str, ref: str) -> dict[str, Any] | None:
        """What Helm says that a start takes, before it is asked for. Beside the homes the crew may not read that, and then what
        Helm says to their first request tells them."""
        try:
            offers = self.pieces.get("helm", "/actions", target=entity, case_id=ref)
        except httpx.HTTPStatusError as e:
            if e.response.status_code >= 500:
                raise
            return None
        return next((a.get("restart") for a in offers if a["action"] == action), None)

    @staticmethod
    def _checks(restart: dict[str, Any] | None) -> dict[str, Any]:
        """What somebody says they checked, when it starts something again: all that the policy has them check."""
        return {"checked": [c["id"] for c in restart["checks"]]} if restart else {}

    def _approve(self, job: Job, now: float) -> None:
        command = self.pieces.get("helm", f"/commands/{job['ref']}")
        if command["state"] != "pending":
            return
        self.pieces.act("approve_command", job["ref"], job["who"], note="Go ahead", **self._checks(command.get("restart")))
        self._note(now, job["who"], "approved a command", command=job["ref"])

    # shifts ----------------------------------------------------------------------------------------------------------
    def _shift(self, job: Job, now: float) -> None:
        """Whoever's shift is over offers what they have open to whoever is on."""
        roles = {p["role"] for p in self.people.values()}
        on = {role: self.pieces.on_call(role) for role in roles}
        for who, person in self.people.items():
            if not self.made_up(who) or who in on[person["role"]] or f"{who}/leaving" in self.met:
                continue
            draft = self.pieces.get("dispatch", "/handovers/draft", **{"for": who})
            if not (draft.get("cases") or draft.get("tasks") or draft.get("commands")):
                continue
            titles = "; ".join(c["title"] for c in draft.get("cases") or [])
            note = {"summary": f"Still open: {titles}" if titles else "Steps still open"}
            made = self.pieces.act("offer_handover", "", who, role=person["role"], note=note)
            self.met.append(f"{who}/leaving")
            self._note(now, who, "offered what is open to the next shift", handover=made["id"])

    def _take(self, job: Job, now: float) -> None:
        offer = self.pieces.get("dispatch", f"/handovers/{job['ref']}")
        if offer["state"] != "offered":
            return
        self.pieces.act("accept_handover", job["ref"], job["who"])
        self.met = [m for m in self.met if m != f"{offer['by']}/leaving"]
        self.came = {k: job["who"] if came == offer["by"] else came for k, came in self.came.items()}  # their steps are too
        self._note(now, job["who"], f"took over from {offer['by']}", handover=offer["id"])
