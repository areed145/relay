"""How each person is reached: their own ways, beside the ones in the site's config, and whether each works.

The site's config says which channels there are and may give each person their ways (:mod:`relay.bridges.notify`). A person
can put their own in place of those. They are kept in Relay's store, so loading the config again leaves them alone, and
going back to the site's is one call.

A way counts as working once a test page through it arrived, which only the person can say: no channel can. Until then it
is ``untested``, and it is ``failing`` from when its service last refused a page until it takes one again. Dispatch knows
who is on call, and Conn puts the two together.

Relay has one token, so it takes ``by`` as given: Conn says who is asking (decision 6). It checks that people change only their
own, and that no agent does.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, TypeVar

from .bridges.channels import Page
from .bridges.notify import NotifyBridge, Way
from .bridges.templating import fill
from .store import ReachRow, Store, TryRow

T = TypeVar("T")
log = logging.getLogger("relay.reach")

MOST_WAYS = 6
APART = timedelta(seconds=10)  # between one person's test pages, so the button can't be used to flood an address
ANSWER_S = 5.0  # for the store
WAIT_S = 20.0  # for a channel to take a test page; one that is slower is still tried, and shows how it went later


class Changed(Exception):
    """Someone changed it since the version the caller has."""


class TooSoon(Exception):
    """A test page went out only just now."""


class NoAnswer(Exception):
    """Relay's store failed, or didn't answer in time."""


REFUSED = (LookupError, PermissionError, ValueError, Changed, TooSoon)


class Reach:
    def __init__(self, pager: NotifyBridge, store: Store) -> None:
        self.pager = pager
        self.store = store
        self._testing: set[asyncio.Task[Any]] = set()
        self._threads = ThreadPoolExecutor(2, thread_name_prefix="relay-reach")

    async def ask(self, call: Callable[[], T]) -> T:
        """Run something that reads or writes the store off the event loop, which delivers every message."""
        try:
            return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(self._threads, call), ANSWER_S)
        except REFUSED:
            raise
        except Exception as e:
            log.warning("Relay's store failed (%s)", type(e).__name__)
            raise NoAnswer(
                "Relay's store doesn't answer, so it can't say how anyone is reached. A change may still be saved: look again"
            ) from e

    # -- reading ---------------------------------------------------------------------------------------------------
    def people(self, names: Iterable[str] | None = None) -> list[dict[str, Any]]:
        """Whether each person has a working way to be reached. Never an address: only :meth:`person` has those."""
        if names is None:
            names = {*self.pager.people, *(r.person for r in self.store.reaches() if r.ways)}
        out = []
        for name in sorted(set(names)):
            ways, set_by = self._ways(name, self.store.reach(name))
            shown = self._shown(name, ways)
            out.append(
                {
                    "person": name,
                    "reached": _overall(shown),
                    "channels": list(dict.fromkeys(w["channel"] for w in shown)),
                    "set_by": set_by,
                    "problem": _problem(shown),
                }
            )
        return out

    async def person(self, name: str) -> dict[str, Any]:
        """One person's ways, how each is doing, and the channels they can choose from."""
        row, set_by, shown = await self.ask(partial(self._person, name))
        offered = [c for c in self.pager.channels.values() if c.open]
        lists = await asyncio.gather(*(c.addresses() for c in offered))
        return {
            "person": name,
            "reached": _overall(shown),
            "problem": _problem(shown),
            "ways": shown,
            "set_by": set_by,
            "version": row.version if row else 0,
            "changed": {"by": row.by, "at": row.at} if row else None,
            "channels": [
                {"name": c.name, "type": c.type, "address_is": c.address_is, "addresses": found} | c.offer()
                for c, found in zip(offered, lists, strict=True)
            ],
        }

    def _person(self, name: str) -> tuple[ReachRow | None, str, list[dict[str, Any]]]:
        row = self.store.reach(name)
        ways, set_by = self._ways(name, row)
        return row, set_by, self._shown(name, ways)

    def _ways(self, name: str, row: ReachRow | None) -> tuple[list[Way], str]:
        """The ways a page to them takes, and who set them: ``self``, the ``site``, ``everyone``'s, or ``nobody``. A way of
        their own that the site has no channel for now is among them, so it isn't lost when they save."""
        if row and (usable := self.pager.usable(name, row.ways)):
            first = usable[0]  # the first that is left is for every page
            same = (first.channel, first.address)
            return [first if (w.channel, w.address) == same else w for w in _kept(row)], "self"
        if site := self.pager.people.get(name):
            return site, "site"
        return (self.pager.everyone, "everyone") if self.pager.everyone else ([], "nobody")

    def _shown(self, name: str, ways: list[Way]) -> list[dict[str, Any]]:
        tries = {(t.channel, t.address): t for t in self.store.tries(name)} if ways else {}
        out = [_way(w, tries.get((w.channel, w.address))) for w in ways]
        for w in out:
            channel = self.pager.channels.get(w["channel"])
            w["name"] = channel.named(w["address"]) if channel else w["address"]
            if channel is None:
                w |= {"state": "failing", "problem": f"this site has no {w['channel']} now"}
        return out

    # -- changing --------------------------------------------------------------------------------------------------
    def save(self, name: str, given: list[dict[str, str]], *, by: str, version: int) -> int:
        """Put a person's own ways in place of what they had, and return the new version."""
        _own(name, by)
        if not given:
            raise ValueError("give at least one way to reach you, or go back to the site's")
        if len(given) > MOST_WAYS:
            raise ValueError(f"{MOST_WAYS} ways to reach you are the most there can be")
        ways = [Way(str(w["channel"]), str(w["address"]).strip(), str(w.get("when") or "always")) for w in given]
        if len({(w.channel, w.address) for w in ways}) < len(ways):
            raise ValueError("the same way is there twice")
        row = self.store.reach(name)
        # a way they already have stays theirs, even on a channel nobody may put themselves on
        theirs = _kept(row) if row and row.ways else self._ways(name, row)[0]
        had = {(w.channel, w.address) for w in [*self.pager.people.get(name, []), *theirs]}
        for w in ways:
            if (w.channel, w.address) in had:
                continue
            channel = self.pager.channels.get(w.channel)
            if channel is None or not channel.open:
                raise ValueError(f"nobody can put themselves on {w.channel!r} here")
            channel.check_chosen(w.address)
        self.pager.check_ways(name, ways)
        return self._put(name, [{"channel": w.channel, "address": w.address, "when": w.when} for w in ways], by, version)

    def clear(self, name: str, *, by: str, version: int) -> int:
        """Go back to the site's ways."""
        _own(name, by)
        row = self.store.reach(name)
        if row is None or row.ways is None:
            raise LookupError(f"{name} has no ways of their own")
        return self._put(name, None, by, version)

    def _put(self, name: str, ways: list[dict[str, str]] | None, by: str, version: int) -> int:
        row = self.store.put_reach(name, ways, by, version)
        if row is None:
            raise Changed("this changed since you opened it: look again before you save")
        self.pager.changed(row)
        return row.version

    # -- testing ---------------------------------------------------------------------------------------------------
    async def test(self, name: str, *, by: str, channel: str, address: str) -> dict[str, Any]:
        """Send a person a test page one way. ``sent`` says whether its service took it: null while it hasn't said."""
        test, way = await self.ask(partial(self._begin, name, by, channel, address))
        link = fill(self.pager.links.get("reach") or "", {"test": test, "person": name})
        said = "Nothing is wrong. Tap this to say it arrived." if link else "Nothing is wrong. Say in Conn that it arrived."
        page = Page(title="Test page", message=said, link=link, tag=f"test-{test}", to=name)
        task = asyncio.create_task(self.pager.deliver(page, way))
        self._testing.add(task)
        task.add_done_callback(self._testing.discard)
        done, _ = await asyncio.wait({task}, timeout=WAIT_S)
        if not done:
            return {"test": test, "sent": None, "problem": f"{channel} hasn't answered yet"}
        failed = task.result()
        return {"test": test, "sent": failed is None, "problem": str(failed) if failed else None}

    def _begin(self, name: str, by: str, channel: str, address: str) -> tuple[str, Way]:
        _own(name, by)
        ways, _ = self._ways(name, self.store.reach(name))
        way = next((w for w in ways if (w.channel, w.address) == (channel, address)), None)
        if way is None:
            raise LookupError(f"that isn't one of the ways to reach {name}: save it first")
        if channel not in self.pager.channels:
            raise ValueError(f"this site has no {channel} now")
        now = datetime.now(UTC)
        if any(now - datetime.fromisoformat(t.tested) < APART for t in self.store.tries(name) if t.tested):
            raise TooSoon(f"a test page went out just now: wait {APART.seconds} seconds")
        test = secrets.token_urlsafe(9)
        self.store.note_try(name, way.channel, way.address, test=test, tested=_stamp(now))
        return test, way

    def confirm(self, name: str, *, by: str, test: str) -> dict[str, Any]:
        """The person says a test page arrived. Only the newest one of each way counts, and once. What failed after it was
        sent still counts as failing."""
        _own(name, by)
        found = next((t for t in self.store.tries(name) if t.test and secrets.compare_digest(t.test, test)), None)
        if found is None:
            raise LookupError("that isn't your newest test page: send another")
        tested, at = found.tested or "", _stamp(datetime.now(UTC))
        if not found.confirmed or found.confirmed < tested:  # once: opening an old test again says nothing new
            fixed = {"problem": None, "failed": None} if (found.failed or "") < tested else {}
            self.store.note_try(name, found.channel, found.address, confirmed=at, **fixed)
        else:
            at = found.confirmed
        now = next(t for t in self.store.tries(name) if (t.channel, t.address) == (found.channel, found.address))
        return {"channel": now.channel, "address": now.address, "confirmed": at, "state": _state(now)}


def _stamp(at: datetime) -> str:
    return at.isoformat(timespec="milliseconds")


def _kept(row: ReachRow) -> list[Way]:
    ways: list[Way] = []
    for w in row.ways or []:
        with contextlib.suppress(AttributeError, KeyError, TypeError):
            ways.append(Way(str(w["channel"]), str(w["address"]), str(w.get("when") or "always")))
    return ways


def _own(name: str, by: str) -> None:
    if by.startswith("agent:") or name.startswith("agent:"):
        raise PermissionError("an agent can't change how anyone is reached")
    if not by or by != name:
        raise PermissionError(f"only {name} can change how {name} is reached")


def _state(t: TryRow | None) -> str:
    """``confirmed`` only while the newest test is the one that arrived: a phone may go quiet without any service noticing."""
    if t and t.problem:
        return "failing"
    return "confirmed" if t and t.confirmed and t.confirmed >= (t.tested or "") else "untested"


def _way(w: Way, t: TryRow | None) -> dict[str, Any]:
    return {
        "channel": w.channel,
        "address": w.address,
        "when": w.when,
        "state": _state(t),
        "sent": t.sent if t else None,
        "problem": t.problem if t else None,
        "failed": t.failed if t else None,
        "tested": t.tested if t else None,
        "confirmed": t.confirmed if t else None,
    }


def _first(ways: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ways a first page takes. One for when nobody answered comes too late to count."""
    return [w for w in ways if w["when"] != "unanswered"]


def _overall(ways: list[dict[str, Any]]) -> str:
    states = {w["state"] for w in _first(ways)}
    return next((s for s in ("confirmed", "untested", "failing") if s in states), "none")


def _problem(ways: list[dict[str, Any]]) -> str | None:
    """Why a page wouldn't reach them, or None."""
    overall = _overall(ways)
    if overall == "none":
        return "no way to be reached"
    return "; ".join(dict.fromkeys(str(w["problem"]) for w in _first(ways))) if overall == "failing" else None
