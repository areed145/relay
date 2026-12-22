"""Notify bridge: chosen messages become pages on people's phones, with a link into Conn.

Dispatch decides who is told, when and in what words, and publishes it as ``work.<site>.page.*``; this bridge knows
each person's phone and gets it there. A ``page: true`` route delivers such a message as it is::

    - name: pager
      type: notify
      target:
        type: homeassistant                     # Home Assistant's phone app; or ``webhook``, below
        url: http://homeassistant.local:8123
        token_env: LAKE_HA_TOKEN
        phones: {adam: [mobile_app_adams_phone]}   # person -> notify.<service>, one or more
      links:                                    # where a tap goes, by what the page is about
        case: "https://conn.lake.home/m/#/case/{case_id}"
        triage: "https://conn.lake.home/m/#/"
        command: "https://conn.lake.home/m/#/command/{command_id}"
      routes:
        - {match: "work.*.page.*", page: true}

A page message carries ``to`` (people), ``title``, ``message``, ``tag`` (the same tag replaces the page already on the
phone), ``about``, ``quiet`` (no sound), ``withdraw`` (take it away) and ``final`` (the page is over). One that is
delivered late, because Relay or the target was down, is first checked against what came after it: if a later message
rings the same phone about the same tag, or ends it, only the later one is delivered. So an alarm that cleared
while the pager was down is a short note, not a page and then a note.

Any other kind can still be a page of its own, sent to everyone in ``services``, with the route's templates::

      routes:
        - match: relay.*.site.quiet
          when: {status: quiet}                 # payload fields that must match (a list: any of them)
          title: "{site} went quiet"
          message: "Last heard {last_seen}"
          link: "https://conn.lake.home/m/#/"

Templates name the payload's top-level fields and ``site``, ``kind``, ``event``, ``correlation`` and ``entity``; such a
page is tagged with the message's correlation.

A ``webhook`` target posts JSON to any pager with an HTTP API (ntfy, Teams, an SMS gateway). ``phones`` then maps each
person to the address that pager knows, and ``body`` shapes the JSON::

      target:
        type: webhook
        url: https://ntfy.example.com
        token_env: NTFY_TOKEN                   # sent as ``Authorization: Bearer``
        phones: {jo: [field-oncall]}
        body: {topic: "{address}", title: "{title}", message: "{message}", click: "{link}", tag: "{tag}", silent: "{quiet}"}

Without ``body`` the JSON has ``to``, ``address``, ``title``, ``message``, ``link``, ``tag``, ``priority``, ``quiet``
and ``withdraw``. A ``body`` that doesn't say ``{withdraw}`` can't take a page away, so a withdrawal isn't sent there.

Every address is tried, and a retry goes only to those that failed. The bridge reads through a durable consumer, so a
page isn't lost while Relay restarts.

Sending a notification is delivery, so it is a bridge's job; calling any other Home Assistant service is control and
belongs to Helm.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from ..client import Reject
from ..durables import assign
from ..envelope import Envelope
from ..subjects import check_pattern, matches
from . import Bridge
from .templating import fields, fill, wanted

TARGETS = ("homeassistant", "webhook")
RETRIES_KEPT = 1000  # messages whose delivery failed part way, remembered so a retry rings only who wasn't reached


@dataclass(frozen=True, slots=True)
class Page:
    title: str
    message: str
    link: str
    tag: str
    to: str = ""  # the person; empty for a page that goes to every one of ``services``
    priority: str = "normal"
    quiet: bool = False
    withdraw: bool = False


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
        self.target: dict[str, Any] = dict(self.options.get("target") or {})
        self.kind = str(self.target.get("type", "homeassistant"))
        if self.kind not in TARGETS:
            raise ValueError(f"bridge {self.name!r}: target type {self.kind!r} is not supported (have: {', '.join(TARGETS)})")
        if self.kind == "webhook" and not self.target.get("url"):
            raise ValueError(f"bridge {self.name!r}: a webhook target needs a url")
        token = os.environ.get(self.target.get("token_env", "HA_TOKEN")) or self.target.get("token")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = "" if self.kind == "webhook" else str(self.target.get("url", "http://homeassistant.local:8123"))
        self.client = client or httpx.AsyncClient(base_url=base, headers=headers, timeout=10.0)
        self.services = [str(s) for s in self.target.get("services", [])]
        self.phones = {
            str(who): [str(a) for a in (where if isinstance(where, list) else [where])]
            for who, where in (self.target.get("phones") or {}).items()
        }
        self.links = {str(k): str(v) for k, v in (self.options.get("links") or {}).items()}
        self.late = timedelta(seconds=float(self.options.get("late_after_s", 30)))
        self.settle = float(self.options.get("settle_s", 2))
        self._settled = 0.0
        self.sent: list[Page] = []
        self._reached: dict[str, set[tuple[str, str]]] = {}  # message id -> (tag, address) already delivered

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
            )
            for person in to
        ]

    # -- getting it there ------------------------------------------------------------------------------------------
    def addresses(self, page: Page) -> list[str]:
        """Where a page goes: the person's own phones, or every one of ``services`` when it names nobody we know."""
        found = self.phones.get(page.to) or self.services
        if not found:
            raise Reject(f"no phone for {page.to or 'this page'}: add it to the {self.name!r} bridge's target.phones")
        return found

    async def send(self, page: Page, reached: set[tuple[str, str]]) -> None:
        """Try every address not yet ``reached``, then raise the first failure, so one bad phone silences no other."""
        failed: httpx.HTTPError | None = None
        for address in self.addresses(page):
            if (page.tag, address) in reached:
                continue
            try:
                await self._post(page, address)
                reached.add((page.tag, address))
            except httpx.HTTPError as e:
                self.log.warning("page %r didn't reach %s: %s", page.title, address, e)
                failed = failed or e
        if failed:
            raise failed
        self.sent.append(page)

    async def _post(self, page: Page, address: str) -> None:
        if self.kind == "webhook":
            if page.withdraw and "{withdraw}" not in str(self.target.get("body") or "{withdraw}"):
                return  # this pager can't take a page away: it would show the withdrawal as another page
            r = await self.client.post(str(self.target["url"]), json=self._webhook(page, address))
        else:
            r = await self.client.post(f"/api/services/notify/{address}", json=self._homeassistant(page))
        r.raise_for_status()

    def _homeassistant(self, page: Page) -> dict[str, Any]:
        data: dict[str, Any] = {"tag": page.tag, "group": "ops-os"}
        if page.withdraw:
            return {"message": "clear_notification", "data": {"tag": page.tag}}
        if page.link:
            data |= {"url": page.link, "clickAction": page.link}  # iOS opens url, Android clickAction
        if page.quiet:  # iOS reads push, Android the channel and its importance
            data |= {"push": {"interruption-level": "passive"}, "channel": "ops-os-quiet", "importance": "low"}
        elif page.to:  # someone is on call: wake a dozing Android phone, and pass an iPhone's Focus when it is urgent
            level = "time-sensitive" if page.priority in ("high", "urgent") else "active"
            data |= {"push": {"interruption-level": level}, "ttl": 0, "priority": "high"}
        return {"title": page.title, "message": page.message or page.title, "data": data}

    def _webhook(self, page: Page, address: str) -> dict[str, Any]:
        values = asdict(page) | {"address": address}
        shape = self.target.get("body")
        return {k: _shaped(v, values) for k, v in shape.items()} if shape else values

    async def handle(self, env: Envelope) -> None:
        pages = self.pages(env)
        again = env.id in self._reached  # a retry: what came after it may have been delivered already
        if pages and self._is_page(env) and (again or self._is_late(env)):
            pages = await self._not_overtaken(env, pages)
        reached = self._reached.pop(env.id, set())
        failures: list[Exception] = []
        for page in pages:
            try:
                await self.send(page, reached)
            except (httpx.HTTPError, Reject) as e:
                failures.append(e)
        if failures:
            self._reached[env.id] = reached
            while len(self._reached) > RETRIES_KEPT:
                del self._reached[next(iter(self._reached))]
            # one worth retrying first: a Reject ends the message
            raise next((e for e in failures if not isinstance(e, Reject)), failures[0])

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
        # a page route has names of its own, so a pager moved over from template routes starts with what is new
        for prefix, paging in ((durable, False), (f"{durable}-page", True)):
            patterns = list(dict.fromkeys(r.match for r in self.routes if r.page == paging))
            for pattern, name in (await assign(self.relay, prefix, patterns)).items():
                await self.relay.consume(pattern, name, self.handle, deliver="new")
        await asyncio.Event().wait()


def _shaped(template: Any, values: dict[str, Any]) -> Any:
    """A ``body`` template filled in, through nested objects and lists; ``"{quiet}"`` alone keeps its type."""
    if isinstance(template, dict):
        return {k: _shaped(v, values) for k, v in template.items()}
    if isinstance(template, list):
        return [_shaped(v, values) for v in template]
    if not isinstance(template, str):
        return template
    name = template[1:-1]
    if template == f"{{{name}}}" and name in values:
        return values[name]
    return fill(template, values)
