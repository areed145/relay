"""Run a synthetic site: its world, its control system, its upsets and its crew. It goes on until it is stopped.

    python sim/kit/simulate.py sim/toy --state /var/lib/sim-toy --seed 7

The first time, it writes a month of history to the historian, up to now. Then it steps the world as time passes,
tells the control system, which the site's own Relay reads, and once a week something goes wrong. When that is over it
is scored, and the score is in ``scores/`` in the state folder, with ``report.md`` for a person to read.

It can be stopped at any time. When it starts again, the world catches up, and what the instruments said meanwhile
goes to the historian. An upset that was due while it was off doesn't happen, and the report says so.

It knows nothing about speed: on a test setup, ``stand.py`` runs it and every piece on a clock that is faster.

``simulator.yaml`` in the site's folder says where things are. ``${NAME}`` there is read from the environment::

    site: toyfield
    namespace: toy
    history: 30d
    ports: {opcua: 8731, door: 8730}
    token: "${SIM_TOKEN}"                  # what Helm's adapter has to have to give an order
    historian: {url: "http://127.0.0.1:8786", org: home, bucket: readings, token: "${INFLUX_TOKEN}"}
    pieces: {conn: "http://127.0.0.1:8710", dispatch: ..., helm: ..., lattice: ...}
    tokens: {helm: "${HELM_TOKEN}"}
    people: {ana: "${CREW_ANA}"}           # each one's own token at Conn, where people sign in (its http.callers)
    sensors: {adsb: ..., radar: ...}       # for a world in which something moves: see sensors.py
    practice: "${SIMS_PRACTICE_TOKEN:-}"   # what Conn has to have to start an upset for somebody: see practice.py
    weather: true                          # a weather office at the door, /weather/alerts/active: see weather.py
    cameras: true                          # for a world that says what its cameras see, /cameras/<name>/now.png: see cameras.py
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import logging
import os
import re
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import HTTPException, Response

sys.path.insert(0, str(Path(__file__).resolve().parent))
import historian  # noqa: E402
from cameras import KEEPS, Recorder  # noqa: E402
from control import ControlSystem, Phones, door  # noqa: E402
from crew import Crew, Pieces  # noqa: E402
from practice import Practice, doors  # noqa: E402
from score import Score, Seen, by_the_clock, score, seen, told, when  # noqa: E402
from sensors import Radar, aircraft_json, turning  # noqa: E402
from upsets import Upset, Upsets, seconds  # noqa: E402
from weather import alerts_json  # noqa: E402
from world import FIND, STEP, Reading, clock, load  # noqa: E402

log = logging.getLogger("sim")
LOOK = 5.0  # seconds between two looks at the phones and the clock
BEHIND = 60 * STEP  # further behind than this, as after writing a month slowly, the world catches up once more
TELLS = 5 * 60  # for the word of a mode that changed meanwhile to get from the site's Relay to every piece
COMING = 90 * 60  # how long before one that was foretold somebody looks whether Conn shows it
SETTLES = 15 * 60  # how long after all is well an upset is still watched


def settings(folder: Path) -> dict[str, Any]:
    """``simulator.yaml``, with ``${VAR}`` and ``${VAR:-default}`` from the environment, as Relay's own files have them."""
    text = (folder / "simulator.yaml").read_text()
    got: dict[str, Any] = yaml.safe_load(re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", lambda m: os.environ.get(m[1]) or m[2] or "", text))
    return got


class Site:
    """One synthetic site. ``self.kept`` is what it writes down after every step, and starts again from."""

    def __init__(self, folder: Path, state: Path, seed: str, now: float) -> None:
        self.cfg, self.dir = settings(folder), state
        self.name: str = self.cfg["site"]
        (state / "scores").mkdir(parents=True, exist_ok=True)
        self.file = state / "state.json"
        old = json.loads(self.file.read_text()) if self.file.exists() else None
        if old and old["seed"] != seed:
            raise SystemExit(f"{state} is a site with seed {old['seed']}, not {seed}: use another folder, or that seed")
        self.start: float = old["start"] if old else now - now % STEP  # when the site began, and its history ends
        self.world = load(folder)(seed, self.start - seconds(self.cfg.get("history", "30d")))
        self.upsets = Upsets.read(folder, seed, self.start)
        people = self.cfg.get("people") or {}
        if locked := [p for p, token in people.items() if not token]:
            raise SystemExit(f"{folder / 'simulator.yaml'} names a token for {', '.join(locked)}, and it isn't set")
        self.pieces = Pieces(self.cfg["pieces"], self.cfg.get("tokens") or {}, self.cfg["namespace"], self.name, people)
        self.crew = Crew(yaml.safe_load((folder / "crew.yaml").read_text()), self.world, self.pieces, seed)
        self.phones = Phones()
        self.n = 0  # the next upset, or the one that is on
        self.on: dict[str, Any] | None = None  # what is known about the one that is on
        self.read = 0  # pages the crew has heard
        self.coming: list[str] | None = []  # what Conn showed of the next 12 hours, before one that was foretold
        self.seed = seed
        self.practice = Practice(folder, self)
        if old:
            parts = set(self.world.state)
            self.world.restore(old["world"])
            if lacks := parts - set(self.world.state):
                says = f"{self.file} is of an older version of this world, without {', '.join(sorted(lacks))}"
                raise SystemExit(f"{says}. Move {state} away to begin this site anew, with its history")
            self.crew.restore(old["crew"])
            self.phones.pages, self.n, self.on = old["pages"], old["n"], old["on"]
            self.read = len(self.phones.pages)
            self.practice.restore(old.get("practice"))
        self.recorder = Recorder(state / "cameras.jsonl", anew=old is None) if self.cfg.get("cameras") else None
        self.system = ControlSystem(self.world, self.cfg["ports"]["opcua"])
        for tag, changes in (old.get("words") or {}).items() if old else ():
            if tag in self.system.words:
                self.system.words[tag] = [(at, word) for at, word in changes]

    def keep(self) -> None:
        recent = [p for p in self.phones.pages if p["at"] >= self.world.at - 7 * 86400]
        body = {"seed": self.seed, "start": self.start, "world": self.world.kept(), "crew": self.crew.kept()}
        body["words"] = self.system.words
        fresh = self.file.with_suffix(".new")
        fresh.write_text(json.dumps(body | {"pages": recent, "n": self.n, "on": self.on, "practice": self.practice.kept()}))
        fresh.replace(self.file)

    # the world -------------------------------------------------------------------------------------------------------
    def words_missed(self, now: float) -> bool:
        """Look ahead for the words that changed while nobody was listening. True when there were any."""
        if not self.system.words:
            return False
        before = copy.deepcopy(self.system.words)
        ahead = type(self.world)(self.seed, self.world.at)
        ahead.restore(copy.deepcopy(self.world.kept()))
        for at, readings in ahead.until(now):
            self.system.heard(at, readings)
        return self.system.words != before

    def catch_up(self, now: float) -> int:
        """What the instruments said while nobody was listening goes straight to the historian."""
        h = self.cfg["historian"]
        rows, where = self._heard(now), (h["org"], h["bucket"], h.get("token", ""))
        n = historian.write(h["url"], self.name, self.world.tags, rows, *where)
        log.info("caught up to %s: %d readings", clock(self.world.at), n)
        if self.recorder and not (self.recorder.kept and self.recorder.kept[-1][0] >= self.world.at):
            # so that a camera has a picture before the next minute
            self.recorder.look(self.world, self.world.at, self.crew.passed)
        while self.on is None and self.upsets[self.n].at < self.world.at:
            u = self.upsets[self.n]
            self._write(Score(u.n, u.seed, u.name, f"missed, since the simulator was off: {u.says}", u.at, []))
            self.n += 1
        return n

    def _heard(self, now: float) -> Iterator[tuple[float, dict[str, Reading]]]:
        for at, readings in self.world.until(now):
            self.system.heard(at, readings)
            if self.recorder and at >= now - KEEPS:
                self.recorder.look(self.world, at, self.crew.passed)
            yield at, readings

    async def step(self, now: float) -> None:
        for at, readings in self.world.until(now):
            await self.system.tell(at, readings)
            self._goes_wrong(at)
            if self.recorder:  # after what went wrong, so that the picture of a minute has it
                self.recorder.look(self.world, at, self.crew.passed)

    def coming_up(self) -> Upset:
        """The upset that is on, or the next: one that somebody practices, or else the week's."""
        return self.practice.upset() or self.upsets[self.n]

    # the upset ---------------------------------------------------------------------------------------------------------
    def _goes_wrong(self, at: float) -> None:
        u = self.coming_up()
        if self.on is None and at >= u.at:
            self.world.go_wrong(u.does, u.thing, **u.how)
            self.crew.upset(u.seed)
            out = sorted(o["who"] for o in self.crew.out if o["at"] not in self.world.quiet())
            out += [
                f"the {role}, who never got there" for role in self.crew.due_out
            ]  # a case can't name them, and the score says so
            self.on = {"over": None, "holders": None, "did": len(self.crew.did), "commands": 0, "out": out, "there": None}
            self.on["coming"] = self.coming
        elif self.on is not None:
            if not self.world.well() or self.world.quiet():
                self.on["over"] = None
            elif self.on["over"] is None:
                self.on["over"] = at

    def look_ahead(self, now: float) -> None:
        """Before an upset that was foretold: what somebody in the crew sees in Conn of the next 12 hours."""
        u = self.coming_up()
        if u.n < 0:
            return  # whoever asked for it knows that it is coming
        if self.on is not None or u.foretold is None or not u.at - COMING <= now < u.at or self.coming is None:
            return
        if u.foretold.what in self.coming and "shift" in self.coming:
            return
        self.coming = self.pieces.ahead(self.pieces.on_call(u.key.who)[0])

    def watch(self, now: float) -> Score | None:
        """While an upset is on: who had the role when it was found, and whether it is over. Its score, once it is."""
        if self.on is None:
            return None
        u, s, seat = self.coming_up(), None, self.practice.now
        if self.on["holders"] is None or seat:
            cases = self.pieces.get("dispatch", "/cases", limit=50)
            some = [c for c in cases if when(c["opened"]) >= u.at and self.pieces.ours(c) and not by_the_clock(c)]
            self.practice.saw(some)
            found = min(some, key=lambda c: when(c["opened"]), default=None)
            if found and self.on["holders"] is None:
                if self.on.get("out"):
                    there = self.pieces.get("dispatch", f"/cases/{found['id']}/visits")
                    self.on["there"] = sorted(v["person"] for v in there["visits"])
                self.on["holders"] = self.pieces.on_call(u.key.who)
        over = self.on["over"]
        if (over and now >= over + SETTLES) or now >= u.deadline:
            pages, holders, crew = self.phones.pages, self.on["holders"] or [], list(self.crew.people)
            s = seen(u, self.pieces, pages, over, holders, crew, seat["person"] if seat else None)
            if now < u.deadline and (not s.cases or any(c["state"] == "open" for c in s.cases)):
                return None  # there is still time for the pieces to notice, or to close it
            s.out, s.there = self.on.get("out") or [], self.on.get("there")
            s.coming = None if seat else self.on.get("coming", [])
            return self._scored(u, s)
        return None

    def _scored(self, u: Upset, s: Seen) -> Score:
        assert self.on
        self.crew.comes_home(self.world.at)
        did = self.crew.did[self.on["did"] :]
        out = Score(u.n, u.seed, u.name, u.says, u.at, score(u, s, self.name, did), did, [c["id"] for c in s.cases])
        for place in self.world.quiet():  # nobody found them in time, and the next upset starts with all well
            self.world.hand(FIND, place)
        self.crew.jobs = [j for j in self.crew.jobs if j["do"] != "work"]
        self.on = None
        if u.n < 0:  # the weekly review is of the crew's, and this is for the person who was in it
            self.practice.over(u, s, out, self.world.at)
            return out
        self._write(out)
        (self.dir / "scores" / f"{u.n:03d}-{u.name}.seen.json").write_text(json.dumps(asdict(s), indent=1))
        self.n, self.coming = self.n + 1, []
        return out

    def _write(self, s: Score) -> None:
        (self.dir / "scores" / f"{s.n:03d}-{s.name}.json").write_text(json.dumps(s.kept(), indent=1))
        with (self.dir / "report.md").open("a") as f:
            f.write(told(s) + "\n\n")

    # a turn --------------------------------------------------------------------------------------------------------------
    async def turn(self, now: float) -> Score | None:
        self.practice.tidy(now)
        if self.on is None:
            self.crew.goes_out(self.coming_up(), now)
        await self.step(now)
        heard, self.read = self.phones.pages[self.read :], len(self.phones.pages)
        self.crew.hear(heard)
        await asyncio.to_thread(self.crew.look, now)
        try:
            await asyncio.to_thread(self.look_ahead, now)
            await asyncio.to_thread(self.practice.take_back, now)
            out = await asyncio.to_thread(self.watch, now)
        except httpx.HTTPError as e:  # a piece is away, and the next look asks again
            log.warning("can't look at how it goes: %s", type(e).__name__)
            out = None
        self.keep()
        return out


async def run(site: Site, scores: int | None) -> None:
    import uvicorn

    # A mode that changed meanwhile is said first, and only then come the readings, so that nobody takes planned work for trouble.
    missed = site.words_missed(time.time())
    await site.system.start()
    if missed:
        await asyncio.sleep(TELLS)
    while True:
        await asyncio.to_thread(site.catch_up, time.time())
        site.keep()
        if time.time() - site.world.at <= BEHIND:
            break
    await site.system.tell(site.world.at, site.world.readings())
    ports, token = site.cfg["ports"], site.cfg.get("token") or ""
    if not token:
        raise SystemExit("simulator.yaml needs a token, so that only Helm can give the control system an order")
    api = door(site.system, site.phones, token, time.time)
    sensors, moves = site.cfg.get("sensors") or {}, []
    if adsb := sensors.get("adsb"):

        @api.get("/adsb/data/aircraft.json")
        async def aircraft() -> dict[str, Any]:  # open to anyone who can reach it, as a receiver's is
            return aircraft_json(site.world, adsb, time.time())

    if site.cfg.get("weather"):

        @api.get("/weather/alerts/active")
        async def weather() -> dict[str, Any]:  # open to anyone, as a real office's is
            return alerts_json(site.upsets, site.n, time.time(), site.practice.upset())

    if asks := site.cfg.get("practice"):
        doors(api, site.practice, asks, time.time)

    if recorder := site.recorder:

        @api.get("/cameras/{camera}/{moment}.png")
        async def still(camera: str, moment: str) -> Response:  # open to anyone who can reach it: nothing in it is real
            at = time.time() if moment == "now" else float(moment) if moment.isdigit() else 0.0
            if (picture := recorder.picture(camera, at)) is None:
                raise HTTPException(404, "no picture from then")
            return Response(picture, media_type="image/png")

    if radar := sensors.get("radar"):
        dish = Radar(site.world, tuple(radar["at"]), radar["range"], seconds(radar["turn"]), radar["source"])
        moves.append(asyncio.create_task(turning(dish, radar["to"], time.time)))
    server = uvicorn.Server(uvicorn.Config(api, host=site.cfg.get("host", "127.0.0.1"), port=ports["door"], log_level="warning"))
    serving = asyncio.create_task(server.serve())
    done = 0
    try:
        while not any(t.done() for t in (serving, *moves)) and (scores is None or done < scores):
            if (out := await site.turn(time.time())) is not None:
                print(told(out), flush=True)
                done += 1
            await asyncio.sleep(LOOK)
        for t in moves:
            if t.done():
                t.result()  # what it fell over
    finally:
        for t in moves:
            t.cancel()
        server.should_exit = True
        await serving
        await site.system.field.stop()


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("folder", type=Path, help="the site's folder, with its simulator.yaml")
    p.add_argument("--state", type=Path, required=True, help="where it keeps the world, the crew and the scores")
    p.add_argument("--seed", required=True, help="what the whole exercise follows from")
    p.add_argument("--history-only", action="store_true", help="write the history up to now, and stop")
    p.add_argument("--scores", type=int, help="stop after this many upsets were scored")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    for loud in ("httpx", "asyncua"):
        logging.getLogger(loud).setLevel(logging.WARNING)
    site = Site(a.folder, a.state, a.seed, time.time())
    if a.history_only:
        site.catch_up(time.time())
        site.keep()
        return
    asyncio.run(run(site, a.scores))


if __name__ == "__main__":
    main()
