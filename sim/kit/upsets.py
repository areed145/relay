"""What goes wrong at a synthetic site, when, and the answer key.

``upsets.yaml`` in the site's folder lists what can go wrong. One comes in each week, at a time that follows from the seed, and
no two weeks bring the same one until each has had its turn::

    upsets:
      - name: overload
        says: A pump stops on overload             # for the review, afterwards
        does: overload                             # the world's own name for it
        thing: [W-1, W-2]                          # one of these; {thing} below is the one it was
        how: {minutes: [3, 8]}                     # anything else the world takes: a whole number from a range
        key:
          about: ["{thing}"]                       # the case has to name one of these
          within: 15m                              # from when it goes wrong to the case
          who: operator                            # the role whose holder has to answer
          first: Overload                          # the first thing they decide, or ``decline`` for a false alarm
          commands: [{pump.start: "{thing}"}]      # all of these, and nothing else
          recovered: 3h                            # from when it goes wrong until all is well
          cases: 2                                 # left out: one. For two causes that nothing in Lattice connects
          then: Wait                               # the next thing they decide on that case, where there is only one safe choice
          together: [count, standby]               # steps of that case that several teams have to be at, at the same time

An upset can find somebody out at a place, by the role whose holder it is. They say so in Conn, check in when they are asked to,
and the case about the upset has to name them::

        out: [{role: fitter, at: W-1, since: 50m, stays: 4h, note: Changing a seal}]

A weather office can say beforehand that one is coming, as a real one would. The upset then follows it, not quite on time::

        foretold: {what: Freeze Warning, ahead: 10h, lasts: "{hours}h", severity: severe, says: Down to {low} °F}

``{hours}`` and the like are from ``how``. ``weather.py`` tells it, and the score checks that people saw it coming in Conn.

``does: goes_quiet`` is an upset of any site: something happens to whoever is out at the ``thing``, and nobody hears from them.
No instrument says so. The case is the one about the check-in they miss.

The key stays here, with the simulator. No piece is ever sent it, and it isn't in the simulator's log until the upset is over.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

WEEK = 7 * 86400
APART = 12 * 3600  # an upset is at least this long after the start of its week, so that the last one is over
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def seconds(text: str | int | float) -> float:
    """``90s``, ``15m``, ``3h`` or ``2d``."""
    if isinstance(text, int | float):
        return float(text)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd])", text.strip())
    if not m:
        raise ValueError(f"{text!r} isn't a time such as 15m or 3h")
    return float(m[1]) * UNITS[m[2]]


@dataclass(frozen=True)
class Key:
    about: tuple[str, ...]
    within: float
    who: str
    first: str
    commands: tuple[tuple[str, str], ...]  # action, thing
    recovered: float
    cases: int = 1
    then: str | None = None
    together: tuple[str, ...] = ()


@dataclass(frozen=True)
class Outing:
    role: str
    at: str  # the thing
    since: float  # seconds before it goes wrong
    stays: float
    note: str = ""


@dataclass(frozen=True)
class Foretold:
    what: str
    ahead: float  # seconds before it that the office says so
    lasts: float
    severity: str = "unknown"
    says: str = ""


@dataclass(frozen=True)
class Upset:
    n: int  # the week it is for, from 0
    seed: str  # what it came from: the same one gives the same upset
    name: str
    says: str
    does: str
    thing: str
    how: dict[str, Any]
    at: float
    key: Key
    out: tuple[Outing, ...] = ()
    foretold: Foretold | None = None

    @property
    def deadline(self) -> float:
        """When it is scored even if it isn't over."""
        return self.at + self.key.recovered + 2 * 3600


class Upsets:
    def __init__(self, raw: list[dict[str, Any]], seed: str, start: float) -> None:
        if not raw:
            raise ValueError("a site needs at least one upset")
        self.raw, self.seed, self.start = raw, seed, start

    @classmethod
    def read(cls, folder: Path, seed: str, start: float) -> Upsets:
        return cls(yaml.safe_load((folder / "upsets.yaml").read_text())["upsets"], seed, start)

    def __getitem__(self, n: int) -> Upset:
        """The upset of week ``n``. It follows from the seed and the list alone, not from the ones before it."""
        turn, place = divmod(n, len(self.raw))
        deck = list(range(len(self.raw)))
        random.Random(f"{self.seed}/turn/{turn}").shuffle(deck)
        raw, rng = self.raw[deck[place]], random.Random(f"{self.seed}/{n}")
        at = self.start + n * WEEK + rng.uniform(APART, WEEK)
        return self._made(raw, rng, n, f"{self.seed}/{n}", at)

    def again(self, name: str, seed: str, at: float) -> Upset:
        """One by its name, as it follows from a seed of its own, at a time. It is for no week, so its ``n`` is -1."""
        raw = next(u for u in self.raw if u["name"] == name)
        return self._made(raw, random.Random(f"{seed}/{name}"), -1, seed, at)

    @staticmethod
    def _made(raw: dict[str, Any], rng: random.Random, n: int, seed: str, at: float) -> Upset:
        thing = rng.choice(raw["thing"]) if isinstance(raw["thing"], list) else raw["thing"]
        how = {k: rng.randint(*v) if isinstance(v, list) else v for k, v in (raw.get("how") or {}).items()}

        def fill(text: str) -> str:
            return text.replace("{thing}", thing)

        k = raw["key"]
        key = Key(
            about=tuple(map(fill, k["about"])),
            within=seconds(k["within"]),
            who=k["who"],
            first=k["first"],
            commands=tuple((a, fill(t)) for c in k.get("commands") or [] for a, t in c.items()),
            recovered=seconds(k["recovered"]),
            cases=k.get("cases", 1),
            then=k.get("then"),
            together=tuple(k.get("together") or ()),
        )
        out = tuple(
            Outing(o["role"], fill(o["at"]), seconds(o["since"]), seconds(o["stays"]), o.get("note", ""))
            for o in raw.get("out") or []
        )
        f = {k: str(v).format(thing=thing, **how) for k, v in (raw.get("foretold") or {}).items()}
        told = Foretold(**f | {k: seconds(f[k]) for k in ("ahead", "lasts")}) if f else None
        return Upset(n, seed, raw["name"], fill(raw["says"]), raw["does"], thing, how, at - at % 60, key, out, told)
