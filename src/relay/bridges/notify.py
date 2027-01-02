"""Notify bridge: chosen messages become pages, on whatever a site's people carry, with a link into Conn.

Dispatch decides who is told, when and in what words, and publishes it as ``work.<site>.page.*``; this bridge knows
how to reach each person. A ``page: true`` route delivers such a message as it is::

    - name: pager
      type: notify
      channels:                                 # the services pages go through (:mod:`relay.bridges.channels`)
        ntfy: {type: ntfy, url: "https://ntfy.field.example", token_env: NTFY_TOKEN}
        teams: {type: teams, webhooks: {control-room: "${TEAMS_CONTROL_ROOM}"}}
        email: {type: email, host: smtp.field.example, from: "Ops OS <ops@field.example>"}
      people:                                   # person -> the ways to reach them, each a channel and an address there
        jo:
          - {ntfy: northfield-jo}
          - {email: jo@field.example, when: failed}         # only if no way above took the page
          - {teams: control-room, when: unanswered}         # only once nobody answered the first page
      everyone: []                              # ways for a page to someone who isn't in ``people``
      links:                                    # where a tap goes, by what the page is about
        case: "https://conn.field.example/m/#/case/{case_id}"
        triage: "https://conn.field.example/m/#/"
        command: "https://conn.field.example/m/#/command/{command_id}"
        reach: "https://conn.field.example/m/#/reach/{test}"    # a test page: opening it says it arrived
      routes:
        - {match: "work.*.page.*", page: true}

At a leaf, ``from_hub: [ntfy, email]`` also goes by what people chose at the hub, on the channels whose addresses mean the same
here. This list's ways stay for when none of those took a page.

``neighbors: [barn]`` names sites whose pagers stand in for this one's: when none of a person's ways took a page, each is asked in
turn to send it, by the ways it has for that person. A neighbor's pager does that if it has ``stand_in: true``. A page that one
took isn't tried again here, since it is most often the same phone, and a neighbor never passes one on. It needs a link between
the sites that carries ``rpc.relay.<neighbor>.page.send``, and the same names for people at both.

A person can put their own ways in place of these (:mod:`relay.reach`), on any channel that doesn't say ``choose: false``
(a webhook has to say ``choose: true``).

One channel for everybody can be written shorter, as ``target``, with ``phones`` for ``people`` and ``services`` for
``everyone``::

      target:
        type: homeassistant                     # Home Assistant's phone app
        url: http://homeassistant.local:8123
        token_env: LAKE_HA_TOKEN
        phones: {adam: [mobile_app_adams_phone]}   # person -> notify.<service>, one or more

A page message carries ``to`` (people), ``title``, ``message``, ``tag`` (the same tag replaces the page already on the
phone), ``about``, ``quiet`` (no sound), ``withdraw`` (take it away) and ``final`` (the page is over). One that is
delivered late, because Relay or the channel was down, is first checked against what came after it: if a later message
rings the same person about the same tag, or ends it, only the later one is delivered. So an alarm that cleared
while the pager was down is a short note, not a page and then a note.

Any other kind can still be a page of its own, sent to ``everyone``, with the route's templates::

      routes:
        - match: relay.*.site.quiet
          when: {status: quiet}                 # payload fields that must match (a list: any of them)
          title: "{site} went quiet"
          message: "Last heard {last_seen}"
          link: "https://conn.lake.home/m/#/"

A message whose payload says ``exercise: true`` is about a project that isn't real. It goes only to the people it names, by ways
that are theirs, and never to ``everyone``: when they have none, it is left out, and the log says so.

Templates name the payload's top-level fields and ``site``, ``kind``, ``event``, ``correlation`` and ``entity``; such a
page is tagged with the message's correlation.

A ``webhook`` channel posts JSON to any other pager with an HTTP API (an SMS gateway, a public address system), and
``body`` shapes the JSON::

        sms:
          type: webhook
          url: https://sms.example.com/send
          token_env: SMS_TOKEN                  # sent as ``Authorization: Bearer``
          body: {number: "{address}", text: "{title}: {message} {link}"}

Without ``body`` the JSON has ``to``, ``address``, ``title``, ``message``, ``link``, ``tag``, ``priority``, ``quiet``
and ``withdraw``. A ``body`` that doesn't say ``{withdraw}`` can't take a page away, so a withdrawal isn't sent there.

Every way is tried, and a retry goes only to those that failed. The bridge reads through a durable consumer, so a
page isn't lost while Relay restarts.

Sending a notification is delivery, so it is a bridge's job; calling any other Home Assistant service is control and
belongs to Helm.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from itertools import groupby
from typing import Any

import httpx
from pydantic import TypeAdapter

from ..client import Reject
from ..durables import follow
from ..envelope import Envelope
from ..store import ReachRow
from ..subjects import check_pattern, check_token, matches
from . import Bridge
from .channels import AT_ONCE, PAGE_SEND, Channel, Neighbor, Page, Undelivered
from .channels import build as build_channel
from .templating import fields, fill, wanted

WHENS = ("always", "failed", "unanswered")
TAGS_KEPT = 10_000  # pages still open, whose ways are remembered, so what follows goes there too
RETRIES_KEPT = 1000  # messages whose delivery failed part way, remembered so a retry rings only who wasn't reached
STORE_WAIT_S = 1.0  # for a person's own ways; past it a page goes by the last ones read, or the site's
NOTES_WAITING = 200  # outcomes waiting for a store that is stuck; past it they are dropped
DONE_KEPT = 1000  # messages that were delivered, remembered in case the broker didn't hear so and sends one again
Key = tuple[str, str, str]  # what went where: tag, channel, address


@dataclass(frozen=True, slots=True)
class Way:
    """One way to reach someone: an address on a channel, and when it is used."""

    channel: str
    address: str
    when: str = "always"  # or ``failed``: no way before it took the page; ``unanswered``: nobody answered the first one


@dataclass(frozen=True, slots=True)
class NotifyRoute:
    match: str
    title: str = "{site}: {kind}"
    message: str = ""
    link: str | None = None
    when: dict[str, Any] = field(default_factory=dict)
    page: bool = False


class NotifyBridge(Bridge):
    type = "notify"

    def __init__(self, *args: Any, client: httpx.AsyncClient | None = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.routes = [
            NotifyRoute(
                check_pattern(r["match"]),
                r.get("title", "{site}: {kind}"),
                r.get("message", ""),
                r.get("link"),
                dict(r.get("when") or {}),
                bool(r.get("page", False)),
            )
            for r in self.options.get("routes", [])
        ]
        self.channels, self.people, self.everyone = self._ways(client)
        self.from_hub = [str(c) for c in _list(self.options.get("from_hub") or [])]
        if unknown := set(self.from_hub) - set(self.channels):
            raise ValueError(f"bridge {self.name!r}: from_hub names {sorted(unknown)}, which it has no channel for")
        self.neighbors = self._neighbors()
        self.stand_in = self.options.get("stand_in") is True
        self.last: dict[str, dict[str, str]] = {name: {} for name in self.channels}  # what each channel's service last said
        self._own: dict[str, ReachRow] | None = None  # what people chose, as last read: None until it was
        # a thread of its own for the store: one that hangs must not hold the shared ones, which look up host names
        self._store_thread = ThreadPoolExecutor(1, thread_name_prefix=f"relay-{self.name}-reach")
        self._own_lock = threading.Lock()
        self._reading: Future[None] | None = None
        self._read_from = 0.0
        self._store_ok = True  # so a store that is down is logged once, not once a page
        self._left_out: set[tuple[str, str]] = set()  # person and channel, logged once too
        self._noting: set[Future[None]] = set()
        self._asked: dict[Key, asyncio.Task[None]] = {}  # site, message id and person -> how a neighbor's page went
        self._done: dict[str, None] = {}  # ids of messages that were delivered
        self._room = {name: asyncio.Semaphore(AT_ONCE) for name in self.channels}
        self._went: dict[tuple[str, str], list[Way]] = {}  # tag and person -> the ways that took a page about it
        self.links = {str(k): str(v) for k, v in (self.options.get("links") or {}).items()}
        self.late = timedelta(seconds=float(self.options.get("late_after_s", 30)))
        self.settle = float(self.options.get("settle_s", 2))
        self._settled = 0.0
        self._reached: dict[str, set[Key]] = {}  # message id -> (tag, channel, address) already delivered

    def _neighbors(self) -> list[str]:
        """The channels to the sites that stand in for this one's pager."""
        names = []
        for site in _list(self.options.get("neighbors") or []):
            if check_token(str(site), "neighbor") == (self.relay and self.relay.source.site):
                raise ValueError(f"bridge {self.name!r}: {site} can't be its own neighbor")
            name = f"neighbor-{site}"
            if name in self.channels:
                raise ValueError(f"bridge {self.name!r}: {name} is there twice")
            self.channels[name] = Neighbor(name, str(site), self.relay)
            names.append(name)
        return names

    def _ways(self, client: httpx.AsyncClient | None) -> tuple[dict[str, Channel], dict[str, list[Way]], list[Way]]:
        """The config's channels, and the ways to reach each person and everyone."""
        given = self.options.get("channels")
        if not given and (self.options.get("people") or self.options.get("everyone")):
            raise ValueError(f"bridge {self.name!r}: people and everyone need channels; a target has phones and services")
        if given and self.options.get("target"):
            raise ValueError(f"bridge {self.name!r}: give channels and people, or the shorter target, not both")
        try:
            if not given:
                target: dict[str, Any] = {"type": "homeassistant"} | dict(self.options.get("target") or {})
                kind = str(target["type"])
                channels = {kind: build_channel(kind, target, client)}
                phones = dict(target.get("phones") or {})
                people = {str(who): [Way(kind, str(a)) for a in _list(where)] for who, where in phones.items()}
                everyone = [Way(kind, str(a)) for a in target.get("services") or []]
                for way in [*everyone, *(w for ways in people.values() for w in ways)]:
                    channels[kind].check(way.address)
                return channels, people, everyone
            channels = {str(name): build_channel(str(name), dict(o or {}), client) for name, o in dict(given).items()}
        except ValueError as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        listed: dict[str, Any] = self.options.get("people") or {}
        people = {str(who): self._read_ways(str(who), ways, channels) for who, ways in listed.items()}
        return channels, people, self._read_ways("everyone", self.options.get("everyone") or [], channels)

    def _read_ways(self, who: str, given: Any, channels: dict[str, Channel]) -> list[Way]:
        ways = []
        for w in _list(given):
            where = {k: v for k, v in w.items() if k != "when"} if isinstance(w, dict) else {}
            when = str(w.get("when", "always")) if where else ""
            if len(where) != 1 or when not in WHENS:
                raise ValueError(
                    f"bridge {self.name!r}: a way to reach {who} is one channel and an address there, such as "
                    f"{{ntfy: a-topic}}, and maybe when: {' or '.join(WHENS[1:])}"
                )
            [(channel, address)] = where.items()
            if channel not in channels:
                raise ValueError(f"bridge {self.name!r}: {who} is on {channel!r}, which isn't one of its channels")
            try:
                channels[channel].check(str(address))
            except ValueError as e:
                raise ValueError(f"bridge {self.name!r}, {who}: {e}") from None
            ways.append(Way(str(channel), str(address), when))
        try:
            self.check_ways(who, ways)
        except ValueError as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        return ways

    def check_ways(self, who: str, ways: list[Way]) -> None:
        if unknown := {w.when for w in ways} - set(WHENS):
            raise ValueError(f"when is one of {', '.join(WHENS)}, not {', '.join(sorted(unknown))}")
        if ways and ways[0].when != "always":
            raise ValueError(f"the first way to reach {who} must be for every page")

    def usable(self, who: str, kept: Any) -> list[Way]:
        """The ways someone chose that the config still allows. Without the first, the next is for every page."""
        ways: list[Way] = []
        for w in kept if isinstance(kept, list) else []:
            try:
                way = Way(w["channel"], w["address"], w["when"] if ways else "always")
                if not isinstance(way.address, str) or way.when not in WHENS:
                    raise ValueError("not a way")
                self.channels[way.channel].check(way.address)
            except (KeyError, TypeError, ValueError):
                gone = (who, str(w.get("channel")) if isinstance(w, dict) else "")
                if gone not in self._left_out:
                    self._left_out.add(gone)
                    self.log.warning("%s chose a way on %r that this site doesn't have now", *gone)
                continue
            ways.append(way)
        return ways

    def chosen(self, who: str, kept: Any, *, exercise: bool = False) -> list[Way]:
        """The ways a page to someone who chose their own goes. What they chose at the hub may need the hub, or the internet, and
        the site may have neither: then the site's own ways for them are tried too, or everyone's. One they keep for when nobody
        answered is among those, if the site has it for every page."""
        ways = self.usable(who, kept)
        if self.from_hub and ways:
            had = {(w.channel, w.address) for w in ways if w.when != "unanswered"}
            ways += [
                Way(w.channel, w.address, "unanswered" if w.when == "unanswered" else "failed")
                for w in self.people.get(who) or ([] if exercise else self.everyone)
                if (w.channel, w.address) not in had
            ]
        return ways

    # -- what a message says ---------------------------------------------------------------------------------------
    def pages(self, env: Envelope) -> list[Page]:
        subject = str(env.subject)
        values = fields(env)
        out: list[Page] = []
        for r in self.routes:
            if not matches(r.match, subject) or not wanted(r.when, values):
                continue
            if r.page:
                out += self._addressed(env, values)
                continue
            link_template = r.link or self.options.get("link") or ""
            title, message, link = fill(r.title, values), fill(r.message, values), fill(str(link_template), values)
            out.append(Page(title, message, link, env.correlation or env.id, exercise=bool(values.get("exercise")), id=env.id))
        return out

    def _addressed(self, env: Envelope, values: dict[str, Any]) -> list[Page]:
        """A message that is a page already: one for each person it is to. One without ``to`` isn't a page."""
        to = values.get("to")
        if not isinstance(to, list):
            return []
        template = self.links.get(str(values.get("about", "case"))) or self.options.get("link") or ""
        return [
            Page(
                title=str(values.get("title", "")),
                message=str(values.get("message", "")),
                link=fill(str(template), values),
                tag=str(values.get("tag") or env.correlation or env.id),
                to=str(person),
                priority=str(values.get("priority", "normal")),
                quiet=bool(values.get("quiet")),
                withdraw=bool(values.get("withdraw")),
                unanswered=values.get("reason") in ("unanswered", "overdue"),
                update=env.subject.event == "updated",
                cleared=env.subject.event == "cleared",
                exercise=bool(values.get("exercise")),
                id=env.id,
            )
            for person in to
        ]

    # -- getting it there ------------------------------------------------------------------------------------------
    async def own(self, who: str, *, exercise: bool = False) -> list[Way]:
        """The ways someone chose for themselves, or none. A store that fails or hangs holds up a page for a second at most,
        and the next not at all: it goes by what was last read. Raises when nothing ever was and there is no other way."""
        if self.store is None or not who:
            return []
        await self._read_own()
        if self._own is None:
            if self.people.get(who) or (self.everyone and not exercise):
                return []
            raise Undelivered(f"can't read how {who} chose to be reached yet")  # so the page is tried again
        row = self._own.get(who)
        return self.chosen(who, row.ways, exercise=exercise) if row else []

    async def _read_own(self) -> None:
        if self.store is None:
            return
        clock = asyncio.get_running_loop().time
        if self._reading is None or self._reading.done():
            try:
                self._reading, self._read_from = self._store_thread.submit(self._read), clock()
            except RuntimeError:  # closed: Relay is stopping
                return
        left = self._read_from + STORE_WAIT_S - clock()
        if left > 0:  # else the store is stuck, which one page found out for all of them
            await asyncio.wait({asyncio.wrap_future(self._reading)}, timeout=left)

    def _read(self) -> None:
        assert self.store is not None
        try:
            rows = self.store.reaches()
        except Exception as e:
            if self._store_ok:
                self.log.warning("can't read how people chose to be reached (%s): using what was last read", type(e).__name__)
            self._store_ok = False
            return
        self._store_ok = True
        with self._own_lock:
            had = self._own or {}
            # no row is ever deleted, so one that isn't in an older read was saved while it ran
            self._own = had | {r.person: r for r in rows if r.person not in had or had[r.person].version <= r.version}

    def changed(self, row: ReachRow) -> None:
        """Someone just changed their ways through this Relay: pages go by them even if the store fails next."""
        with self._own_lock:
            if self._own is not None:
                self._own = {**self._own, row.person: row}

    def _now(self, page: Page, own: list[Way] | None) -> list[Way]:
        return own or self.people.get(page.to) or ([] if page.exercise else self.everyone)

    def ways(self, page: Page, own: list[Way] | None = None) -> list[Way]:
        """The ways to a page's person, or everyone's when it names nobody we know, that this page may go. An exercise's page to
        somebody made up has none, which is no fault."""
        found = self._now(page, own)
        if not found and page.exercise:
            self.log.info("exercise page %r to %s: left out, as it has nobody here to reach", page.title, page.to or "everyone")
            return []
        if not found:
            where = "people" if self.options.get("channels") else "target.phones"
            raise Reject(f"no phone for {page.to or 'this page'}: add it to the {self.name!r} bridge's {where}")
        if page.update or page.cleared:  # it follows a page: a way that page didn't go has nothing to follow
            went = self._went.get((page.tag, page.to), [])
            ways = [w for w in found if w.when == "always" and w not in went] + went
        else:
            ways = [w for w in found if w.when != "unanswered" or page.unanswered]
        if page.asked or not page.to:
            return ways
        there = {w.channel for w in ways}
        return [*ways, *(Way(n, page.to, "failed") for n in self.neighbors if n not in there)]

    async def send(self, page: Page, reached: set[Key], tries: dict[Key, asyncio.Task[Undelivered | None]]) -> None:
        """Try every way not yet ``reached``, side by side, then raise the first failure, so one bad phone silences or
        delays no other. A way for when the others failed doesn't stop the retries: whoever it reached may not be looking
        there. ``tries`` are the message's own, so two people who share an address get one page."""
        follows = page.update or page.cleared
        by_neighbor = (page.tag, "", page.to)
        if by_neighbor in reached:  # and the message came again for somebody else in it
            return
        before = list(self._went.get((page.tag, page.to), []))
        failed: list[Undelivered] = []
        missed: list[Way] = []
        took = handed = False

        async def use(way: Way) -> None:
            nonlocal took, handed
            key = (page.tag, way.channel, way.address)
            if key not in reached:
                if key not in tries:
                    tries[key] = asyncio.create_task(self._try(page, way))
                problem = await tries[key]
                self._note(page, way, problem)
                if problem:
                    missed.append(way)
                    # one they no longer have may well be broken: it isn't worth a retry
                    if (way.channel, way.address) in now or way.channel in self.neighbors and way in before:
                        failed.append(problem)
                    return
                reached.add(key)
            elif key in tries:  # someone else has the same address
                self._note(page, way, None)
            took = True
            if way.channel in self.neighbors:
                handed = True
                way = replace(way, when="always")  # what follows goes there too: the page may be on another phone
            went = self._went.setdefault((page.tag, page.to), [])
            if way not in went:
                went.append(way)
                _trim(self._went, TAGS_KEPT)

        own = await self.own(page.to, exercise=page.exercise)
        now = {(w.channel, w.address) for w in self._now(page, own)}
        ways = [w for w in self.ways(page, own) if self.channels[w.channel].shows(page)]
        for fallback, group in groupby(ways, key=lambda w: w.when == "failed" and (not follows or w.channel in self.neighbors)):
            if not fallback:
                await asyncio.gather(*(use(w) for w in group))
                continue
            for way in group:
                # a neighbor is for when a way of theirs didn't work, and not for what none of them would show
                if not took and (missed or way.channel not in self.neighbors):
                    await use(way)
        if handed and not (follows and any(w in before for w in missed)):
            reached.add(by_neighbor)  # most often the same phone, so the other ways aren't tried again
        elif failed:
            raise failed[0]

    async def asked(self, env: Envelope) -> dict[str, Any]:
        """Send a page for a neighbor that couldn't. An error is its answer when nobody took it here either. Asked for the same
        page again, because the answer was lost or slow, it says how the first time went. With ``known``, a list of people, it
        sends nothing, and says who of them it has no way to reach."""
        if isinstance(people := env.data.get("known"), list):
            await self._read_own()
            own = self._own or {}
            found = {p for p in people if self.people.get(p) or self.everyone or p in own and self.usable(p, own[p].ways)}
            return {"unknown": [p for p in people if p not in found]}
        page = TypeAdapter(Page).validate_python({**env.data, "asked": True})
        if not page.to or not page.tag:
            raise ValueError("a neighbor's page names one person and has a tag")
        key = (env.source.site, page.id or env.id, page.to)  # one about a piece that stopped is from no message
        if key not in self._asked:
            self.log.info("page %r to %s: %s couldn't send it", page.title, page.to, env.source.site)
            self._asked[key] = asyncio.create_task(self._stand_in(page))
            _trim(self._asked, DONE_KEPT)
        try:
            await asyncio.shield(self._asked[key])
        except Exception:
            self._asked.pop(key, None)  # so the next time is another try
            raise
        return {}

    async def _stand_in(self, page: Page) -> None:
        reached: set[Key] = set()
        try:
            await self.send(page, reached, {})
        except Undelivered:
            if not reached:
                raise
        if not reached and not (page.update or page.cleared or page.withdraw):
            raise Undelivered(f"nobody here to reach for {page.to}")

    async def deliver(self, page: Page, way: Way) -> Undelivered | None:
        """Send a page one way, whatever that way is for, and keep how it went."""
        problem = await self._try(page, way)
        if note := self._note(page, way, problem):
            await asyncio.wait({asyncio.wrap_future(note)}, timeout=STORE_WAIT_S)
        return problem

    def _note(self, page: Page, way: Way, problem: Undelivered | None) -> Future[None] | None:
        """Keep how a way went for its person, so Conn can say when a page wouldn't reach them. No page waits for it."""
        if self.store is None or not page.to or way.channel in self.neighbors:
            return None
        if len(self._noting) >= NOTES_WAITING:
            self.log.warning("can't keep how a page to %s went: the store is stuck", page.to)
            return None
        now = datetime.now(UTC).isoformat(timespec="milliseconds")
        what = {"problem": str(problem), "failed": now} if problem else {"sent": now, "problem": None, "failed": None}
        try:
            note = self._store_thread.submit(self._keep, partial(self.store.note_try, page.to, way.channel, way.address, **what))
        except RuntimeError:  # closed: Relay is stopping, and the page is sent all the same
            return None
        self._noting.add(note)
        note.add_done_callback(self._noting.discard)
        return note

    def _keep(self, note: Callable[[], None]) -> None:
        try:
            note()
        except Exception as e:
            self.log.warning("can't keep how a page went (%s)", type(e).__name__)

    async def _try(self, page: Page, way: Way) -> Undelivered | None:
        """Send a page one way, and say what went wrong. A channel that hangs has only so many pages waiting on it."""
        async with self._room[way.channel]:
            now = datetime.now(UTC).isoformat(timespec="seconds")
            try:
                await self.channels[way.channel].send(page, way.address)
            except Undelivered as e:
                self.log.warning("page %r didn't reach %s: %s", page.title, page.to or "everyone", e)
                self.last[way.channel] |= {"error": str(e), "error_at": now}
                return e
            except Exception as e:  # a fault of ours: the other ways still count, and the page is tried again
                self.log.exception("page %r: the %s channel broke", page.title, way.channel)
                self.last[way.channel] |= {"error": type(e).__name__, "error_at": now}
                return Undelivered(f"{way.channel} broke ({type(e).__name__})")
        self.last[way.channel]["sent_at"] = now
        return None

    def describe(self) -> dict[str, Any]:
        """Also each channel: what it can do, when it last took a page, and how it last failed."""
        channels = [{"name": n, "type": c.type, "can": c.can(), **self.last[n]} for n, c in self.channels.items()]
        return super().describe() | {"channels": channels}

    async def handle(self, env: Envelope) -> None:
        pages = self.pages(env)
        if not pages or env.id in self._done:
            return
        again = env.id in self._reached  # a retry: what came after it may have been delivered already
        if self._is_page(env) and (again or self._is_late(env)):
            pages = await self._not_overtaken(env, pages)
        reached = self._reached.pop(env.id, set())
        tries: dict[Key, asyncio.Task[Undelivered | None]] = {}
        ended = await asyncio.gather(*(self.send(page, reached, tries) for page in pages), return_exceptions=True)
        if failures := [e for e in ended if isinstance(e, BaseException)]:
            self._reached[env.id] = reached
            _trim(self._reached, RETRIES_KEPT)
            # one worth retrying first: a Reject ends the message
            raise next((e for e in failures if not isinstance(e, Reject)), failures[0])
        self._done[env.id] = None
        if self._is_page(env) and env.data.get("final"):
            for page in pages:
                self._went.pop((page.tag, page.to), None)
        _trim(self._done, DONE_KEPT)

    def _apart(self, env: Envelope) -> str:
        """What a message must stay in order with: what else is said about the same page."""
        tag = env.data.get("tag") if self._is_page(env) else None
        return str(tag or env.correlation or env.id)

    # -- a page that comes late ------------------------------------------------------------------------------------
    def _is_page(self, env: Envelope) -> bool:
        return isinstance(env.data, dict) and isinstance(env.data.get("to"), list)

    def _is_late(self, env: Envelope) -> bool:
        data = env.data if isinstance(env.data, dict) else {}
        try:
            at = datetime.fromisoformat(str(data["at"]))
        except (KeyError, ValueError):
            at = env.time
        return datetime.now(UTC) - (at if at.tzinfo else at.replace(tzinfo=UTC)) > self.late

    async def _not_overtaken(self, env: Envelope, pages: list[Page]) -> list[Page]:
        """The pages in a late message that nothing later replaced: a later one that rings the same phone about the
        same tag, or ends it. A quiet update doesn't, or nobody would have heard the page."""
        clock = asyncio.get_running_loop().time
        if clock() - self._settled > 10:  # the sender may be emptying a backlog too: let the rest of it arrive
            await asyncio.sleep(self.settle)
        self._settled = clock()
        over: set[tuple[str, str]] = set()
        for later in await self._after(env):
            data = later.data if isinstance(later.data, dict) else {}
            if data.get("final") or not data.get("quiet"):
                over |= {(p.to, p.tag) for p in self.pages(later)}
        for p in pages:
            if (p.to, p.tag) in over:
                self.log.info("late page %r to %s: a later one replaces it", p.title, p.to)
        return [p for p in pages if (p.to, p.tag) not in over]

    async def _after(self, env: Envelope) -> list[Envelope]:
        """What was published after ``env`` on the page routes, in order."""
        found: list[Envelope] = []
        for pattern in dict.fromkeys(r.match for r in self.routes if r.page and matches(r.match, str(env.subject))):
            stored = await self.relay.replay(pattern, since=env.sent, limit=1000)
            ids = [e.id for e in stored]
            found += stored[ids.index(env.id) + 1 :] if env.id in ids else stored
        return found

    def close(self) -> None:
        """Let go of a store that may be stuck, so it doesn't hold up the exit."""
        self._store_thread.shutdown(wait=False, cancel_futures=True)

    async def run(self) -> None:
        await self._read_own()
        serving = await self.relay.serve(PAGE_SEND, self.asked, at_once=True) if self.stand_in else None
        durable = str(self.options.get("durable", f"relay-{self.name}"))
        before = [f"{durable}-page-{i}" if r.page else f"{durable}-{i}" for i, r in enumerate(self.routes)]
        patterns = [r.match for r in self.routes]
        try:
            await follow(self.relay, durable, patterns, self.handle, history=False, before=before, apart=self._apart)
            await asyncio.Event().wait()
        finally:
            if serving:
                with contextlib.suppress(Exception):
                    await serving.unsubscribe()


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _trim(kept: dict[Any, Any], most: int) -> None:
    """Forget the oldest."""
    while len(kept) > most:
        del kept[next(iter(kept))]
