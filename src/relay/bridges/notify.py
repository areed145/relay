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
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from itertools import groupby
from typing import Any

import httpx

from ..client import Reject
from ..durables import follow
from ..envelope import Envelope
from ..store import ReachRow
from ..subjects import check_pattern, matches
from . import Bridge
from .channels import AT_ONCE, Channel, Page, Undelivered
from .channels import build as build_channel
from .templating import fields, fill, wanted

WHENS = ("always", "failed", "unanswered")
TAGS_KEPT = 1000  # tags whose pages went a way that isn't always used, remembered so what follows goes there too
RETRIES_KEPT = 1000  # messages whose delivery failed part way, remembered so a retry rings only who wasn't reached
STORE_WAIT_S = 3.0  # for a person's own ways; past it a page goes by the last ones read, or the site's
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
        self.last: dict[str, dict[str, str]] = {name: {} for name in self.channels}  # what each channel's service last said
        self._own: dict[str, ReachRow | None] = {}  # what people chose, as last read, for when the store doesn't answer
        self._done: dict[str, None] = {}  # ids of messages that were delivered
        self._room = {name: asyncio.Semaphore(AT_ONCE) for name in self.channels}
        self._went: dict[str, set[Way]] = {}  # tag -> the ways not always used that took a page about it
        self.links = {str(k): str(v) for k, v in (self.options.get("links") or {}).items()}
        self.late = timedelta(seconds=float(self.options.get("late_after_s", 30)))
        self.settle = float(self.options.get("settle_s", 2))
        self._settled = 0.0
        self._reached: dict[str, set[Key]] = {}  # message id -> (tag, channel, address) already delivered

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

    def usable(self, who: str, kept: list[dict[str, str]]) -> list[Way]:
        """The ways someone chose that the config still allows. Without the first, the next is for every page."""
        ways: list[Way] = []
        for w in kept:
            try:
                self.channels[w["channel"]].check(w["address"])
            except (KeyError, ValueError):
                self.log.warning("%s chose a way on %r that this site doesn't have any more", who, w.get("channel"))
                continue
            ways.append(Way(w["channel"], w["address"], w["when"] if ways else "always"))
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
            out.append(
                Page(fill(r.title, values), fill(r.message, values), fill(str(link_template), values), env.correlation or env.id)
            )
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
            )
            for person in to
        ]

    # -- getting it there ------------------------------------------------------------------------------------------
    async def own(self, who: str) -> list[Way]:
        """The ways someone chose for themselves, or none. A store that fails or hangs never holds up a page."""
        if self.store is None or not who:
            return []
        try:
            self._own[who] = await asyncio.wait_for(asyncio.to_thread(self.store.reach, who), STORE_WAIT_S)
        except Exception as e:
            self.log.warning("can't read how %s chose to be reached (%s): using what was last read", who, type(e).__name__)
        row = self._own.get(who)
        return self.usable(who, row.ways) if row and row.ways else []

    def ways(self, page: Page, own: list[Way] | None = None) -> list[Way]:
        """The ways to a page's person, or everyone's when it names nobody we know, that this page may go."""
        found = own or self.people.get(page.to) or self.everyone
        if not found:
            where = "people" if self.options.get("channels") else "target.phones"
            raise Reject(f"no phone for {page.to or 'this page'}: add it to the {self.name!r} bridge's {where}")
        if page.update or page.cleared:  # it follows a page: a way that page didn't go has nothing to follow
            went = self._went.get(page.tag, set())
            return [w for w in found if w.when == "always" or w in went]
        return [w for w in found if w.when != "unanswered" or page.unanswered]

    async def send(self, page: Page, reached: set[Key], tries: dict[Key, asyncio.Task[Undelivered | None]]) -> None:
        """Try every way not yet ``reached``, side by side, then raise the first failure, so one bad phone silences or
        delays no other. A way for when the others failed doesn't stop the retries: whoever it reached may not be looking
        there. ``tries`` are the message's own, so two people who share an address get one page."""
        follows = page.update or page.cleared
        failed: list[Undelivered] = []
        took = False

        async def use(way: Way) -> None:
            nonlocal took
            key = (page.tag, way.channel, way.address)
            if key not in reached:
                if key not in tries:
                    tries[key] = asyncio.create_task(self._try(page, way))
                problem = await tries[key]
                await self._note(page, way, problem)
                if problem:
                    failed.append(problem)
                    return
                reached.add(key)
            took = True

        ways = [w for w in self.ways(page, await self.own(page.to)) if self.channels[w.channel].shows(page)]
        for fallback, group in groupby(ways, key=lambda w: w.when == "failed" and not follows):
            if not fallback:
                await asyncio.gather(*(use(w) for w in group))
                continue
            for way in group:
                if not took:
                    await use(way)
        if failed:
            raise failed[0]

    async def deliver(self, page: Page, way: Way) -> Undelivered | None:
        """Send a page one way, whatever that way is for, and keep how it went."""
        problem = await self._try(page, way)
        await self._note(page, way, problem)
        return problem

    async def _note(self, page: Page, way: Way, problem: Undelivered | None) -> None:
        """Keep how a way went for its person, so Conn can say when someone on call can't be reached."""
        if self.store is None or not page.to:
            return
        now = datetime.now(UTC).isoformat(timespec="seconds")
        what = {"problem": str(problem), "failed": now} if problem else {"sent": now, "problem": None, "failed": None}
        note = partial(self.store.note_try, page.to, way.channel, way.address, **what)
        try:
            await asyncio.wait_for(asyncio.to_thread(note), STORE_WAIT_S)
        except Exception as e:
            self.log.warning("can't keep how a page to %s went (%s)", page.to, type(e).__name__)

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
        if way.when != "always":
            self._went.setdefault(page.tag, set()).add(way)
            _trim(self._went, TAGS_KEPT)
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

    async def run(self) -> None:
        durable = str(self.options.get("durable", f"relay-{self.name}"))
        before = [f"{durable}-page-{i}" if r.page else f"{durable}-{i}" for i, r in enumerate(self.routes)]
        patterns = [r.match for r in self.routes]
        await follow(self.relay, durable, patterns, self.handle, history=False, before=before, apart=self._apart)
        await asyncio.Event().wait()


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _trim(kept: dict[str, Any], most: int) -> None:
    """Forget the oldest."""
    while len(kept) > most:
        del kept[next(iter(kept))]
