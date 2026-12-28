"""ASTERIX bridge: what one radar sees becomes scans at its site.

ASTERIX is EUROCONTROL's format for surveillance data, which radars send over UDP. This bridge listens for two of its
categories: 048, what a radar saw, and 034, how it is doing, which says when the antenna points north::

    - name: harbor-radar
      type: asterix
      listen: 127.0.0.1:8932      # the address and port the radar sends to
      at: [-96.031, 28.6118]      # where its antenna is: longitude, latitude
      source: 1/2                 # its SAC/SIC; what other radars send here is left out. Default: any
      sensor: RADAR               # what it is called; default: the bridge's name
      silent_after: 30s           # the radar is offline when no turn was finished for so long
      entities: {lattice: "http://lattice:8095", namespace: airfield, scheme: element, ref: "harbor/{ref}"}

A radar measures a distance and a bearing from itself. Once a turn, when the antenna passes north, everything it saw since goes
out as one ``tracks.scan.taken`` (see :mod:`relay.bridges.tracks`), also when that is nothing: an empty sky is news too. A radar
that says nothing at all sends no scan, and goes offline.

The distance is along the line of sight. With a height the bridge works out the distance over the ground; something with no
transponder has none, and is shown slightly too far away. Height is a flight level: hundreds of feet at standard pressure.

UDP says nothing about who sent it. Listen on an address that only the radar's network reaches.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..envelope import utcnow
from .tracks import MOST, Feature, TracksBridge, feature, number

RADAR, SERVICE = 48, 34  # categories
NORTH = 1  # I034/000: the antenna points north
DAY = 86400
FEET, RADIUS = 6076.12, 3440.065  # feet in a nautical mile; the Earth's radius in nautical miles
LETTERS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ                     0123456789      "  # ICAO's six bits
WAITING = 1000  # datagrams that may wait to be read

# Each category's items in the order of its field reference numbers: how long each is, so that those that aren't read can be
# passed over. A number is so many bytes. "fx": bytes until one whose last bit is 0. ("rep", n): a count, then as many times
# n bytes. "len": its own length first. A tuple of sizes: a first part with a bit for each of the parts that follow.
Size = int | str | tuple[Any, ...]
ITEMS: dict[int, list[tuple[str, Size]]] = {
    RADAR: [
        ("010", 2), ("140", 3), ("020", "fx"), ("040", 4), ("070", 2), ("090", 2), ("130", (1,) * 7),
        ("220", 3), ("240", 6), ("250", ("rep", 8)), ("161", 2), ("042", 4), ("200", 4), ("170", "fx"),
        ("210", 4), ("030", "fx"), ("080", 2), ("100", 4), ("110", 2), ("120", (2, ("rep", 6))), ("230", 2),
        ("260", 7), ("055", 1), ("050", 2), ("065", 1), ("060", 2), ("SP", "len"), ("RE", "len"),
    ],
    SERVICE: [
        ("010", 2), ("000", 1), ("030", 3), ("020", 1), ("041", 2), ("050", (1, 0, 0, 1, 1, 2)), ("060", (1, 0, 0, 1, 1, 1)),
        ("070", ("rep", 2)), ("100", 8), ("110", 1), ("120", 8), ("090", 2), ("RE", "len"), ("SP", "len"),
    ],
}  # fmt: skip
Record = dict[str, bytes]


def _flags(data: bytes, i: int) -> tuple[list[int], int]:
    """Which of a list are there: seven bits to a byte, and the eighth says that another byte follows."""
    out, n = [], 0
    while True:
        out += [n + k for k in range(7) if data[i] & (0x80 >> k)]
        n, i = n + 7, i + 1
        if not data[i - 1] & 1:
            return out, i


def _end(data: bytes, i: int, size: Size) -> int:
    """Where an item that starts at ``i`` ends."""
    if isinstance(size, int):
        return i + size
    if size == "fx":
        while data[i] & 1:
            i += 1
        return i + 1
    if size == "len":
        return i + max(1, data[i])
    if size[0] == "rep":
        return i + 1 + data[i] * int(size[1])
    there, i = _flags(data, i)
    for k in there:
        i = _end(data, i, size[k])
    return i


def records(datagram: bytes) -> Iterator[tuple[int, Record]]:
    """The records in a datagram, as ``(category, items)``. Raises ValueError when it isn't ASTERIX."""
    at = 0
    try:
        while at < len(datagram):
            category, length = datagram[at], int.from_bytes(datagram[at + 1 : at + 3], "big")
            block = datagram[at : at + length]
            if length < 4 or len(block) != length:
                raise ValueError(f"a block says it has {length} bytes, and has {len(datagram) - at}")
            at += length
            items, i = ITEMS.get(category), 3
            while items and i < length:
                there, i = _flags(block, i)
                record: Record = {}
                for k in there:
                    name, size = items[k]
                    end = _end(block, i, size)
                    if end > length:
                        raise ValueError(f"I{category:03d}/{name} runs past the end of its block")
                    record[name], i = block[i:end], end
                yield category, record
    except IndexError:
        raise ValueError("a record ends in the middle, or has an item its category doesn't") from None


def _int(record: Record, name: str) -> int | None:
    return int.from_bytes(record[name], "big") if name in record else None


def time_of(day: int | None, now: datetime) -> datetime:
    """A time of day in 128ths of a second, as the moment nearest to now that has it."""
    if day is None:
        return now
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    at = midnight + timedelta(seconds=day / 128)
    return min((at + timedelta(days=d) for d in (-1, 0, 1)), key=lambda t: abs(t - now))


def place(at: tuple[float, float], miles: float, bearing: float) -> tuple[float, float]:
    """The longitude and latitude so many nautical miles from ``at`` in a direction."""
    lon, lat, b, d = math.radians(at[0]), math.radians(at[1]), math.radians(bearing), miles / RADIUS
    to = math.asin(math.sin(lat) * math.cos(d) + math.cos(lat) * math.sin(d) * math.cos(b))
    east = math.atan2(math.sin(b) * math.sin(d) * math.cos(lat), math.cos(d) - math.sin(lat) * math.sin(to))
    return (math.degrees(lon + east) + 540) % 360 - 180, math.degrees(to)


@dataclass(frozen=True, slots=True)
class Track:
    """One target report: where it was, when, and what the radar knows of it."""

    track: str
    time: datetime
    lon: float
    lat: float
    known: dict[str, Any]

    def feature(self, at: datetime) -> Feature:
        return feature(self.track, self.lon, self.lat, **self.known, seen_s=round(max(0.0, (at - self.time).total_seconds()), 1))


def seen(r: Record, radar: tuple[float, float], now: datetime) -> Track | None:
    """A record of category 048. None when it has no position, or when it is a test or a fixed target to check the radar by."""
    about = r.get("020", b"\0")
    polar, code, level, velocity = _int(r, "040"), _int(r, "070"), _int(r, "090"), _int(r, "200")
    if polar is None or about[0] >> 5 == 0 or (len(about) > 1 and about[1] & 0x80):
        return None
    miles, bearing = (polar >> 16) / 256, (polar & 0xFFFF) * 360 / 65536
    height = None
    if level is not None and not level >> 14:  # neither invalid nor garbled
        height = ((level & 0x3FFF) - (0x4000 if level & 0x2000 else 0)) * 25
        miles = math.sqrt(max(0.0, miles**2 - (height / FEET) ** 2))
    lon, lat = place(radar, miles, bearing)
    address, number_, letters = _int(r, "220"), _int(r, "161"), _int(r, "240")
    label = "".join(LETTERS[letters >> (42 - 6 * k) & 63] for k in range(8)).strip() if letters is not None else ""
    known = {
        "address": f"{address:06x}" if address is not None else None,
        "label": label or None,
        "altitude_ft": height,
        "speed_kt": round((velocity >> 16) * 3600 / 2**14) if velocity is not None else None,
        "heading_deg": round((velocity & 0xFFFF) * 360 / 65536, 1) if velocity is not None else None,
        "squawk": f"{code & 0o7777:04o}" if code is not None and not code >> 14 else None,
    }
    # A radar that doesn't number what it follows has only the place to tell two apart
    track = str(number_ & 0xFFF) if number_ is not None else f"{address:06x}" if address is not None else f"at-{polar:08x}"
    return Track(track, time_of(_int(r, "140"), now), lon, lat, known)


class AsterixBridge(TracksBridge):
    type = "asterix"

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        try:
            host, _, port = str(self.options.get("listen") or "").rpartition(":")
            if not host or not port.isdigit():
                raise ValueError("listen must be an address and a port, such as 127.0.0.1:8932")
            self.listen = (host.strip("[]"), int(port))
            at = self.options.get("at")
            place_ = [number(x) for x in at] if isinstance(at, list) else []
            if len(place_) != 2 or place_[0] is None or place_[1] is None or abs(place_[0]) > 180 or abs(place_[1]) > 90:
                raise ValueError("at must be the antenna's [longitude, latitude]")
            self.at = (place_[0], place_[1])
            self.only: bytes | None = None
            if given := self.options.get("source"):
                sac, _, sic = str(given).partition("/")
                self.only = bytes((int(sac), int(sic)))
        except ValueError as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        self.turn: dict[str, Track] = {}  # what was seen since the antenna last pointed north

    async def take(self, datagram: bytes) -> None:
        now = utcnow()
        for category, r in records(datagram):
            if self.only and r.get("010") != self.only:
                continue
            if category == RADAR:
                if (one := seen(r, self.at, now)) and (one.track in self.turn or len(self.turn) < MOST):
                    self.turn[one.track] = one
            elif _int(r, "000") == NORTH:
                at, turn, self.turn = time_of(_int(r, "030"), now), self.turn, {}
                await self.say(at, [t.feature(at) for t in turn.values()])

    async def run(self) -> None:
        waiting: asyncio.Queue[bytes] = asyncio.Queue(WAITING)

        class Ear(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr: Any) -> None:
                if not waiting.full():
                    waiting.put_nowait(data)

        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(Ear, local_addr=self.listen)
        watching = asyncio.create_task(self.watch("the radar finished no turn"))
        try:
            while True:
                try:
                    await self.take(await waiting.get())
                except ValueError as e:
                    self.warn(f"left out a datagram: {e}")
        finally:
            watching.cancel()
            transport.close()
