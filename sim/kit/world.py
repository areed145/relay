"""A world: things that act on each other, a minute at a time, whether or not anyone is watching.

A site gives its own ``World``, in ``world.py`` in its folder. The world knows nothing of Ops OS. It has readings, which a
control system passes on; it takes orders, which only Helm sends; and it can be put right by hand by someone who is there.
What goes wrong is one more cause in it, so what follows from that follows by itself.

The same seed always gives the same world. What looks random is worked out from the seed and the time, never drawn from
a shared source, so a world that was stopped, or run again from the start, goes on exactly as it would have.
"""

from __future__ import annotations

import importlib.util
import math
import sys
import zlib
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cameras import Pass, Scene  # noqa: E402
from sensors import Craft  # noqa: E402

STEP = 60  # seconds in a step
QUIET, FIND = "goes_quiet", "find"  # what can go wrong with somebody anywhere, and what puts it right by hand
DAY = 86400
Reading = float | bool | str


class Refused(Exception):
    """An order that the equipment doesn't take now, and why."""


class NotFor(Refused):
    """An order that this kind of thing never takes, such as a start of a tank."""


class World:
    """What a site's world has to say for itself. ``state`` is all that it remembers, and has to fit in JSON."""

    tags: ClassVar[dict[str, str]] = {}  # each reading, as ``<thing>.<what>``, and its unit; "" for true or false, or a word
    orders: ClassVar[dict[str, str]] = {}  # each action it takes from the control system, and the method that does it
    by_hand: ClassVar[dict[str, str]] = {}  # each thing a person on site can do, and the method
    upsets: ClassVar[dict[str, str]] = {}  # each thing that can go wrong, and the method

    def __init__(self, seed: str, at: float) -> None:
        self.seed = seed
        self.at = at - at % STEP
        self.state: dict[str, Any] = self.begin()

    # what a site fills in -------------------------------------------------------------------------------------------
    def begin(self) -> dict[str, Any]:
        """How it all stands at the start."""
        raise NotImplementedError

    def step(self) -> None:
        """One minute, up to ``self.at``."""
        raise NotImplementedError

    def readings(self) -> dict[str, Reading]:
        """What the instruments say now, which isn't always how it is. Every tag is in it, also before the first step: what a
        value is here, a number, a switch or a word, is what the control system takes its tag for."""
        raise NotImplementedError

    def well(self) -> bool:
        """Whether everything is as it should be, whatever the instruments say."""
        raise NotImplementedError

    def moving(self, at: float) -> list[Craft]:
        """What moves here and where it is, at a moment within the minute after ``self.at``. A site has none unless it says so.
        Only the made-up sensors in ``sensors.py`` ask, several times a minute, so it must change nothing."""
        return []

    def scenes(self, at: float, passed: Sequence[Pass] = ()) -> dict[str, Scene]:
        """What each camera here sees, by its name in the register. ``passed`` is who of the crew came to a place or left it.
        A site has none unless it says so. It changes nothing."""
        return {}

    # what the kit does with it --------------------------------------------------------------------------------------
    def until(self, at: float) -> Iterator[tuple[float, dict[str, Reading]]]:
        """Step up to ``at``, with the readings after each step."""
        while self.at + STEP <= at:
            self.at += STEP
            self.step()
            yield self.at, self.readings()

    def _do(self, among: dict[str, str], what: str, thing: str, **params: Any) -> Any:
        if what not in among:
            raise Refused(f"nothing here does {what!r}")
        do: Callable[..., Any] = getattr(self, among[what])
        return do(thing, **params)

    def order(self, action: str, thing: str, **params: Any) -> dict[str, Reading]:
        """What the control system does when it is told to. Returns the readings that will show it, or raises ``Refused``."""
        expected: dict[str, Reading] = self._do(self.orders, action, thing, **params)
        return expected

    def hand(self, what: str, thing: str) -> None:
        if what == FIND:
            self.state["quiet"] = [x for x in self.quiet() if x != thing]
        else:
            self._do(self.by_hand, what, thing)

    def go_wrong(self, what: str, thing: str, **how: Any) -> None:
        if what == QUIET:
            self.state["quiet"] = [*self.quiet(), thing]
        else:
            self._do(self.upsets, what, thing, **how)

    def quiet(self) -> list[str]:
        """The places where something happened to whoever is there: nobody hears from them until somebody finds them."""
        found: list[str] = self.state.get("quiet") or []
        return found

    def noise(self, name: str, width: float = 1.0) -> float:
        """Evenly between ``-width`` and ``width``: always the same for a name and a minute."""
        return width * (zlib.crc32(f"{self.seed}/{name}/{int(self.at)}".encode()) / 2**31 - 1)

    def daily(self, width: float = 1.0, peak: float = 15) -> float:
        """A wave of a day, at its highest at ``peak`` hours UTC."""
        return width * math.cos((self.at % DAY / 3600 - peak) / 24 * math.tau)

    def kept(self) -> dict[str, Any]:
        return {"seed": self.seed, "at": self.at, "state": self.state}

    def restore(self, kept: dict[str, Any]) -> None:
        self.seed, self.at, self.state = kept["seed"], kept["at"], kept["state"]


def toward(now: float, target: float, minutes: float) -> float:
    """One minute's move toward ``target``, most of the way there after ``minutes``."""
    return now + (target - now) * (1 - math.exp(-1 / minutes))


def load(folder: Path) -> type[World]:
    """The world in a site's folder."""
    spec = importlib.util.spec_from_file_location(f"world_{folder.name.replace('-', '_')}", folder / "world.py")
    assert spec and spec.loader, folder
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    found: type[World] = mod.SITE
    return found


RATE = 60.0  # simulated seconds in a real one, on a machine that writes a million readings of the past in QUICK seconds
QUICK = 16.0


def keeps_up(took: float, readings: int) -> float:
    """The rate at which a machine can live, by how long it took to write the past. The pieces have to read the days between two
    upsets in the 2.5 hours before the second, and a slow machine doesn't manage that at the usual rate (#692)."""
    return round(RATE / max(1.0, took / (readings / 1e6) / QUICK), 1)


def clock(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%d %H:%M")
