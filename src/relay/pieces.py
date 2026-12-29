"""Watching the pieces: whether each part of Ops OS still answers, and who says so when one stops.

Every other alarm is about the site. If the piece that watches, opens the cases or carries the messages stops, silence
reads as all clear. So ``relay serve`` asks each piece in ``pieces.watch`` for its ``/healthz`` every ``pieces.every``, and
one that gives no good answer for ``pieces.after`` has stopped. There are three kinds of watch::

    sigint:   {url: "http://sigint:8000"}                      # another piece, over HTTP
    nats:     {page: [adam]}                                   # this node's own connection to NATS
    lake:     {site: lake, page: [adam]}                       # at a leaf: the hub, by its heartbeats

Who tells people depends on what stopped (decision 15). Without ``page``, Relay publishes ``relay.<hub>.piece.stopped``,
stored, and later ``relay.<hub>.piece.back`` with its id as correlation, and Dispatch opens a case and pages as for any
alarm. That can't work for Dispatch itself, for NATS, or for the whole hub. With ``page``, this Relay sends those people a
page itself, straight to the notify bridge's channels, with no message in between and nobody else to ask.

A person can turn a watch off or make it wait longer. That is kept in this node's store, over what the config says. People
only reach the hub, so a leaf's watches travel in its heartbeat, and what was changed about them in the hub's.

What a watch has said is kept too, so a Relay that restarts doesn't say it again, and still says when the piece is back.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, TypeVar

import httpx

from .bridges.channels import Page
from .client import Reject
from .config import KEPT, PieceWatch, Role, parse_duration
from .envelope import Envelope, utcnow
from .reach import Changed, NoAnswer
from .topology import domain_stream, site_stream

if TYPE_CHECKING:
    from .bridges.notify import NotifyBridge
    from .client import Relay
    from .config import Config
    from .store import PieceRow, Store

T = TypeVar("T")
log = logging.getLogger("relay.pieces")

STOPPED = "relay.piece.stopped"
BACK = "relay.piece.back"
HEALTH = "/healthz"
ANSWER_S = 5.0  # for a piece to say how it is, and for the store
UNSURE = ""  # in place of a problem: nothing says that it is wrong, or that it works
GOOD = 3  # good answers in a row before something is believed to be back: one that keeps crashing gives one now and then
SEND_S = 90.0  # for a channel to take a page: a little more than the slowest is given
SHORTEST, LONGEST = 30.0, 86400.0  # what a person may set ``after`` to, in seconds


@dataclass(slots=True)
class Watched:
    """One watch and what is known of it."""

    id: str
    name: str
    cfg: PieceWatch
    after: float  # seconds, as the config has it
    status: str = "unknown"  # up, stopped, or unknown until it first answers or its patience is over
    since: datetime = field(default_factory=utcnow)  # when that began
    away_since: datetime | None = None  # when it first gave no good answer, once it counts as stopped
    problem: str | None = None
    event: str | None = None  # the ``stopped`` that was published, until its ``back`` is
    paged: list[str] = field(default_factory=list)  # who was paged by us, until they are told it is back
    untold: str | None = None  # why someone couldn't be told
    bad_since: float | None = None  # on the monotonic clock
    good: int = 0  # good answers in a row
    saved: dict[str, Any] = field(default_factory=dict)  # what the store has of it

    def kept(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "since": self.since.isoformat(),
            "away_since": self.away_since.isoformat() if self.away_since else None,
            "problem": self.problem,
            "event": self.event,
            "paged": list(self.paged),
        }

    @property
    def told(self) -> bool:
        return bool(self.event or self.paged)


def _spoken(seconds: float) -> str:
    n, unit = (round(seconds / 3600, 1), "hour") if seconds >= 5400 else (max(1, round(seconds / 60)), "minute")
    return f"{n:g} {unit}{'' if n == 1 else 's'}"


class PieceKeeper:
    """Runs inside ``relay serve``. ``pager`` finds the notify bridge, which works before NATS does."""

    def __init__(
        self,
        relay: Relay,
        cfg: Config,
        store: Store,
        pager: Callable[[], NotifyBridge],
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.relay = relay
        self.cfg = cfg
        self.store = store
        self.pager = pager
        self.every = parse_duration(cfg.pieces.every).total_seconds()
        self.client = client
        self.watches: dict[str, Watched] = {}
        for name, w in cfg.pieces.watch.items():
            if w.enabled:
                after = parse_duration(w.after or cfg.pieces.after).total_seconds()
                self.watches[name] = Watched(f"{cfg.site}:{name}", name, w, after)
        self.changes: dict[str, PieceRow] = {}  # by id, this site's and, at the hub, the others'
        self.others: dict[str, dict[str, dict[str, Any]]] = {}  # at the hub: site -> name -> the row its Relay last sent
        self.heard: dict[str, float] = {}  # at a leaf: when each site's heartbeat last came
        self.waiting: dict[str, float] = {}  # and since when it has listened for the first
        self.pace: dict[str, float] = {}  # and how often it said it would
        self.tasks: list[asyncio.Task[None]] = []
        self._threads = ThreadPoolExecutor(1, thread_name_prefix="relay-pieces")
        self._lock = asyncio.Lock()
        self._running = False  # else this is another process, which only reads what the running one keeps
        self._stale = False  # a change may be in the store that isn't here
        self._listening = False
        self._cut_off = True  # until this node has been connected to NATS for a whole look
        self._load()

    # -- what is kept ----------------------------------------------------------------------------------------
    def _load(self) -> None:
        try:
            self._take(self.store.piece_changes())
            states = self.store.piece_states()
        except Exception as e:
            log.warning("can't read what is kept about the pieces: %s", type(e).__name__)
            return
        for key, body in states.items():
            site, _, name = key.partition(":")
            if site != self.cfg.site:
                if site in self.cfg.topology.sites:
                    self.others.setdefault(site, {})[name] = body
            elif w := self.watches.get(name):
                with contextlib.suppress(KeyError, TypeError, ValueError):
                    w.since = datetime.fromisoformat(body["since"])
                    w.away_since = datetime.fromisoformat(body["away_since"]) if body.get("away_since") else None
                    w.status, w.problem = str(body["status"]), body.get("problem")
                    w.event, w.paged = body.get("event"), [str(p) for p in body.get("paged") or []]
                    w.saved = body
        for w in self.watches.values():
            w.saved = w.saved or w.kept()

    def _take(self, rows: list[PieceRow]) -> None:
        """What the store has, unless something newer is here that it wouldn't take."""
        for r in rows:
            if (old := self.changes.get(r.id)) is None or r.version >= old.version:
                self.changes[r.id] = r
        self._stale = False

    async def _ask(self, call: Callable[[], T]) -> T:
        """Run something on the store without holding up the messages, or for long."""
        return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(self._threads, call), ANSWER_S)

    async def _keep(self, key: str, body: dict[str, Any]) -> bool:
        try:
            await self._ask(partial(self.store.put_piece_state, key, body))
            return True
        except Exception as e:  # what is in memory still counts: a store that is down must not stop the watch
            log.warning("can't keep how %s is: %s", key, type(e).__name__)
            return False

    # -- as a person sees it ---------------------------------------------------------------------------------
    def _on(self, w: Watched) -> bool:
        change = self.changes.get(w.id)
        return change is None or change.body is None or bool(change.body.get("on", True))

    def _after(self, w: Watched) -> float:
        change = self.changes.get(w.id)
        return float((change.body or {}).get("after_s") or w.after) if change else w.after

    def _row(self, w: Watched) -> dict[str, Any]:
        change = self.changes.get(w.id)
        return {
            "id": w.id,
            "site": self.cfg.site,
            "piece": w.name,
            "title": self._title(w),
            "means": w.cfg.means,
            "status": w.status,
            "since": w.since.isoformat(),
            "problem": w.problem,
            "on": self._on(w),
            "after_s": self._after(w),
            "to": w.cfg.page or None,
            "told": w.told,
            "untold": w.untold,
            "own": {"on": True, "after_s": w.after},
            "change": change.body if change else None,
            "version": change.version if change else 0,
            "at": change.at if change else None,
            "by": change.by if change else None,
        }

    def rows(self) -> list[dict[str, Any]]:
        """Every watch: this node's, and at the hub the other sites' as they last said. ``pending`` is a change that the
        site hasn't taken over yet."""
        if not self._running:
            self._load()
        out = [self._row(w) | {"pending": False} for w in self.watches.values()]
        for found in self.others.values():
            for row in found.values():
                change = self.changes.get(row["id"])
                newer = change is not None and change.version > int(row.get("version") or 0)
                if change is not None and newer:
                    own = row["own"]
                    row = row | own | (change.body or {})
                    row |= {"change": change.body, "version": change.version, "at": change.at, "by": change.by}
                out.append(row | {"pending": newer})
        return sorted(out, key=lambda r: (r["site"] != self.cfg.site, r["site"], r["piece"]))

    def row(self, key: str) -> dict[str, Any]:
        for r in self.rows():
            if r["id"] == key:
                return r
        raise LookupError(f"nothing watches {key!r}")

    async def change(
        self, key: str, *, by: str, version: int, on: bool = True, after_s: float | None = None, dry_run: bool = False
    ) -> dict[str, Any]:
        """Turn a watch off or on, or have it wait longer or shorter. What is left out is as the config has it, and a
        change that says only that takes the last one away. ``dry_run`` only checks it. Returns the watch, and
        ``warnings`` that a person should read first."""
        if not by or by.startswith("agent:"):
            raise PermissionError("only a person can change what is watched")
        if self.cfg.topology.role is Role.LEAF:
            raise PermissionError(f"change it at the hub, {self.cfg.topology.hub_site}: this site takes it from there")
        if after_s is not None and not SHORTEST <= after_s <= LONGEST:
            raise ValueError("after must be between 30 seconds and 24 hours")
        async with self._lock:
            try:
                self._take(await self._ask(self.store.piece_changes))
            except Exception as e:
                log.warning("Relay's store failed (%s)", type(e).__name__)
                raise NoAnswer("Relay's store doesn't answer, so nothing was changed") from e
            old = self.row(key)
            if version != old["version"]:
                raise Changed("this changed since you opened it: look again before you save")
            means = f": {old['means']}" if old["means"] else ""
            warnings = [] if on else [f"nobody is told when this happens{means}"]
            if dry_run:
                return old | {"warnings": warnings}
            said: dict[str, Any] = {} if on else {"on": False}
            if after_s is not None and after_s != old["own"]["after_s"]:
                said["after_s"] = after_s
            try:
                row = await self._ask(partial(self.store.put_piece_change, key, said or None, by, version))
            except Exception as e:
                self._stale = True
                log.warning("Relay's store failed (%s)", type(e).__name__)
                raise NoAnswer("Relay's store doesn't answer. The change may still be saved: look again") from e
            if row is None:
                raise Changed("this changed since you opened it: look again before you save")
            self.changes[key] = row
            return self.row(key) | {"warnings": warnings}

    # -- between the sites -----------------------------------------------------------------------------------
    def beat(self) -> dict[str, Any]:
        """What this node's heartbeat says of its watches: a leaf's own rows, and from the hub what changed about others'."""
        if self.cfg.topology.role is Role.LEAF:
            return {"pieces": [self._row(w) for w in self.watches.values()]}
        theirs = [r for r in self.changes.values() if not r.id.startswith(f"{self.cfg.site}:")]
        return {"piece_changes": [r.as_dict() for r in theirs]} if theirs else {}

    async def heard_from(self, site: str, data: dict[str, Any]) -> None:
        """At the hub: a leaf's heartbeat, with its watches. One from an older Relay says nothing of them."""
        rows = data.get("pieces")
        if site == self.cfg.site or not isinstance(rows, list):
            return
        whole = [r for r in rows if isinstance(r, dict) and isinstance(r.get("own"), dict)]
        good = {r["piece"]: r for r in whole if r.get("id") == f"{site}:{r.get('piece')}"}
        had = self.others.get(site, {})
        if good == had:
            return
        self.others[site] = good
        for row in good.values():  # this store may be the older one, from a backup: a change here must follow on that
            theirs = _change(row | {"body": row.get("change")})
            if theirs is not None and theirs.version > (ours.version if (ours := self.changes.get(theirs.id)) else 0):
                await self._adopt(theirs)
        for name in had.keys() | good.keys():
            if had.get(name) != good.get(name):
                await self._keep(f"{site}:{name}", good.get(name, {}))

    async def lost(self, site: str) -> None:
        """At the hub: nothing is heard from a site any more, so nobody knows what its watches see."""
        for name, row in self.others.get(site, {}).items():
            row = row | {"status": "unknown", "since": utcnow().isoformat(), "problem": f"nothing is heard from {site}"}
            self.others[site][name] = row
            await self._keep(f"{site}:{name}", row)

    async def _adopt(self, row: PieceRow) -> None:
        """Take over a change that was made elsewhere, if it is newer than the one here."""
        async with self._lock:
            old = self.changes.get(row.id)
            if old is not None and row.version <= old.version:
                return
            self.changes[row.id] = row
            log.info("%s changed %s", row.by, row.id)
            try:
                await self._ask(partial(self.store.set_piece_change, row))
            except Exception as e:
                self._stale = True
                log.warning("can't keep a change to %s: %s", row.id, type(e).__name__)

    async def _heard_hub(self, env: Envelope) -> None:
        """At a leaf: the hub is there, and may know of a change to a watch here."""
        site, data = env.source.site, env.data if isinstance(env.data, dict) else {}
        self.heard[site] = time.monotonic()
        pace = data.get("interval_s")
        if isinstance(pace, int | float) and pace > 0:
            self.pace[site] = float(pace)
        if site != self.cfg.topology.hub_site:
            return
        for d in data.get("piece_changes") or []:
            row = _change(d)
            if row is not None and row.id.startswith(f"{self.cfg.site}:"):
                await self._adopt(row)

    # -- the watch -------------------------------------------------------------------------------------------
    async def start(self) -> None:
        self._running = True
        if self.watches:
            self.tasks.append(asyncio.create_task(self._watch(), name="piece-watch"))

    async def stop(self) -> None:
        for t in self.tasks:
            t.cancel()
        if self.client is not None:
            await self.client.aclose()
        self._threads.shutdown(wait=False, cancel_futures=True)

    async def _watch(self) -> None:
        while True:
            try:
                await self.check()
            except Exception:
                log.exception("looking at the pieces failed, will retry")
            await asyncio.sleep(self.every)

    async def check(self) -> None:
        """Ask every piece how it is, then tell whoever has to know."""
        if self._stale:
            with contextlib.suppress(Exception):  # at the next look, then
                async with self._lock:
                    kept = await self._ask(self.store.piece_changes)
                    has = {r.id: r.version for r in kept}
                    for r in self.changes.values():
                        if r.version > has.get(r.id, 0):
                            await self._ask(partial(self.store.set_piece_change, r))
                    self._take(kept)
        connected = self.relay.connected
        if connected and not self._listening and self.cfg.topology.role is Role.LEAF:
            # By name: a link that may hear only what is for its own site never brings every site's.
            await self.relay.subscribe(f"relay.{self.cfg.topology.hub_site or '*'}.site.heartbeat", self._heard_hub)
            self._listening = True
        steady, self._cut_off = connected and not self._cut_off, not connected
        await asyncio.gather(*(self._look(w, connected, steady) for w in self.watches.values()))

    async def _look(self, w: Watched, connected: bool, steady: bool) -> None:
        if w.cfg.site and not connected:
            w.bad_since = None  # we can't hear anyone, which says nothing about them
            self.heard.pop(w.cfg.site, None)
            self.waiting.pop(w.cfg.site, None)
        else:
            self._judge(w, await self._problem(w, connected, steady))
        await self._tell(w)
        if (now := w.kept()) != w.saved and await self._keep(w.id, now):
            w.saved = now

    async def _problem(self, w: Watched, connected: bool, steady: bool) -> str | None:
        """What is wrong with it now, None when it works, or ``UNSURE``."""
        if w.cfg.site:
            now, pace = time.monotonic(), self.pace.get(w.cfg.site, 20.0)
            last = self.heard.get(w.cfg.site)
            if now - (self.waiting.setdefault(w.cfg.site, now) if last is None else last) > 2 * pace + 5:
                return "nothing is heard from it"
            return UNSURE if last is None else None
        if w.cfg.url is None:
            return await self._nats(connected)
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=ANSWER_S, limits=KEPT)
        try:
            async with asyncio.timeout(ANSWER_S * 2):  # httpx times each read, and a slow drip has many
                r = await self.client.get(w.cfg.url.rstrip("/") + w.cfg.path)
                if r.status_code == 404 and w.cfg.path != HEALTH:  # a release from before it had that route
                    r = await self.client.get(w.cfg.url.rstrip("/") + HEALTH)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as e:
            log.debug("%s: %s", w.id, type(e).__name__)
            return "no answer"
        said: Any = None
        with contextlib.suppress(ValueError):
            said = r.json()
        said = said if isinstance(said, dict) else {}
        if r.status_code != 200:
            why = said.get("detail")
            return why[:200] if isinstance(why, str) and why else f"it answers {r.status_code}"
        if said.get("relay") is False:  # it runs, but hears nothing and can say nothing
            return "it can't reach Relay's messages" if steady else UNSURE
        return None

    async def _nats(self, connected: bool) -> str | None:
        """NATS can take connections and still store nothing, and then no page gets through either."""
        if not connected:
            return "Relay can't reach it"
        stream = site_stream(self.cfg.site) if self.cfg.topology.role is Role.LEAF else domain_stream("relay")
        try:
            async with asyncio.timeout(ANSWER_S):
                await self.relay.js.stream_info(stream)
        except Exception as e:
            log.debug("%s: %s", stream, type(e).__name__)
            return "it stores no messages"
        return None

    def _judge(self, w: Watched, problem: str | None) -> None:
        now = time.monotonic()
        if problem == UNSURE:
            w.good = 0
            if w.status != "stopped":
                w.bad_since = None
            return
        if problem is None:
            w.good += 1
            if w.good < GOOD and (w.status == "stopped" or (w.status == "up" and w.bad_since is not None)):
                return
            w.bad_since = None
            if w.status != "up":
                w.status, w.since, w.problem = "up", utcnow(), None
                log.info("%s answers", w.id)
            return
        w.good = 0
        if w.bad_since is None:
            w.bad_since = now
        if w.status == "stopped":
            return
        if now - w.bad_since >= self._after(w):
            w.status, w.since, w.problem = "stopped", utcnow(), problem
            w.away_since = w.since - timedelta(seconds=now - w.bad_since)
            log.warning("%s has stopped: %s", w.id, problem)

    # -- telling people --------------------------------------------------------------------------------------
    def _title(self, w: Watched) -> str:
        if w.cfg.site:
            return f"Nothing is heard from {w.cfg.site}"
        return f"{w.cfg.title or (w.name.upper() if w.cfg.url is None else w.name.capitalize())} stopped"

    async def _tell(self, w: Watched) -> None:
        """Say it once to each who has to know, and once more when it is over. What fails is tried again at the next look."""
        if w.status == "stopped" and self._on(w):
            if not w.cfg.page:
                if w.event is None and self.relay.connected:
                    w.event = await self._publish(w, STOPPED)
                return
            said = [_sentence(w.cfg.means), _sentence(f"{w.problem}, for {_spoken(self._after(w))}")]
            page = partial(Page, title=self._title(w), message=" ".join(x for x in said if x), priority="urgent")
            await self._page(w, [p for p in w.cfg.page if p not in w.paged], page, True)
        elif w.status == "up" and w.told:
            if w.event is not None and self.relay.connected and await self._publish(w, BACK, w.event):
                w.event = None
            what = f"{w.cfg.site} is heard again" if w.cfg.site else self._title(w).removesuffix(" stopped") + " is back"
            page = partial(Page, title=what, message=f"It was away for {_spoken(self._away(w))}.", quiet=True, cleared=True)
            await self._page(w, list(w.paged), page, False)
        elif not w.told:
            w.untold = None

    def _away(self, w: Watched) -> float:
        return (w.since - (w.away_since or w.since)).total_seconds()

    async def _publish(self, w: Watched, kind: str, about: str | None = None) -> str | None:
        title, stopped = self._title(w), kind == STOPPED
        data = {
            "piece": w.name,
            "site": self.cfg.site,
            "title": title if stopped else title.removesuffix(" stopped") + " is back",
            "summary": f"{title}: {w.cfg.means or w.problem}" if stopped else f"It was away for {_spoken(self._away(w))}",
            "problem": w.problem,
            "since": w.since.isoformat(),
        }
        try:
            env = await self.relay.publish(kind, data, correlation=about, causation=about)
        except Exception as e:
            w.untold = f"it couldn't be published: {e}"[:300]
            log.warning("%s: %s", w.id, w.untold)
            return None
        w.untold = None
        return env.id

    async def _page(self, w: Watched, people: list[str], page: Callable[..., Page], stopped: bool) -> None:
        if not people:
            return
        try:
            pager = self.pager()
        except LookupError as e:
            self._failed(w, str(e))
            return
        link = pager.links.get("triage", "")
        failed = []
        for person in people:
            reached: set[tuple[str, str, str]] = set()
            try:
                async with asyncio.timeout(SEND_S):
                    await pager.send(page(link=link, tag=f"piece-{w.id}", to=person), reached, {})
            except Exception as e:  # one of several ways may still have taken it
                if not reached and (stopped or not isinstance(e, Reject)):  # nobody is told of the end where they can't be
                    failed.append(f"{person} couldn't be paged: {e or type(e).__name__}")
                    continue
            if stopped:
                w.paged.append(person)
            else:
                w.paged.remove(person)
        self._failed(w, "; ".join(failed) or None)

    def _failed(self, w: Watched, why: str | None) -> None:
        if why and why != w.untold:
            log.warning("%s: %s", w.id, why)
        w.untold = why


def _sentence(text: str) -> str:
    text = text.strip().rstrip(".")
    return f"{text[:1].upper()}{text[1:]}." if text else ""


def _change(d: Any) -> PieceRow | None:
    """A change as another site sent it, or None unless ``PieceKeeper.change`` would have taken it."""
    from .store import PieceRow

    try:
        body = d["body"]
        if body is not None:
            body = {k: v for k, v in body.items() if k in ("on", "after_s")}
            after_s = body.get("after_s", SHORTEST)
            if not isinstance(body.get("on", True), bool) or isinstance(after_s, bool):
                return None
            if not SHORTEST <= after_s <= LONGEST:
                return None
        if not d["by"] or str(d["by"]).startswith("agent:"):
            return None
        return PieceRow(str(d["id"]), int(d["version"]), body, str(d["by"]), str(d["at"]))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
